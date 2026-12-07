"""laib-sitzung: a conversation with the Bote ends (laib#1423).

A Hermes plugin (ADR 0016: Hermes as stock, its own extension point), placed
by post-deploy as plugins/laib-sitzung, always on. Hermes stopped rotating
gateway conversations on timers (v0.22: core reads nothing under
`session_reset` and points at a catalog plugin), so a person's Signal chat
with the Bote ran in one session from 2026-10-29 on, and with Hermes'
anti-thrash breaker latched (compression refused as ineffective) every later
turn carried the whole tail over the threshold: Hermes itself warned that the
model may stop responding, and the Bote repeated stale tool calls.

On the first message of a person (`pre_gateway_dispatch`, before Hermes
loads the conversation) the route starts afresh when

- **kompression**: Hermes' breaker for this session is latched (two
  ineffective compressions, `compression_ineffective_count` in state.db, the
  number `should_compress_info` blocks at). Laib's journal gets a line with
  the person's login, no words of hers;
- **taeglich**: her last message was before today's hour `stunde` in the
  box's time zone (post-deploy: SESSION_RESET_HOUR, LAIB_TZ);
- **ruhe**: her last message is `ruhe_stunden` or more ago
  (SESSION_IDLE_HOURS).

The new session goes through the gateway's own /new funnel
(`_handle_reset_command` with the text taken out), exactly the path a typed
„/new“ takes: the old session is ended in state.db, not deleted, so
`session_search` still finds it (#884), and Hermes' memory (MEMORY.md,
USER.md) carries over as it does after /new; the transcript does not. A
slash command is the person's own and is left alone; a turn still running
is not cut, the next message decides again. The clock is this plugin's own
session metadata, advanced only by a person's message (Hermes' updated_at
moves with every internal turn). Without the gateway's helpers (a Hermes
that renamed them) nothing is reset and one line says so: the
`hermes_plugin_proof` in CI holds the names against the pinned image.

The policy is laib-sitzung.json in HERMES_HOME, written by post-deploy:
{"stunde": 4, "ruhe_stunden": 6, "zeitzone": "Europe/Berlin"}; a missing
or null field switches that rule off. Stdlib and Hermes only.
"""
import dataclasses, datetime, inspect, json, os, threading, time, urllib.request

META = "laib_letzte_nachricht"   # epoch seconds of the person's last message on this route
LATCH = 2                        # Hermes blocks compression at two ineffective strikes (agent/context_compressor.py)
_warned = set()


def _home():
    return os.environ.get("HERMES_HOME", "/opt/data")


def _say(text):
    print("[laib-sitzung] " + text, flush=True)


def _once(key, text):
    if key not in _warned:
        _warned.add(key)
        _say(text)


def policy():
    """laib-sitzung.json, or {} (no rule) when it is missing or unreadable"""
    try:
        with open(os.path.join(_home(), "laib-sitzung.json")) as f:
            p = json.load(f)
        return p if isinstance(p, dict) else {}
    except (OSError, ValueError):
        return {}


def _zone(name):
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name) if name else datetime.timezone.utc
    except Exception:   # no tzdata in the image, or an unknown name: UTC, said once
        _once("zone", "Zeitzone %r unbekannt, der Tageswechsel rechnet in UTC" % name)
        return datetime.timezone.utc


def last_message(entry):
    """epoch seconds of the person's last message on this route: ours, else Hermes' updated_at once (a
    route from before this plugin), else None"""
    meta = getattr(entry, "metadata", None) or {}
    v = meta.get(META) if isinstance(meta, dict) else None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    stamp = getattr(entry, "updated_at", None) or getattr(entry, "created_at", None)
    try:
        return stamp.timestamp()
    except Exception:
        return None


def why(p, last, now, ineffective):
    """kompression, taeglich, ruhe or None: whether this route starts afresh, and why"""
    if isinstance(ineffective, int) and ineffective >= LATCH:
        return "kompression"
    if last is None:
        return None
    stunde, ruhe = p.get("stunde"), p.get("ruhe_stunden")
    if isinstance(stunde, int) and not isinstance(stunde, bool) and 0 <= stunde <= 23:
        tz = _zone(p.get("zeitzone"))
        jetzt = datetime.datetime.fromtimestamp(now, tz)
        grenze = jetzt.replace(hour=stunde, minute=0, second=0, microsecond=0)
        if grenze > jetzt:
            grenze -= datetime.timedelta(days=1)
        if last < grenze.timestamp():
            return "taeglich"
    if isinstance(ruhe, (int, float)) and not isinstance(ruhe, bool) and ruhe > 0 and now - last >= ruhe * 3600:
        return "ruhe"
    return None


def _command(event):
    get = getattr(event, "get_command", None)
    if callable(get):
        try:
            return bool(get())
        except Exception:
            pass
    text = getattr(event, "text", None)
    return isinstance(text, str) and text.lstrip().startswith("/")


def _ineffective(gateway, session_store, session_id):
    """Hermes' durable strike count for the session, or None when it cannot be read"""
    for db in (getattr(session_store, "_db", None), getattr(gateway, "_session_db", None)):
        read = getattr(db, "get_compression_ineffective_count", None)
        if callable(read) and session_id:
            try:
                return int(read(session_id))
            except Exception:
                return None
    return None


def _person(source):
    platform = getattr(getattr(source, "platform", None), "value", "") or ""
    try:
        with open(os.path.join(_home(), "personen.json")) as f:
            return json.load(f).get("%s:%s" % (platform, getattr(source, "user_id", "") or "")) or "-"
    except (OSError, ValueError, AttributeError):
        return "-"


def note(text):
    """one line in Laib's journal with the Bote's own token (hand bote: note), in a thread; never fails"""
    url, token = os.environ.get("LAIB_MCP_URL", ""), os.environ.get("LAIB_TOKEN", "")
    if not url or not token:
        return

    def send():
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                           "params": {"name": "laib_note", "arguments": {"kind": "watch", "text": text}}}).encode()
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json", "Authorization": "Bearer " + token})
        try:
            with urllib.request.urlopen(req, timeout=10) as f:
                res = json.load(f).get("result") or {}
            if res.get("isError"):
                raise RuntimeError("".join(c.get("text", "") for c in res.get("content") or []))
        except Exception as e:
            _say("Laib nimmt die Notiz nicht an (%s %s): %s" % (type(e).__name__, e, text))
    threading.Thread(target=send, name="laib-sitzung", daemon=True).start()


async def on_dispatch(event=None, gateway=None, session_store=None, **_):
    source = getattr(event, "source", None)
    if session_store is None or source is None or _command(event):
        return None
    key_of = getattr(gateway, "_session_key_for_source", None)
    funnel = getattr(gateway, "_handle_reset_command", None)
    lookup = getattr(session_store, "lookup_by_session_key", None)
    if not (callable(key_of) and callable(funnel) and callable(lookup)):
        _once("api", "Hermes' Gateway hat _session_key_for_source, _handle_reset_command oder lookup_by_session_key "
                     "nicht mehr: kein Gespräch wird neu begonnen (laib#1423)")
        return None
    try:
        key = key_of(source)
        entry = lookup(key) if key else None
    except Exception:
        return None
    if entry is None:
        return None   # a new conversation anyway
    now = time.time()
    reason = why(policy(), last_message(entry), now, _ineffective(gateway, session_store, entry.session_id))
    if reason is None:
        try:
            session_store.set_session_metadata(key, META, now)
        except Exception:
            pass
        return None
    if getattr(entry, "active_turn_token", None):
        return None   # a turn is running: not cut, the next message decides again
    old = entry.session_id
    try:
        outcome = funnel(dataclasses.replace(event, text=""))   # /new without a title: the text is the person's message
        if inspect.isawaitable(outcome):
            await outcome
        new = getattr(lookup(key), "session_id", None)
    except Exception as e:
        _say("neues Gespräch (%s) nicht begonnen: %s" % (reason, type(e).__name__))
        return None
    try:
        session_store.set_session_metadata(key, META, now)   # this message starts the new one's clock
    except Exception:
        pass
    _say("neues Gespräch (%s): %s -> %s" % (reason, old, new))
    if reason == "kompression":
        note("bote: neues Gespräch für %s, Hermes konnte das alte nicht mehr verdichten (Sitzung %s, laib#1423)" % (_person(source), old))
    return None


def register(ctx):
    ctx.register_hook("pre_gateway_dispatch", on_dispatch)

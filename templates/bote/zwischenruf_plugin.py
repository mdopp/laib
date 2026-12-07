"""laib-zwischenruf: one line on Signal when an answer takes long (owner, 2026-12-07).

A Hermes plugin (ADR 0016: Hermes as stock, its own extension point), placed
by post-deploy as plugins/laib-zwischenruf while Signal is on. A research
question ran for minutes and the person saw nothing but waiting („Aber auch
eine gewisse Transparenz zum User hilft.“). Signal cannot edit a message, so
Hermes' repeating heartbeat would be one more line every interval; it is off
for Signal (config.yaml `display.platforms.signal.long_running_notifications:
false`, which is also v0.22.2's own default for Signal), and this plugin says
it once instead.

On a person's message (`pre_gateway_dispatch`, before Hermes claims the
turn) it schedules one check, `DELAY` seconds later: if the conversation still
runs a turn (`turn.agent`) that started at or after this message
(`turn.started_ts`), the person gets `TEXT` once, through the adapter that
answers her (`_delivery_adapter_for`), marked as an interim send (not the
turn's answer). A turn that ended first, a slash command, another platform,
or a turn that was already running when the message came (it is queued or
steers that turn, and that turn had its own check) get nothing. It never
raises and never holds the dispatch; it returns None. Without the gateway's
helpers (a Hermes that renamed them) it says nothing and one log line says
so: `tests/hermes_plugin_proof.py` holds the names against the pinned image.
Stdlib and Hermes only.
"""
import asyncio, time

DELAY = 20.0   # seconds; a household question usually answers within this
TEXT = "Das dauert etwas länger, etwa 1–2 Minuten. Ich schreibe dir, sobald ich die Antwort habe."
_warned = set()
_tasks = set()   # running checks, held so the event loop does not drop them


def _say(text):
    print("[laib-zwischenruf] " + text, flush=True)


def _once(key, text):
    if key not in _warned:
        _warned.add(key)
        _say(text)


def _command(event):
    get = getattr(event, "get_command", None)
    if callable(get):
        try:
            return bool(get())
        except Exception:
            pass
    text = getattr(event, "text", None)
    return isinstance(text, str) and text.lstrip().startswith("/")


def _signal(source):
    platform = getattr(source, "platform", None)
    return str(getattr(platform, "value", platform) or "").lower() == "signal"


def running_since(gateway, key, since):
    """True while the session `key` runs a turn that started at or after `since`"""
    try:
        state = gateway._peek_session_state(key)
        turn = getattr(state, "turn", None)
        if turn is None or turn.agent is None:
            return False
        return float(turn.started_ts or 0) >= since
    except Exception:
        return False


async def later(gateway, source, key, since, delay=None):
    """after `delay` seconds, TEXT once if this message's turn still runs; never raises"""
    try:
        await asyncio.sleep(DELAY if delay is None else delay)
        if not running_since(gateway, key, since):
            return
        adapter = gateway._delivery_adapter_for(source)
        if adapter is None:
            return
        res = await adapter.send(source.chat_id, TEXT, metadata={"_interim_send": True})
        if getattr(res, "success", True) is False:
            _say("Zwischenruf nicht gesendet: %s" % getattr(res, "error", "?"))
    except asyncio.CancelledError:
        raise
    except Exception as e:
        _say("Zwischenruf nicht gesendet: %s" % type(e).__name__)


async def on_dispatch(event=None, gateway=None, **_):
    try:
        source = getattr(event, "source", None)
        if source is None or gateway is None or not _signal(source) or _command(event):
            return None
        need = ("_peek_session_state", "_session_key_for_source", "_delivery_adapter_for")
        if not all(callable(getattr(gateway, n, None)) for n in need):
            _once("api", "Hermes' Gateway hat %s nicht mehr: kein Zwischenruf bei langen Antworten" % ", ".join(need))
            return None
        key = gateway._session_key_for_source(source)
        if not key:
            return None
        task = asyncio.get_running_loop().create_task(later(gateway, source, key, time.time()))
        _tasks.add(task)
        task.add_done_callback(_tasks.discard)
    except Exception as e:
        _say("kein Zwischenruf geplant: %s" % type(e).__name__)
    return None


def register(ctx):
    ctx.register_hook("pre_gateway_dispatch", on_dispatch)

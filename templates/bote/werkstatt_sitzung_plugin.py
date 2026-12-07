"""laib-werkstatt-sitzung (laib#1421): an admin sees and restarts a Werkstatt session from Signal.

On 2026-12-06 the owner, away from a computer, asked the Bote to restart the
Werkstatt's Claude sessions; it could not (the hand bote has no restart, and a
session inside the Werkstatt is no box change anyway), tried laib_propose more
than ten times and filed a wish for the admins — for him.

A Hermes plugin (ADR 0016: stock Hermes, its own extension point), placed by
post-deploy as plugins/laib-werkstatt-sitzung while Signal is on and the Werkstatt's
door has a token. One gateway hook, post_gateway_admission: a message that
starts with „Werkstatt-Sitzung“ is handled by code, before the model and
without it:

- „Werkstatt-Sitzungen“: every session and whether it is reachable;
- „Werkstatt-Sitzung homes“ (whatever follows, „hängt“, „?“): its state and
  the last lines of its window, secrets redacted by the Werkstatt;
- „Werkstatt-Sitzung homes neu“ (or „neu starten“): that one session restarts,
  and the reply says whether it is reachable again within WARTEN seconds, or
  that it is still connecting and how to ask again.

**Who may ask** is decided here, as for laib-auftrag: only a direct message
from a Signal number of a person in LLDAP's group admins (auftrag-admins.json,
written by post-deploy). Everyone else gets one sentence and nothing is asked.
The Werkstatt's door (werkstatt-sitzungen dienen) takes the name only from its
expected sessions, exactly. Never through Laib, never an answer typed into a
window. Stdlib only.
"""
import asyncio, json, os, re, time, urllib.error, urllib.request

WORD = re.compile(r"^\s*werkstatt[- ]?sitzung(en)?\b[\s:]*(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)?(?P<rest>.*)$", re.I | re.S)
NEU = re.compile(r"\bneu\b|\bneustart|\bneu\s*starten\b|\brestart\b", re.I)
WARTEN = float(os.environ.get("SITZUNG_WARTEN", "60"))
TAKT = float(os.environ.get("SITZUNG_TAKT", "10"))


def _home():
    return os.environ.get("HERMES_HOME", "/opt/data")


def admins():
    try:
        with open(os.path.join(_home(), "auftrag-admins.json")) as f:
            return set(json.load(f).get("admins") or [])
    except (OSError, ValueError, AttributeError, TypeError):
        return set()


def refusal(source):
    """None when this sender may ask; else the sentence they get"""
    if (source.get("platform") or "").lower() != "signal":
        return "Nach den Werkstatt-Sitzungen fragen nur die Admins der Box, auf Signal."
    if (source.get("chat_type") or "dm") != "dm":
        return "Nach den Werkstatt-Sitzungen fragst du mich bitte im direkten Chat, nicht in einer Gruppe."
    if "signal:" + (source.get("user_id") or "") not in admins():
        return "Nach den Werkstatt-Sitzungen fragen nur die Admins der Box."
    return None


def ask(method, path, timeout=20):
    """(status, body) of the Werkstatt's door; (0, {}) when it does not answer"""
    url = (os.environ.get("WERKSTATT_SITZUNGEN_URL") or "").rstrip("/") + path
    req = urllib.request.Request(url, method=method, data=b"" if method == "POST" else None,
                                 headers={"Authorization": "Bearer " + os.environ.get("WERKSTATT_SITZUNGEN_TOKEN", "")})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.load(e)
        except ValueError:
            return e.code, {}
    except (OSError, ValueError):
        return 0, {}


SCHWEIGT = "Die Werkstatt antwortet gerade nicht. Läuft sie? Sieh in der Box-Seite nach (Werkstatt), oder frag in ein paar Minuten noch einmal."


def zeile(s):
    return s["name"] + ": " + s["zustand"] + (" – " + s["warum"] if s.get("warum") else "")


def alle(asker=ask):
    code, body = asker("GET", "/sitzungen")
    if code != 200:
        return SCHWEIGT
    rows = body.get("sitzungen") or []
    if not rows:
        return "In der Werkstatt ist gerade keine Claude-Sitzung eingeschaltet."
    return "Werkstatt-Sitzungen:\n" + "\n".join(zeile(s) for s in rows) + "\n\n„Werkstatt-Sitzung <name>“ zeigt eine genauer, „Werkstatt-Sitzung <name> neu“ startet sie neu."


def eine(name, asker=ask):
    code, body = asker("GET", "/sitzungen/" + name)
    if code == 404:
        return body.get("fehler") or "Eine Werkstatt-Sitzung „%s“ gibt es nicht." % name
    if code != 200:
        return SCHWEIGT
    out = zeile(body)
    if body.get("fenster"):
        out += "\n\nIm Fenster steht:\n" + body["fenster"]
    if body.get("zustand") != "erreichbar":
        out += "\n\nAntworte „Werkstatt-Sitzung %s neu“, dann startet sie neu (ihr Gespräch geht weiter)." % name
    return out


def neu(name, asker=ask, sleep=time.sleep, clock=time.monotonic):
    code, body = asker("POST", "/sitzungen/%s/neu" % name)
    if code == 0:
        return SCHWEIGT
    if code != 200:
        return body.get("satz") or body.get("fehler") or SCHWEIGT
    ende = clock() + WARTEN
    while clock() < ende:
        sleep(TAKT)
        c, b = asker("GET", "/sitzungen/" + name)
        if c == 200 and b.get("zustand") == "erreichbar":
            return "%s ist neu gestartet und wieder in der Claude-App erreichbar." % name
    c, b = asker("GET", "/sitzungen/" + name)
    if c == 200 and b.get("zustand") == "erreichbar":
        return "%s ist neu gestartet und wieder in der Claude-App erreichbar." % name
    warum = (" (" + b["warum"] + ")") if c == 200 and b.get("warum") else ""
    return ("%s ist neu gestartet, aber nach %d Sekunden noch nicht erreichbar%s. Frag in ein paar Minuten mit „Werkstatt-Sitzung %s“ nach; "
            "steht sie dann noch, sieh in der Werkstatt selbst nach." % (name, int(WARTEN), warum, name))


def handle(text, source, asker=ask, **kw):
    """the reply, or None when the message is not for this plugin"""
    m = WORD.match(text or "")
    if not m:
        return None
    no = refusal(source or {})
    if no:
        return no
    name = m.group("name")
    if m.group(1) or not name:
        return alle(asker)
    if NEU.search(m.group("rest") or ""):
        return neu(name, asker, **kw)
    return eine(name, asker)


async def on_admitted(text="", source=None, **_):
    if not WORD.match(text or ""):
        return None
    try:
        reply = await asyncio.to_thread(handle, text, source or {})
    except Exception as e:   # never a raw error on Signal
        reply = "Die Werkstatt-Sitzungen kann ich gerade nicht fragen (%s). Versuch es in ein paar Minuten noch einmal." % type(e).__name__
    return {"action": "handled", "reply": reply}


def register(ctx):
    ctx.register_hook("post_gateway_admission", on_admitted)

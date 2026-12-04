"""laib-auftrag (ADR 0038): „Auftrag: …“ on Signal becomes a card on the Auftragsbrett.

A Hermes plugin (ADR 0016: stock Hermes, its own extension point), placed
by post-deploy as plugins/laib-auftrag while Signal is on. One gateway hook,
post_gateway_admission, which runs for a message that passed Hermes' check
of who may talk to the Bote: a message that starts with „Auftrag:“ is
handled by code, before the model and without it.

- **Who may file** is decided here, not in the SOUL: only a direct message
  from a Signal number that belongs to a person in LLDAP's group `admins`
  (auftrag-admins.json, written by post-deploy from box.yml people and
  LLDAP, read on every message). Everyone else gets one polite German
  sentence and no card.
- **The card** goes onto the board `haus` in the folder the Werkstatt and
  the Bote share (HERMES_KANBAN_HOME, /auftragsbrett) through Hermes' own
  kanban_db: the first line is its title, the whole message its text,
  assignee `qwen` (the lane on the box's model).
- **The chat is subscribed** (notify, never wake: the Bote holds no
  conversation about a card), so the Bote's gateway delivers the card's
  question and its end here as one line with a link (pre-start's locales
  overlay); the conversation itself is in the Homes app.

The board itself is the Werkstatt's: without it (no board.json yet) the
person hears that and nothing is filed. Stdlib and Hermes only.
"""
import asyncio, json, os, re

BOARD = os.environ.get("HERMES_KANBAN_BOARD") or "haus"
LANE = "qwen"
WORD = re.compile(r"^\s*auftrag\s*[:：]\s*", re.I)
MAX_TITLE = 80


def _home():
    return os.environ.get("HERMES_HOME", "/opt/data")


def link(task_id):
    base = os.environ.get("AUFTRAG_LINK", "")
    return base.rstrip("/") + "/" + task_id if base else ""


def admins():
    """the channels ("signal:+49…") of the people in LLDAP's group admins; empty when unknown"""
    try:
        with open(os.path.join(_home(), "auftrag-admins.json")) as f:
            return set(json.load(f).get("admins") or [])
    except (OSError, ValueError, AttributeError, TypeError):
        return set()


def personen():
    try:
        with open(os.path.join(_home(), "personen.json")) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def wish(text):
    """the wish after „Auftrag:“, or None when the message is not one"""
    m = WORD.match(text or "")
    if not m:
        return None
    return (text or "")[m.end():].strip()


def title_of(wunsch):
    first = wunsch.strip().splitlines()[0].strip() if wunsch.strip() else ""
    return first if len(first) <= MAX_TITLE else first[:MAX_TITLE - 1].rstrip() + "…"


def refusal(source):
    """None when this sender may file; else the sentence they get"""
    platform = (source.get("platform") or "").lower()
    sender = source.get("user_id") or ""
    if platform != "signal":
        return "Aufträge nehme ich nur auf Signal an, von den Admins der Box."
    if (source.get("chat_type") or "dm") != "dm":
        return "Aufträge nehme ich nur im direkten Chat an, nicht in einer Gruppe."
    if "signal:" + sender not in admins():
        return "Aufträge für die Werkstatt nehme ich nur von den Admins der Box an. Sag dem Admin, was du dir wünschst."
    return None


def file_card(wunsch, source, kb=None, kbc=None, kbn=None):
    """files the card and subscribes the chat; the reply for the person"""
    if kb is None:
        from hermes_cli import kanban_db as kb, kanban_db_connect as kbc, kanban_db_notify as kbn
    if not kb.board_exists(BOARD):
        return "Das Auftragsbrett gibt es noch nicht: die Werkstatt richtet es bei ihrem Start ein. Versuch es danach noch einmal."
    sender = source.get("user_id") or ""
    person = personen().get("signal:" + sender) or sender
    titel = title_of(wunsch)
    conn = kbc.connect(board=BOARD)
    try:
        tid = kb.create_task(conn, title=titel, body=wunsch + "\n\n(von %s über Signal)" % person,
                             assignee=LANE, created_by="bote:" + person, board=BOARD)
        kbn.add_notify_sub(conn, task_id=tid, platform="signal", chat_id=source.get("chat_id") or sender,
                           user_id=sender, user_id_alt=source.get("user_id_alt"), chat_type="dm",
                           notifier_profile="default", delivery_mode="notify")
    finally:
        conn.close()
    wo = link(tid)
    return "Auftrag %s angelegt: „%s“. Fragt er etwas oder ist er fertig, schreibe ich dir hier eine Zeile; alles Weitere%s." % (
        tid, titel, " in der Homes-App: " + wo if wo else " in der Homes-App")


async def on_admitted(text="", source=None, **_):
    wunsch = wish(text)
    if wunsch is None:
        return None
    source = source or {}
    no = refusal(source)
    if no:
        return {"action": "handled", "reply": no}
    if not wunsch:
        return {"action": "handled", "reply": "Schreib nach „Auftrag:“, was die Werkstatt tun soll, etwa „Auftrag: Bau eine Seite mit unseren Urlaubsfotos“."}
    try:
        reply = await asyncio.to_thread(file_card, wunsch, source)
    except Exception as e:   # the board is the Werkstatt's folder: locked, unreadable, a schema it does not know
        reply = "Das Auftragsbrett nimmt gerade nichts an (%s). Versuch es in ein paar Minuten noch einmal; klappt es dann immer noch nicht, sag es dem Admin." % type(e).__name__
    return {"action": "handled", "reply": reply}


def register(ctx):
    ctx.register_hook("post_gateway_admission", on_admitted)

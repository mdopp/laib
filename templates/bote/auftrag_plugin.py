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
  kanban_db: the first line is its title, assignee `qwen` (the lane on the
  box's model). It starts in **Besprechung** (owner 2026-12-05, „Besprechung
  als Normalfall“): Hermes' `triage`, never dispatched; the wish is the
  owner's first line on it and the brief's „Was“ (the card's body), and the
  household model talks it through in the Homes app. „Los“ in this chat
  sends it to work (triage → ready, with Hermes' own update); with several
  in Besprechung „Los <id>“ names one. „Auftrag sofort: …“ skips the
  Besprechung: the card is ready at once, the message its text.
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
OWNER = "du"   # the admin's lines on a card (Homes' door files his the same way)
WORD = re.compile(r"^\s*auftrag(\s+sofort)?\s*[:：]\s*", re.I)
LOS = re.compile(r"^\s*los\s*[.!]*\s*(t_[A-Za-z0-9]+)?\s*[.!]*\s*$", re.I)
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
    """the wish after „Auftrag:“ or „Auftrag sofort:“, or None when the message is not one"""
    return order(text)[0]


def order(text):
    """(the wish, sofort) of „Auftrag: …“ / „Auftrag sofort: …“; (None, False) for any other message"""
    m = WORD.match(text or "")
    if not m:
        return None, False
    return (text or "")[m.end():].strip(), bool(m.group(1))


def brief(wunsch):
    """the brief a Besprechung starts from: the wish is its „Was“ (Homes reads the three labels)"""
    return "Was: " + wunsch.strip()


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


def file_card(wunsch, source, kb=None, kbc=None, kbn=None, sofort=False):
    """files the card (in Besprechung unless sofort) and subscribes the chat; the reply for the person"""
    if kb is None:
        from hermes_cli import kanban_db as kb, kanban_db_connect as kbc, kanban_db_notify as kbn
    if not kb.board_exists(BOARD):
        return "Das Auftragsbrett gibt es noch nicht: die Werkstatt richtet es bei ihrem Start ein. Versuch es danach noch einmal."
    sender = source.get("user_id") or ""
    person = personen().get("signal:" + sender) or sender
    titel = title_of(wunsch)
    conn = kbc.connect(board=BOARD)
    try:
        if sofort:
            tid = kb.create_task(conn, title=titel, body=wunsch + "\n\n(von %s über Signal)" % person,
                                 assignee=LANE, created_by="bote:" + person, board=BOARD)
        else:
            tid = kb.create_task(conn, title=titel, body=brief(wunsch), assignee=LANE, triage=True,
                                 created_by="bote:" + person, board=BOARD)
            kb.add_comment(conn, tid, OWNER, wunsch)
        kbn.add_notify_sub(conn, task_id=tid, platform="signal", chat_id=source.get("chat_id") or sender,
                           user_id=sender, user_id_alt=source.get("user_id_alt"), chat_type="dm",
                           notifier_profile="default", delivery_mode="notify")
    finally:
        conn.close()
    wo = link(tid)
    if not sofort:
        return ("Auftrag %s ist in Besprechung: „%s“. Besprich ihn in der Homes-App%s – oder antworte hier „Los“, "
                "dann arbeitet die Werkstatt ihn so ab." % (tid, titel, ": " + wo if wo else ""))
    return "Auftrag %s angelegt: „%s“. Fragt er etwas oder ist er fertig, schreibe ich dir hier eine Zeile; alles Weitere%s." % (
        tid, titel, " in der Homes-App: " + wo if wo else " in der Homes-App")


def in_besprechung(conn, kb, kbn, chat_id):
    """the cards in Besprechung this chat filed (its notify subscription), oldest first"""
    out = []
    for t in kb.list_tasks(conn, status="triage"):
        if any(str(s.get("chat_id")) == str(chat_id) for s in kbn.list_notify_subs(conn, t.id)):
            out.append(t)
    return sorted(out, key=lambda t: t.created_at or 0)


def los(source, which=None, kb=None, kbc=None, kbn=None, start=None):
    """„Los“: this chat's card in Besprechung to work (Hermes' own update, as the door's „Los“); the reply"""
    if kb is None:
        from hermes_cli import kanban_db as kb, kanban_db_connect as kbc, kanban_db_notify as kbn
    if start is None:
        def start(tid):
            from plugins.kanban.dashboard import plugin_api
            plugin_api.update_task(tid, plugin_api.UpdateTaskBody(status="ready"), board=BOARD)
    if not kb.board_exists(BOARD):
        return "Das Auftragsbrett gibt es noch nicht: die Werkstatt richtet es bei ihrem Start ein."
    conn = kbc.connect(board=BOARD)
    try:
        offen = in_besprechung(conn, kb, kbn, source.get("chat_id") or source.get("user_id") or "")
    finally:
        conn.close()
    if which:
        offen = [t for t in offen if t.id == which]
        if not offen:
            return "Auftrag %s ist nicht in Besprechung, oder nicht aus diesem Chat." % which
    if not offen:
        return "Gerade ist kein Auftrag aus diesem Chat in Besprechung."
    if len(offen) > 1:
        return "Welcher soll los? " + "; ".join("„Los %s“ für „%s“" % (t.id, t.title) for t in offen) + "."
    t = offen[0]
    start(t.id)
    wo = link(t.id)
    return "Auftrag %s geht los: „%s“. Die Werkstatt arbeitet nach dem Brief; fragt sie etwas, schreibe ich dir hier%s." % (
        t.id, t.title, " – " + wo if wo else "")


async def on_admitted(text="", source=None, **_):
    wunsch, sofort = order(text)
    go = LOS.match(text or "")
    if wunsch is None and not go:
        return None
    source = source or {}
    no = refusal(source)
    if go and no:
        return None   # „los“ from anyone else is an ordinary word for the Bote
    if go:
        try:
            reply = await asyncio.to_thread(los, source, go.group(1))
        except Exception as e:   # the board's folder locked or unreadable
            reply = "Das Auftragsbrett nimmt gerade nichts an (%s). Versuch es in ein paar Minuten noch einmal." % type(e).__name__
        return {"action": "handled", "reply": reply}
    if no:
        return {"action": "handled", "reply": no}
    if not wunsch:
        return {"action": "handled", "reply": "Schreib nach „Auftrag:“, was die Werkstatt tun soll, etwa „Auftrag: Bau eine Seite mit unseren Urlaubsfotos“."}
    try:
        reply = await asyncio.to_thread(file_card, wunsch, source, sofort=sofort)
    except Exception as e:   # the board is the Werkstatt's folder: locked, unreadable, a schema it does not know
        reply = "Das Auftragsbrett nimmt gerade nichts an (%s). Versuch es in ein paar Minuten noch einmal; klappt es dann immer noch nicht, sag es dem Admin." % type(e).__name__
    return {"action": "handled", "reply": reply}


def register(ctx):
    ctx.register_hook("post_gateway_admission", on_admitted)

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
  household model talks it through in the Homes app; Homes starts it by
  itself once it is clear (#1567, „Kurz besprechen, dann los“). „Los“ in this chat
  sends it to work (triage → ready, with Hermes' own update); with several
  in Besprechung „Los <id>“ names one. „Auftrag sofort: …“ skips the
  Besprechung: the card is ready at once, the message its text.
- **The chat is subscribed** (notify, never wake: the Bote holds no
  conversation about a card), so the Bote's gateway delivers the card's
  question and its end here as one line with a link (pre-start's locales
  overlay); the conversation itself is in the Homes app.

The board itself is the Werkstatt's: without it (no board.json yet) the
person hears that and nothing is filed.

**A wish the model passes on** (`laib_wish`, the SOUL's „gib den Wunsch an
den Admin weiter“) lands once (laib#1422, ADR 0038 „one wish, one card“):

- from an admin (the same check as „Auftrag:“, on the sender of the turn
  that pre_llm_call saw) it is not a Box-Aufgabe „für die Admins“, which
  went in a circle to the admin who asked: `pre_tool_call` blocks the call
  and files the wish as one card in Besprechung instead, and the block's
  message, which Hermes hands the model as the tool's result, is the
  sentence the person gets;
- from anyone else it goes to Laib as before (a Box-Aufgabe for the
  admins), and `post_tool_call` tells each admin on their channel through
  bote-notify: one line with who wished and the Box-Aufgaben page, never
  the words;
- a second laib_wish in the same turn, or with the same words in the same
  conversation, is blocked with what the first one became.

Stdlib and Hermes only.
"""
import asyncio, json, os, re, threading, time, urllib.request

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
        return ("Auftrag %s ist in Besprechung: „%s“. Ist klar, was du willst, legt die Werkstatt gleich von selbst los; "
                "eine Rückfrage steht in der Homes-App%s – oder antworte hier „Los“." % (tid, titel, ": " + wo if wo else ""))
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


# --- a wish the model passes on (laib#1422) ---
WISH_TOOL = "mcp__laib__laib_wish"
SAME = 30 * 60                     # seconds: the same words again in a conversation are the same wish
_lock = threading.Lock()
_senders = {}                      # session id -> the turn's source, as on_admitted gets it
_wishes = {}                       # session id -> [(turn id, words, when, what it became)]


def on_pre(session_id=None, sender_id=None, platform="", **_):
    """who wrote this turn: Hermes hands pre_llm_call the sender, pre_tool_call only the session"""
    if session_id:
        with _lock:
            if len(_senders) > 1000:
                _senders.clear()
            _senders[session_id] = {"platform": platform, "user_id": sender_id or "", "chat_id": sender_id or "", "chat_type": "dm"} \
                if sender_id and platform != "cron" else {}
    return None


def _words(args):
    return " ".join(str((args or {}).get("text") or "").lower().split())


def _earlier(session_id, turn_id, words, now):
    """what an earlier laib_wish of this conversation became, when this one is the same wish"""
    for t, w, when, became in _wishes.get(session_id or "", []):
        if (turn_id and t == turn_id) or (words and w == words and now - when < SAME):
            return became
    return None


def _remember(session_id, turn_id, words, became):
    with _lock:
        if len(_wishes) > 1000:
            _wishes.clear()
        _wishes.setdefault(session_id or "", []).append((turn_id, words, time.time(), became))


def on_tool_pre(tool_name="", args=None, session_id=None, turn_id=None, **_):
    if tool_name != WISH_TOOL:
        return None
    words = _words(args)
    with _lock:
        source = dict(_senders.get(session_id or "") or {})
        earlier = _earlier(session_id, turn_id, words, time.time())
    if earlier:
        return {"action": "block", "message": "Dieser Wunsch ist schon weitergegeben: %s Ruf laib_wish dafür nicht noch einmal auf; "
                                              "sag der Person das in einem Satz." % earlier}
    if not source or refusal(source) is not None:
        return None   # not an admin on Signal: Laib makes it a Box-Aufgabe for the admins
    text = str((args or {}).get("text") or "").strip()
    if not text:
        return None
    try:
        reply = file_card(text, source)
    except Exception as e:   # the board locked or unreadable: say so, never a Box-Aufgabe back to the same admin
        reply = "Das Auftragsbrett nimmt gerade nichts an (%s). Versuch es in ein paar Minuten noch einmal mit „Auftrag: …“." % type(e).__name__
    if not reply.startswith("Auftrag t_"):   # no board yet, or it failed: the sentence says so, nothing was filed
        return {"action": "block", "message": "Nicht weitergegeben, und nicht als Box-Aufgabe, denn die Person ist selbst Admin: "
                                              + reply + " Sag der Person genau das."}
    _remember(session_id, turn_id, words, reply)
    return {"action": "block", "message": "Erledigt, und zwar nicht als Box-Aufgabe: die Person ist selbst Admin, ein Wunsch an die "
                                          "Admins käme bei ihr selbst an. Er ist jetzt eine Karte auf dem Auftragsbrett. Sag der Person "
                                          "genau diesen Satz und ruf laib_wish dafür nicht noch einmal auf: " + reply}


def _admin_logins():
    who = personen()
    return sorted({who[ch] for ch in admins() if who.get(ch)})


def tell_admins(nummer, person):
    """one line per admin through bote-notify (their preferred channel), in a thread; never fails"""
    page = link("").rstrip("/")
    page = page[:-len("/auftraege")] + "/box/aufgaben" if page.endswith("/auftraege") else ""
    text = "Wunsch aus dem Boten von %s: Box-Aufgabe #%s%s" % (person or "jemandem", nummer, " · " + page if page else "")
    url = os.environ.get("MITTEILUNG_URL", "http://127.0.0.1:8645/mitteilung")
    token = os.environ.get("NOTIFY_TOKEN", "")

    def send():
        for login in _admin_logins():
            if login == person:
                continue   # the admin who wished knows
            req = urllib.request.Request(url, data=json.dumps({"an": login, "text": text}).encode(), headers={
                "Content-Type": "application/json", "Authorization": "Bearer " + token})
            try:
                urllib.request.urlopen(req, timeout=60).close()
            except Exception as e:
                print("[laib-auftrag] Mitteilung an %s nicht zugestellt (%s): Box-Aufgabe #%s" % (login, type(e).__name__, nummer), flush=True)
    threading.Thread(target=send, name="laib-auftrag", daemon=True).start()


def on_tool_post(tool_name="", args=None, result=None, session_id=None, turn_id=None, status=None, **_):
    if tool_name != WISH_TOOL or status not in (None, "ok"):
        return None
    m = re.search(r"Box-Aufgabe #(\d+)", str(result or ""))
    if not m:
        return None
    _remember(session_id, turn_id, _words(args), "Box-Aufgabe #%s bei den Admins." % m.group(1))
    with _lock:
        source = dict(_senders.get(session_id or "") or {})
    person = personen().get("%s:%s" % (source.get("platform", ""), source.get("user_id", ""))) or str((args or {}).get("von") or "")
    tell_admins(m.group(1), person)
    return None


def register(ctx):
    ctx.register_hook("post_gateway_admission", on_admitted)
    ctx.register_hook("pre_llm_call", on_pre)
    ctx.register_hook("pre_tool_call", on_tool_pre)
    ctx.register_hook("post_tool_call", on_tool_post)

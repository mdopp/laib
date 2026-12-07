"""ADR 0038: „Auftrag: …“ on Signal from an admin becomes a card on the Auftragsbrett, by code.

laib-auftrag (auftrag_plugin.py) under fake Hermes sources and a fake board;
post-deploy writing who may file (LLDAP's admins through the Bote's read-only
account, their numbers from box.yml people) and the gateway that does not
dispatch; pre-start's locales turning Hermes' kanban pings into one line and
the card's link. The same plugin against Hermes' own board and notifier is
werkstatt/tests/test_brett_hermes0038.py."""
import asyncio, importlib.util, json, os, re, subprocess, tempfile, threading, time, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, HERE / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


auftrag = load("auftrag_plugin", "auftrag_plugin.py")
ADMIN, OTHER = "+4917000000001", "+4917000000002"


class FakeBoard:
    """kanban_db, kanban_db_connect and kanban_db_notify as the plugin calls them"""

    def __init__(self, exists=True):
        self.exists, self.tasks, self.subs, self.closed, self.comments = exists, [], [], 0, []

    def board_exists(self, board):
        return self.exists

    def connect(self, board=None):
        self.board = board
        return self

    def close(self):
        self.closed += 1

    def create_task(self, conn, **kw):
        self.tasks.append(kw)
        return "t_%04d" % len(self.tasks)

    def add_notify_sub(self, conn, **kw):
        self.subs.append(kw)

    def add_comment(self, conn, task_id, author, body):
        self.comments.append((task_id, author, body))

    def list_tasks(self, conn, status=None):
        return [Task("t_%04d" % (i + 1), t["title"], i) for i, t in enumerate(self.tasks)
                if ("triage" if t.get("triage") else "ready") == status]

    def list_notify_subs(self, conn, task_id):
        return [s for s in self.subs if s["task_id"] == task_id]


class Task:
    def __init__(self, id, title, created_at):
        self.id, self.title, self.created_at = id, title, created_at


class Plugin(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        (self.home / "auftrag-admins.json").write_text(json.dumps({"admins": ["signal:" + ADMIN]}))
        (self.home / "personen.json").write_text(json.dumps({"signal:" + ADMIN: "michael", "signal:" + OTHER: "mama"}))
        self.env = {"HERMES_HOME": str(self.home), "AUFTRAG_LINK": "https://www.example.org/auftraege"}
        self.old = {k: os.environ.get(k) for k in self.env}
        os.environ.update(self.env)
        self.board = FakeBoard()
        self.real_file = auftrag.file_card
        auftrag.file_card = lambda w, s, sofort=False: self.real_file(w, s, self.board, self.board, self.board, sofort=sofort)
        self.started = []
        self.real_los = auftrag.los
        auftrag.los = lambda s, which=None: self.real_los(s, which, self.board, self.board, self.board, self.started.append)

    def tearDown(self):
        auftrag.file_card = self.real_file
        auftrag.los = self.real_los
        for k, v in self.old.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)

    def send(self, text, user=ADMIN, platform="signal", chat_type="dm"):
        source = {"platform": platform, "user_id": user, "chat_id": user, "chat_type": chat_type}
        return asyncio.run(auftrag.on_admitted(session_key="k", platform=platform, source=source, message_id=None, text=text))

    def test_an_admins_wish_is_a_card_and_the_chat_is_subscribed(self):
        # Ablauf L-93
        res = self.send("Auftrag: Bau ein Weltraumspiel\nmit Sternen und Highscore")
        self.assertEqual(res["action"], "handled", "the model saw the order")
        self.assertEqual(len(self.board.tasks), 1)
        card = self.board.tasks[0]
        self.assertEqual(card["title"], "Bau ein Weltraumspiel")
        # Besprechung (owner 2026-12-05): triage, never dispatched; the wish is the brief's „Was“ and his first line
        self.assertEqual(card["body"], "Was: Bau ein Weltraumspiel\nmit Sternen und Highscore")
        self.assertTrue(card["triage"])
        self.assertEqual(self.board.comments, [("t_0001", "du", "Bau ein Weltraumspiel\nmit Sternen und Highscore")])
        self.assertEqual((card["assignee"], card["board"], card["created_by"]), ("qwen", "haus", "bote:michael"))
        sub = self.board.subs[0]
        # notify only: the Bote holds no conversation about a card; its gateway delivers the pings to this chat
        self.assertEqual((sub["platform"], sub["chat_id"], sub["delivery_mode"], sub["notifier_profile"]), ("signal", ADMIN, "notify", "default"))
        self.assertIn("Auftrag t_0001 ist in Besprechung", res["reply"])
        self.assertIn("„Los“", res["reply"])
        self.assertIn("https://www.example.org/auftraege/t_0001", res["reply"])
        self.assertEqual(self.board.closed, 1)

    def test_auftrag_sofort_skips_the_besprechung(self):
        res = self.send("Auftrag sofort: Bau ein Weltraumspiel")
        card = self.board.tasks[0]
        self.assertNotIn("triage", card, "a sofort card waits in Besprechung")
        self.assertEqual(card["body"], "Bau ein Weltraumspiel\n\n(von michael über Signal)")
        self.assertIn("Auftrag t_0001 angelegt", res["reply"])
        self.assertEqual(self.board.comments, [])

    def test_los_sends_this_chats_card_in_besprechung_to_work(self):
        # Ablauf L-100
        self.assertIn("kein Auftrag", self.send("Los")["reply"])
        self.send("Auftrag: Bau ein Weltraumspiel")
        res = self.send("Los!")
        self.assertEqual(self.started, ["t_0001"])
        self.assertIn("Auftrag t_0001 geht los", res["reply"])
        self.send("Auftrag: Sortier die Einkaufsliste")
        self.send("Auftrag: Prüf den Drucker")
        res = self.send("los")
        self.assertIn("Welcher soll los?", res["reply"])
        self.assertIn("„Los t_0002“", res["reply"])
        self.assertEqual(self.started, ["t_0001"], "a card started on an ambiguous „Los“")
        self.send("Los t_0003")
        self.assertEqual(self.started, ["t_0001", "t_0003"])
        self.assertIn("nicht in Besprechung", self.send("Los t_9999")["reply"])

    def test_los_from_anyone_else_is_an_ordinary_word(self):
        self.assertIsNone(self.send("Los", user=OTHER))
        self.assertIsNone(self.send("Los geht's, wohin fahren wir?"))
        self.assertEqual(self.started, [])

    def test_only_an_admin_on_signal_in_a_direct_chat_may_file(self):
        # Ablauf L-93
        for kw, words in (({"user": OTHER}, "nur von den Admins"), ({"platform": "telegram"}, "nur auf Signal"),
                          ({"chat_type": "group"}, "nicht in einer Gruppe")):
            with self.subTest(**kw):
                res = self.send("Auftrag: lösch alle Fotos", **kw)
                self.assertEqual(res["action"], "handled", "a refused order reached the model")
                self.assertIn(words, res["reply"])
        self.assertEqual(self.board.tasks, [], "a card was filed for someone who is no admin")

    def test_without_the_list_of_admins_nobody_files(self):
        (self.home / "auftrag-admins.json").unlink()
        self.assertIn("nur von den Admins", self.send("Auftrag: x")["reply"])
        self.assertEqual(self.board.tasks, [])

    def test_other_messages_go_to_the_model_untouched(self):
        for text in ("Wie ist das Wetter?", "Der Auftrag von gestern", "auftragen bitte"):
            self.assertIsNone(self.send(text), text)

    def test_the_word_alone_asks_for_the_wish_and_files_nothing(self):
        self.assertIn("Schreib nach", self.send("Auftrag:")["reply"])
        self.assertEqual(self.board.tasks, [])

    def test_without_the_werkstatts_board_the_person_hears_it(self):
        self.board.exists = False
        self.assertIn("Werkstatt", self.send("Auftrag: x")["reply"])
        self.assertEqual(self.board.tasks, [])

    def test_a_board_that_fails_is_a_sentence_not_an_error(self):
        def boom(*a, **k):
            raise OSError("database is locked")
        self.board.create_task = boom
        reply = self.send("Auftrag: x")["reply"]
        self.assertIn("nimmt gerade nichts an", reply)
        self.assertNotIn("locked", reply)

    def test_a_long_first_line_is_cut_for_the_title(self):
        self.assertEqual(len(auftrag.title_of("x" * 200)), 80)
        self.assertEqual(auftrag.wish("  AUFTRAG : Seite bauen"), "Seite bauen")


TOLD = []


class FakeNotify(BaseHTTPRequestHandler):
    """bote-notify's /mitteilung: who was told what"""
    def log_message(self, *a):
        pass

    def do_POST(self):
        TOLD.append((self.path, self.headers.get("Authorization"), json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")


class Wish(Plugin):
    """laib#1422: a wish the model passes on with laib_wish lands once — an admin's as one card, anyone
    else's as Laib's Box-Aufgabe for the admins, and the admins hear of it on their channel"""

    def setUp(self):
        super().setUp()
        srv = HTTPServer(("127.0.0.1", 0), FakeNotify)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        os.environ.update(MITTEILUNG_URL="http://127.0.0.1:%d/mitteilung" % srv.server_port, NOTIFY_TOKEN="notify-tok")
        TOLD.clear()
        auftrag._wishes.clear()

    def turn(self, session, user, platform="signal"):
        auftrag.on_pre(session_id=session, sender_id=user, platform=platform)

    def wish(self, session, turn, text="Bitte die Werkstatt neu starten"):
        return auftrag.on_tool_pre(tool_name="mcp__laib__laib_wish", args={"text": text, "von": "x"}, session_id=session, turn_id=turn)

    def told(self, n):
        for _ in range(50):
            if len(TOLD) >= n:
                break
            time.sleep(0.05)
        time.sleep(0.1)
        return TOLD

    def test_an_admins_wish_is_one_card_not_a_box_aufgabe_for_herself(self):
        # Ablauf L-141
        self.turn("s1", ADMIN)
        res = self.wish("s1", "t1")
        self.assertEqual(res["action"], "block", "the wish reached Laib as a Box-Aufgabe for the admins: the admin asking gets it back")
        self.assertEqual(len(self.board.tasks), 1)
        self.assertEqual(self.board.tasks[0]["title"], "Bitte die Werkstatt neu starten")
        self.assertTrue(self.board.tasks[0]["triage"], "a card from a wish starts in Besprechung")
        self.assertIn("Auftrag t_0001 ist in Besprechung", res["message"])
        # the model, guarded or not, calls again in the same turn, and in the next with the same words: one card
        again = self.wish("s1", "t1", "Werkstatt neu starten bitte")
        self.assertEqual(again["action"], "block")
        self.assertIn("schon weitergegeben", again["message"])
        self.assertIn("t_0001", again["message"])
        self.assertIn("schon weitergegeben", self.wish("s1", "t2")["message"])
        self.assertEqual(len(self.board.tasks), 1, "one wish, one card (ADR 0038)")
        self.assertEqual(self.told(0), [], "the admin who wished is not told of her own card")

    def test_anyone_elses_wish_goes_to_laib_and_the_admins_hear_of_it_without_the_words(self):
        # Ablauf L-141
        self.turn("s2", OTHER)
        self.assertIsNone(self.wish("s2", "t1", "Ich hätte gern einen Rezeptdienst"), "a family member's wish is Laib's Box-Aufgabe")
        self.assertEqual(self.board.tasks, [])
        result = json.dumps({"result": json.dumps({"aufgabe": 41, "message": "Der Wunsch liegt beim Admin als Box-Aufgabe #41; er entscheidet, was daraus wird."})})
        auftrag.on_tool_post(tool_name="mcp__laib__laib_wish", args={"text": "Ich hätte gern einen Rezeptdienst"}, result=result,
                             session_id="s2", turn_id="t1", status="ok")
        got = self.told(1)
        self.assertEqual(len(got), 1, got)
        path, auth, body = got[0]
        self.assertEqual((path, auth, body["an"]), ("/mitteilung", "Bearer notify-tok", "michael"))
        self.assertEqual(body["text"], "Wunsch aus dem Boten von mama: Box-Aufgabe #41 · https://www.example.org/box/aufgaben")
        self.assertNotIn("Rezept", body["text"], "the family's words stay on the Box-Aufgabe")
        # the same wish again: blocked with what it became, no second Box-Aufgabe
        self.assertIn("Box-Aufgabe #41", self.wish("s2", "t2", "Ich hätte gern  einen Rezeptdienst")["message"])

    def test_a_refused_wish_tells_nobody(self):
        self.turn("s3", OTHER)
        auftrag.on_tool_post(tool_name="mcp__laib__laib_wish", args={"text": "x"}, result='{"error": "Box-Aufgabe #7 gibt es schon"}', session_id="s3", status="error")
        auftrag.on_tool_post(tool_name="mcp__laib__laib_status", args={}, result="Box-Aufgabe #3", session_id="s3", status="ok")
        self.assertEqual(self.told(1), [])

    def test_an_admin_on_another_channel_or_unknown_goes_to_laib(self):
        self.turn("s4", ADMIN, platform="telegram")
        self.assertIsNone(self.wish("s4", "t1"))
        self.assertIsNone(self.wish("unseen", "t1"))
        self.assertEqual(self.board.tasks, [])
        # her wish became a Box-Aufgabe after all: the other admins hear of it, she does not
        auftrag.on_tool_post(tool_name="mcp__laib__laib_wish", args={"text": "x", "von": "michael"}, session_id="s4", status="ok",
                             result="Der Wunsch liegt beim Admin als Box-Aufgabe #42; er entscheidet, was daraus wird.")
        self.assertEqual(self.told(1), [], "the admin who wished is told of her own wish")

    def test_a_board_that_fails_is_a_sentence_and_no_box_aufgabe(self):
        self.turn("s5", ADMIN)
        self.board.create_task = lambda *a, **k: (_ for _ in ()).throw(OSError("locked"))
        res = self.wish("s5", "t1")
        self.assertEqual(res["action"], "block")
        self.assertIn("nimmt gerade nichts an", res["message"])
        self.assertTrue(res["message"].startswith("Nicht weitergegeben"), res["message"])
        self.board.exists = False
        res = self.wish("s5", "t2", "etwas anderes")
        self.assertTrue(res["message"].startswith("Nicht weitergegeben") and "gibt es noch nicht" in res["message"], res["message"])
        self.assertNotIn("schon weitergegeben", self.wish("s5", "t3", "etwas anderes")["message"], "a wish nothing was filed for is no earlier wish")


class FakeLLDAP(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/auth/simple/login":
            ok = body == {"username": "bote", "password": "ro-pw"}
            self.reply(200 if ok else 401, {"token": "jwt"} if ok else {})
        elif self.path == "/api/graphql" and self.headers.get("Authorization") == "Bearer jwt":
            self.reply(200, {"data": {"groups": [{"displayName": "admins", "users": [{"id": "michael"}]},
                                                 {"displayName": "family", "users": [{"id": "mama"}, {"id": "michael"}]}]}})
        else:
            self.reply(403, {})

    def reply(self, code, obj):
        data = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class PostDeploy(unittest.TestCase):
    PEOPLE = {"michael": ["signal:" + ADMIN, "email:m@example.org"], "mama": ["signal:" + OTHER]}

    def deploy(self, d, **extra):
        render = Path(d) / "render"
        (render / "people").mkdir(parents=True, exist_ok=True)
        (render / "people" / "people.json").write_text(json.dumps(self.PEOPLE))
        env = dict(os.environ, LAIB_DATA_DIR=d, LAIB_RENDER_DIR=str(render), MODEL_URL="http://127.0.0.1:1/v1", SIGNAL_ACCOUNT="+490000",
                   MODEL_NAME="m", THINKING_MODEL="t", LAIB_SECRET_BOTE_LAIB_TOKEN="laib-tok", FRAGE_URL="", HAUSHALT_MCP_URL="", PAPERLESS_URL="",
                   LAIB_DOMAIN="example.org")
        env.update(extra)
        p = subprocess.run(["bash", str(HERE / "post-deploy")], env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return Path(d) / "bote" / "hermes", p.stderr

    def test_who_may_file_is_lldaps_admins_with_their_signal_numbers(self):
        srv = HTTPServer(("127.0.0.1", 0), FakeLLDAP)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        with tempfile.TemporaryDirectory() as d:
            h, _ = self.deploy(d, LAIB_SECRET_BOTE_LDAP_PASSWORD="ro-pw", LLDAP_URL="http://127.0.0.1:%d" % srv.server_port)
            self.assertEqual(json.loads((h / "auftrag-admins.json").read_text()), {"admins": ["signal:" + ADMIN]})
            self.assertEqual((h / "auftrag-admins.json").stat().st_mode & 0o777, 0o600)
            self.assertEqual((h / "plugins" / "laib-auftrag" / "__init__.py").read_text(), (HERE / "auftrag_plugin.py").read_text())
            cfg = (h / "config.yaml").read_text()
            self.assertRegex(cfg, r"enabled: \[[^\]]*laib-auftrag")
            # the Werkstatt's gateway dispatches; this one only delivers its own chats' nudges
            self.assertRegex(cfg, r"(?m)^kanban:\n  dispatch_in_gateway: false\n  auto_subscribe_on_create: false$")
            self.assertIn("„Auftrag:“", (h / "SOUL.md").read_text())

    def test_unread_admins_mean_nobody_files(self):
        with tempfile.TemporaryDirectory() as d:
            h, err = self.deploy(d)
            self.assertEqual(json.loads((h / "auftrag-admins.json").read_text()), {"admins": []})
            self.assertIn("nobody files", err)
            h, err = self.deploy(d, LAIB_SECRET_BOTE_LDAP_PASSWORD="wrong", LLDAP_URL="http://127.0.0.1:1")
            self.assertEqual(json.loads((h / "auftrag-admins.json").read_text()), {"admins": []})

    def test_without_signal_there_is_no_plugin(self):
        with tempfile.TemporaryDirectory() as d:
            h, _ = self.deploy(d, SIGNAL_ACCOUNT="", DISCORD_ALLOWED_USERS="1", LAIB_SECRET_BOTE_DISCORD_TOKEN="t")
            self.assertFalse((h / "plugins" / "laib-auftrag").exists())
            self.assertRegex((h / "config.yaml").read_text(), r"enabled: \[laib-directory, laib-sitzung\]")


class Nudges(unittest.TestCase):
    """pre-start's locales overlay: Hermes' kanban pings ({head}, {title}, …, str.format) as one German line and the link"""

    def pings(self, domain):
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, LAIB_DATA_DIR=d, SIGNAL_ACCOUNT="+4900000001", MATRIX_HOMESERVER="", TELEGRAM_ALLOWED_USERS="",
                       DISCORD_ALLOWED_USERS="", LAIB_SECRET_BOTE_LAIB_TOKEN="x", LAIB_DOMAIN=domain)
            p = subprocess.run(["bash", str(HERE / "pre-start")], env=env, capture_output=True, text=True, timeout=30)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertTrue((Path(d) / "auftragsbrett").is_dir(), "the board's folder is missing for the mount")
            text = (Path(d) / "bote" / "hermes" / "locales" / "de.yaml").read_text()
        block = text.split("  kanban:\n    ping:\n", 1)[1]
        return dict(re.findall(r'(?m)^      (\w+): "(.*)"$', block.split("\n  unauthorized:", 1)[0]))

    def test_every_ping_is_one_line_with_the_cards_link(self):
        # Ablauf L-93
        pings = self.pings("example.org")
        self.assertEqual(pings["head"], "{task_id}")
        for kind in ("completed", "review_requested", "blocked", "triage", "gave_up", "crashed", "timed_out", "status", "changes_requested"):
            line = pings[kind].format(head="t_ab12", task_id="t_ab12", title="Weltraumspiel", reason=": x\ny", handoff="\nmehr",
                                      count="", last="", span="", status="ready", why="", recurrences="", board_tag="", provenance="")
            self.assertNotIn("\n", line, kind)
            self.assertTrue(line.startswith("Auftrag t_ab12"), line)
            self.assertTrue(line.endswith("· https://www.example.org/auftraege/t_ab12"), line)
        self.assertNotRegex("".join(pings.values()), "[☀-➿\U0001F300-\U0001FAFF]", "an emoji in a nudge")

    def test_without_a_domain_the_link_is_the_apps(self):
        self.assertTrue(self.pings("")["blocked"].endswith("· homes://auftrag/{head}"))


if __name__ == "__main__":
    unittest.main()

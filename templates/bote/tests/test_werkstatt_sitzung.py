"""laib#1421: laib-werkstatt-sitzung, an admin's „Werkstatt-Sitzung …“ on Signal, by code
before the model. Who may ask, the three forms, a restart that ends visibly
(reachable again, or still connecting with the next step), a door that does not
answer, and post-deploy placing it only with Signal and the door's token. The
plugin against the real door: werkstatt/tests/test_tuer1421.py."""
import asyncio, importlib.util, json, os, subprocess, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("werkstatt_sitzung_plugin", HERE / "werkstatt_sitzung_plugin.py")
plugin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plugin)

OWNER = {"platform": "signal", "chat_type": "dm", "user_id": "+4917600000001"}


class Door:
    """the Werkstatt's door as the plugin sees it: answers in order, records the calls"""

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, method, path, timeout=20):
        self.calls.append((method, path))
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]


class Plugin(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        Path(self.d.name, "auftrag-admins.json").write_text(json.dumps({"admins": ["signal:+4917600000001"]}))
        os.environ["HERMES_HOME"] = self.d.name
        self.addCleanup(os.environ.pop, "HERMES_HOME", None)

    def test_only_an_admin_in_a_direct_signal_chat_asks(self):
        door = Door((200, {"sitzungen": []}))
        for src in (dict(OWNER, user_id="+4917600000002"), dict(OWNER, chat_type="group"), dict(OWNER, platform="telegram"), {}):
            said = plugin.handle("Werkstatt-Sitzung homes neu", src, door)
            self.assertTrue(said.startswith("Nach den Werkstatt-Sitzungen"), said)
        self.assertEqual(door.calls, [], "a refused sender reached the door")

    def test_any_other_message_is_not_this_plugins(self):
        self.assertIsNone(plugin.handle("Wie geht es der Werkstatt?", OWNER, Door((200, {}))))
        self.assertIsNone(asyncio.run(plugin.on_admitted(text="Licht an", source=OWNER)))

    def test_every_session(self):
        door = Door((200, {"sitzungen": [{"name": "homes", "zustand": "erreichbar"}, {"name": "laib", "zustand": "nicht erreichbar", "warum": "beendet"}]}))
        said = plugin.handle("Werkstatt-Sitzungen", OWNER, door)
        self.assertIn("homes: erreichbar\nlaib: nicht erreichbar – beendet", said)
        self.assertEqual(door.calls, [("GET", "/sitzungen")])
        self.assertIn("keine Claude-Sitzung", plugin.handle("werkstatt sitzungen?", OWNER, Door((200, {"sitzungen": []}))))

    def test_one_session_with_its_window_and_the_next_step(self):
        door = Door((200, {"name": "homes", "zustand": "nicht erreichbar", "warum": "wartet auf „Allow …?“", "fenster": "❯ 1. Yes"}))
        said = plugin.handle("Werkstatt-Sitzung homes hängt", OWNER, door)
        self.assertEqual(door.calls, [("GET", "/sitzungen/homes")])
        self.assertIn("Im Fenster steht:\n❯ 1. Yes", said)
        self.assertIn("„Werkstatt-Sitzung homes neu“", said)
        self.assertIn("gibt es nicht", plugin.handle("Werkstatt-Sitzung hom", OWNER, Door((404, {"fehler": "Eine Werkstatt-Sitzung „hom“ gibt es nicht (oder sie ist abgeschaltet)."}))))

    def test_a_restart_ends_reachable(self):
        door = Door((200, {"ok": True}), (200, {"zustand": "nicht erreichbar"}), (200, {"zustand": "erreichbar"}))
        said = plugin.handle("Werkstatt-Sitzung homes neu starten", OWNER, door, sleep=lambda _: None)
        self.assertEqual(said, "homes ist neu gestartet und wieder in der Claude-App erreichbar.")
        self.assertEqual(door.calls[0], ("POST", "/sitzungen/homes/neu"))

    def test_a_restart_that_does_not_connect_in_time_says_so_and_what_next(self):
        t = [0.0]
        door = Door((200, {"ok": True}), (200, {"zustand": "nicht erreichbar", "warum": "Remote Control: verbindet"}))
        said = plugin.handle("Werkstatt-Sitzung homes neu", OWNER, door, sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0])
        self.assertIn("noch nicht erreichbar (Remote Control: verbindet)", said)
        self.assertIn("„Werkstatt-Sitzung homes“", said)

    def test_a_refused_restart_is_said_as_the_door_said_it(self):
        said = plugin.handle("Werkstatt-Sitzung homes neu", OWNER, Door((409, {"satz": "homes startet gerade neu; frag in zwei Minuten nach, wie es ihr geht."})))
        self.assertEqual(said, "homes startet gerade neu; frag in zwei Minuten nach, wie es ihr geht.")

    def test_a_door_that_does_not_answer_is_a_sentence_never_a_raw_error(self):
        for form in ("Werkstatt-Sitzungen", "Werkstatt-Sitzung homes", "Werkstatt-Sitzung homes neu"):
            self.assertEqual(plugin.handle(form, OWNER, Door((0, {}))), plugin.SCHWEIGT, form)
        os.environ["WERKSTATT_SITZUNGEN_URL"] = "http://127.0.0.1:1"
        self.addCleanup(os.environ.pop, "WERKSTATT_SITZUNGEN_URL", None)
        reply = asyncio.run(plugin.on_admitted(text="Werkstatt-Sitzungen", source=OWNER))
        self.assertEqual(reply, {"action": "handled", "reply": plugin.SCHWEIGT})


class PostDeploy(unittest.TestCase):
    def run_(self, **values):
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, LAIB_DATA_DIR=d, LAIB_RENDER_DIR=d + "/none", MODEL_URL="http://127.0.0.1:1/v1", SIGNAL_ACCOUNT="+490000",
                       MODEL_NAME="m", THINKING_MODEL="t", LAIB_SECRET_BOTE_LAIB_TOKEN="laib-tok")
            env.update(values)
            p = subprocess.run(["bash", str(HERE / "post-deploy")], env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            h = Path(d, "bote/hermes")
            return (h / "config.yaml").read_text(), (h / "plugins/laib-werkstatt-sitzung/__init__.py").exists(), (h / "SOUL.md").read_text() if (h / "SOUL.md").exists() else ""

    def test_placed_only_with_signal_and_the_doors_token(self):
        conf, placed, soul = self.run_(LAIB_SECRET_WERKSTATT_SITZUNGEN_TOKEN="tok")
        self.assertTrue(placed)
        self.assertIn(", laib-werkstatt-sitzung]", conf)
        conf, placed, _ = self.run_()
        self.assertFalse(placed)
        self.assertNotIn("laib-werkstatt-sitzung", conf)
        conf, placed, _ = self.run_(LAIB_SECRET_WERKSTATT_SITZUNGEN_TOKEN="tok", SIGNAL_ACCOUNT="", TELEGRAM_ALLOWED_USERS="1", LAIB_SECRET_BOTE_TELEGRAM_TOKEN="t")
        self.assertFalse(placed)


if __name__ == "__main__":
    unittest.main()

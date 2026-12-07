"""Owner, 2026-12-07: a long answer on Signal gets one line, then the answer — no line every 30 s.

laib-zwischenruf (zwischenruf_plugin.py) under a fake gateway with the shapes of
Hermes' own (`_session_key_for_source`, `_peek_session_state` → `.turn.agent`,
`.turn.started_ts`, `_delivery_adapter_for` → `.send(chat_id, text, metadata=)`);
the same plugin against Hermes' own classes is in hermes_plugin_proof.py.
post-deploy placing it (only with Signal) and Hermes' heartbeat off for Signal
only are here too."""
import asyncio, dataclasses, importlib.util, os, subprocess, tempfile, time, types, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
HOOK = HERE / "post-deploy"
spec = importlib.util.spec_from_file_location("zwischenruf_plugin", HERE / "zwischenruf_plugin.py")
zw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(zw)
DELAY = 0.05


@dataclasses.dataclass
class Event:
    text: str
    source: object

    def get_command(self):
        return self.text[1:].split()[0] if self.text.startswith("/") and len(self.text) > 1 else None


class Adapter:
    def __init__(self, fail=False):
        self.sent, self.fail = [], fail

    async def send(self, chat_id, content, reply_to=None, metadata=None):
        if self.fail:
            raise ConnectionError("signal-cli weg")
        self.sent.append((chat_id, content, metadata))
        return types.SimpleNamespace(success=True, message_id=None)


class Gateway:
    def __init__(self, adapter=None):
        self.adapter = adapter or Adapter()
        self.turn = types.SimpleNamespace(agent=None, started_ts=0.0)

    def _session_key_for_source(self, source):
        return "agent:main:%s:dm:%s" % (source.platform.value, source.chat_id)

    def _peek_session_state(self, key):
        return types.SimpleNamespace(turn=self.turn) if key == "agent:main:signal:dm:+4917000" else None

    def _delivery_adapter_for(self, source):
        return self.adapter

    def start(self):   # Hermes claims the turn after the hook: agent set, started_ts = now
        self.turn.agent, self.turn.started_ts = object(), time.time()

    def end(self):
        self.turn.agent, self.turn.started_ts = None, 0.0


def source(platform="signal", chat="+4917000"):
    return types.SimpleNamespace(platform=types.SimpleNamespace(value=platform), chat_id=chat, user_id=chat)


class Zwischenruf(unittest.TestCase):
    # Ablauf L-157
    def setUp(self):
        self.old, zw.DELAY = zw.DELAY, DELAY

    def tearDown(self):
        zw.DELAY = self.old

    def run_turn(self, gw, *texts, plat="signal", before=None, after=None, wait=DELAY * 4):
        async def go():
            if before:
                before()
            for t in texts:
                self.assertIsNone(await zw.on_dispatch(event=Event(t, source(plat)), gateway=gw, session_store=None))
            if after:
                after()
            await asyncio.sleep(wait)
        asyncio.run(go())
        return gw.adapter.sent

    def test_a_long_signal_turn_gets_one_line_once(self):
        gw = Gateway()
        sent = self.run_turn(gw, "Recherchier mal, wie hoch der K2 ist", after=gw.start)
        self.assertEqual(sent, [("+4917000", zw.TEXT, {"_interim_send": True})])
        self.assertEqual(zw.TEXT, "Das dauert etwas länger, etwa 1–2 Minuten. Ich schreibe dir, sobald ich die Antwort habe.")

    def test_a_second_message_during_the_turn_brings_no_second_line(self):
        gw = Gateway()

        async def go():
            await zw.on_dispatch(event=Event("Wie hoch ist der K2?", source()), gateway=gw)
            gw.start()
            await asyncio.sleep(0.01)
            await zw.on_dispatch(event=Event("Und der Mount Everest?", source()), gateway=gw)   # queued: the turn started before it
            await asyncio.sleep(DELAY * 4)
        asyncio.run(go())
        self.assertEqual(len(gw.adapter.sent), 1, gw.adapter.sent)

    def test_nothing_when_the_answer_came_first(self):
        gw = Gateway()

        async def go():
            await zw.on_dispatch(event=Event("Bambi an", source()), gateway=gw)
            gw.start()
            await asyncio.sleep(DELAY / 3)
            gw.end()
            await asyncio.sleep(DELAY * 3)
        asyncio.run(go())
        self.assertEqual(gw.adapter.sent, [])

    def test_nothing_for_a_slash_command(self):
        gw = Gateway()
        self.assertEqual(self.run_turn(gw, "/new", after=gw.start), [])
        self.assertEqual(zw._tasks, set())

    def test_nothing_on_another_platform(self):
        gw = Gateway()
        gw._peek_session_state = lambda key: types.SimpleNamespace(turn=gw.turn)   # even with a running turn
        self.assertEqual(self.run_turn(gw, "Wie hoch ist der K2?", plat="telegram", after=gw.start), [])
        self.assertEqual(self.run_turn(gw, "Wie hoch ist der K2?", plat="api_server", after=gw.start), [])

    def test_nothing_for_a_turn_that_ran_before_the_message(self):
        gw = Gateway()
        self.assertEqual(self.run_turn(gw, "Und?", before=gw.start), [])

    def test_never_raises_never_holds_the_dispatch(self):
        gw = Gateway(Adapter(fail=True))
        t0 = time.time()
        sent = self.run_turn(gw, "Wie hoch ist der K2?", after=gw.start, wait=0)
        self.assertLess(time.time() - t0, DELAY, "the hook waited for its check")
        self.assertEqual(sent, [])
        self.assertEqual(self.run_turn(gw, "Wie hoch ist der K2?", after=gw.start), [])   # send raised: said in the log, nothing else
        bare = types.SimpleNamespace()   # a Hermes without the helpers
        self.assertEqual(self.run_turn(types.SimpleNamespace(adapter=Adapter()), "Hallo"), [])
        self.assertIsNone(asyncio.run(zw.on_dispatch(event=None, gateway=bare)))
        self.assertIsNone(asyncio.run(zw.on_dispatch(event=Event("Hallo", source()), gateway=None)))

    def test_post_deploy_places_it_with_signal_and_turns_the_heartbeat_off_for_signal_only(self):
        for signal in ("+490000", ""):
            with tempfile.TemporaryDirectory() as d:
                env = dict(os.environ, LAIB_DATA_DIR=d, LAIB_RENDER_DIR=d + "/none", MODEL_URL="http://127.0.0.1:1/v1", SIGNAL_ACCOUNT=signal,
                           MODEL_NAME="m", THINKING_MODEL="t", LAIB_SECRET_BOTE_LAIB_TOKEN="laib-tok")
                if not signal:
                    env.update(TELEGRAM_ALLOWED_USERS="1", LAIB_SECRET_BOTE_TELEGRAM_TOKEN="t")
                p = subprocess.run(["bash", str(HOOK)], env=env, capture_output=True, text=True, timeout=60)
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                h = Path(d, "bote/hermes")
                conf = (h / "config.yaml").read_text()
                self.assertEqual("laib-zwischenruf" in conf, bool(signal), conf)
                self.assertEqual((h / "plugins/laib-zwischenruf").exists(), bool(signal))
                if signal:
                    self.assertEqual((h / "plugins/laib-zwischenruf/__init__.py").read_text(), (HERE / "zwischenruf_plugin.py").read_text())
                    self.assertIn("name: laib-zwischenruf", (h / "plugins/laib-zwischenruf/plugin.yaml").read_text())
                # Hermes' heartbeat: off for Signal (one line is this plugin's), every 30 s elsewhere (Homes' Sprechen field)
                self.assertIn("\ndisplay:\n  platforms:\n    signal:\n      long_running_notifications: false\n", conf)
                self.assertIn("\n  gateway_notify_interval: 30\n", conf)


if __name__ == "__main__":
    unittest.main()

"""#1423: a conversation with the Bote starts afresh — daily, after a pause, and when Hermes cannot compress it.

laib-sitzung (sitzung_plugin.py) under a fake gateway and session store, the
shapes of Hermes' own (`_session_key_for_source`, `_handle_reset_command`,
`lookup_by_session_key`, `set_session_metadata`, state.db's
`get_compression_ineffective_count`); the same plugin against Hermes' own
classes is in hermes_plugin_proof.py. post-deploy writing its policy is here too."""
import asyncio, dataclasses, datetime, importlib.util, json, os, subprocess, tempfile, threading, time, types, unittest, unittest.mock
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("sitzung_plugin", HERE / "sitzung_plugin.py")
sitzung = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sitzung)
TZ = "Europe/Berlin"


def at(y, mo, d, h, mi=0):
    from zoneinfo import ZoneInfo
    return datetime.datetime(y, mo, d, h, mi, tzinfo=ZoneInfo(TZ)).timestamp()


@dataclasses.dataclass
class Event:
    text: str
    source: object

    def get_command(self):
        return self.text[1:].split()[0] if self.text.startswith("/") and len(self.text) > 1 else None


class Store:
    def __init__(self, entry, strikes=0):
        self.entry, self.meta, self._db = entry, [], types.SimpleNamespace(get_compression_ineffective_count=lambda sid: strikes)

    def lookup_by_session_key(self, key):
        return self.entry if key == "agent:main:signal:dm:+4917000" else None

    def set_session_metadata(self, key, name, value):
        self.meta.append((key, name, value))
        self.entry.metadata[name] = value
        return True


class Gateway:
    def __init__(self, store):
        self.store, self.resets = store, []

    def _session_key_for_source(self, source):
        return "agent:main:signal:dm:" + source.user_id

    async def _handle_reset_command(self, event):
        self.resets.append(event.text)
        self.store.entry = types.SimpleNamespace(session_id="neu", metadata={}, active_turn_token=None,
                                                 updated_at=datetime.datetime.now(), created_at=datetime.datetime.now())
        return "♻ new session"


NOTES = []


class FakeLaib(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        NOTES.append((self.headers.get("Authorization"), json.loads(self.rfile.read(int(self.headers["Content-Length"])))["params"]))
        body = b'{"jsonrpc":"2.0","id":1,"result":{"content":[{"type":"text","text":"ok"}]}}'
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Policy(unittest.TestCase):
    P = {"stunde": 4, "ruhe_stunden": 6, "zeitzone": TZ}

    def test_daily_after_the_hour_in_box_time(self):
        now = at(2026, 12, 7, 8)
        self.assertEqual(sitzung.why(self.P, at(2026, 12, 6, 21, 36), now, 0), "taeglich")
        self.assertIsNone(sitzung.why(self.P, at(2026, 12, 7, 4, 1), now, 0))
        # before today's hour the boundary is yesterday's: a talk at 23:00 goes on at 03:00
        self.assertIsNone(sitzung.why(dict(self.P, ruhe_stunden=None), at(2026, 12, 6, 23), at(2026, 12, 7, 3), 0))
        self.assertEqual(sitzung.why(self.P, at(2026, 12, 6, 3, 59), at(2026, 12, 6, 4, 0), 0), "taeglich")

    def test_after_a_pause(self):
        self.assertEqual(sitzung.why(self.P, at(2026, 12, 7, 8), at(2026, 12, 7, 14), 0), "ruhe")
        self.assertIsNone(sitzung.why(self.P, at(2026, 12, 7, 8), at(2026, 12, 7, 13, 59), 0))

    def test_a_latched_compression_breaker_wins_over_everything(self):
        now = at(2026, 12, 6, 21, 37)
        self.assertEqual(sitzung.why(self.P, now - 60, now, 2), "kompression")
        self.assertEqual(sitzung.why({}, None, now, 3), "kompression")
        self.assertIsNone(sitzung.why(self.P, now - 60, now, 1), "one strike is not the latch: Hermes still compresses")
        self.assertIsNone(sitzung.why(self.P, now - 60, now, None))

    def test_a_rule_left_empty_is_off(self):
        old = at(2026, 11, 1, 12)
        self.assertIsNone(sitzung.why({}, old, at(2026, 12, 7, 8), 0))
        self.assertEqual(sitzung.why({"ruhe_stunden": 6}, old, at(2026, 12, 7, 8), 0), "ruhe")


class Dispatch(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        os.environ["HERMES_HOME"] = self.home.name
        Path(self.home.name, "laib-sitzung.json").write_text(json.dumps({"stunde": 4, "ruhe_stunden": 6, "zeitzone": TZ}))
        Path(self.home.name, "personen.json").write_text('{"signal:+4917000": "anna"}')
        srv = HTTPServer(("127.0.0.1", 0), FakeLaib)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        os.environ.update(LAIB_MCP_URL="http://127.0.0.1:%d/mcp" % srv.server_port, LAIB_TOKEN="bote-tok")
        NOTES.clear()
        self.source = types.SimpleNamespace(platform=types.SimpleNamespace(value="signal"), user_id="+4917000")

    def route(self, last, strikes=0, running=None):
        entry = types.SimpleNamespace(session_id="20261029_170135_alt", metadata={sitzung.META: last}, active_turn_token=running,
                                      updated_at=datetime.datetime.now(), created_at=datetime.datetime.now())
        store = Store(entry, strikes)
        return store, Gateway(store)

    def send(self, gw, store, text):
        return asyncio.run(sitzung.on_dispatch(event=Event(text, self.source), gateway=gw, session_store=store))

    def wait_notes(self, n):
        for _ in range(50):
            if len(NOTES) >= n:
                break
            time.sleep(0.05)
        time.sleep(0.1)

    def test_a_message_after_yesterday_starts_afresh_through_the_new_funnel(self):
        # Ablauf L-140
        store, gw = self.route(time.time() - 30 * 3600)
        self.assertIsNone(self.send(gw, store, "Wie wird das Wetter?"), "the message itself is dispatched as usual")
        self.assertEqual(gw.resets, [""], "one /new, without the person's words as its title")
        self.assertEqual(store.entry.session_id, "neu")
        self.assertIn(sitzung.META, store.entry.metadata, "the new conversation's clock starts with this message")
        self.wait_notes(1)
        self.assertEqual(NOTES, [], "a daily start is no news for the journal")

    def test_a_talk_that_goes_on_keeps_its_session_and_moves_the_clock(self):
        # at noon, so the morning's hour cannot fall between the two messages (it did at 04:09 once)
        noon = at(2026, 12, 7, 12)
        last = noon - 600
        store, gw = self.route(last)
        with unittest.mock.patch.object(sitzung.time, "time", return_value=noon):
            self.send(gw, store, "Und morgen?")
        self.assertEqual(gw.resets, [])
        self.assertGreater(store.entry.metadata[sitzung.META], last)

    def test_the_morning_hour_between_two_messages_starts_afresh_and_only_then(self):
        # the clock is pinned around 04:00 in the box's zone: the boundary itself, not the hour the suite runs at
        for last, now, reset in ((at(2026, 12, 7, 3, 59), at(2026, 12, 7, 4, 1), True),
                                 (at(2026, 12, 7, 4, 0), at(2026, 12, 7, 4, 9), False),
                                 (at(2026, 12, 7, 3, 50), at(2026, 12, 7, 3, 59), False)):
            with self.subTest(last=last, now=now):
                store, gw = self.route(last)
                with unittest.mock.patch.object(sitzung.time, "time", return_value=now):
                    self.send(gw, store, "Und morgen?")
                self.assertEqual(gw.resets, [""] if reset else [])

    def test_a_latched_breaker_starts_afresh_and_says_so_in_the_journal_without_her_words(self):
        # Ablauf L-140
        store, gw = self.route(time.time() - 60, strikes=2)
        self.send(gw, store, "Ja bitte mach das geheime Ding")
        self.assertEqual(gw.resets, [""])
        self.wait_notes(1)
        self.assertEqual(len(NOTES), 1, NOTES)
        auth, params = NOTES[0]
        self.assertEqual((auth, params["name"], params["arguments"]["kind"]), ("Bearer bote-tok", "laib_note", "watch"))
        text = params["arguments"]["text"]
        self.assertIn("anna", text)
        self.assertIn("20261029_170135_alt", text)
        self.assertNotIn("geheime", text, "the person's words never go to the journal")

    def test_a_slash_command_and_a_running_turn_are_left_alone(self):
        store, gw = self.route(time.time() - 30 * 3600)
        self.send(gw, store, "/new")
        self.assertEqual((gw.resets, store.meta), ([], []), "/new rotates itself; here it would rotate twice")
        store, gw = self.route(time.time() - 30 * 3600, strikes=2, running="turn-1")
        self.send(gw, store, "Hallo?")
        self.assertEqual((gw.resets, store.meta), ([], []), "a running turn is not cut, and the clock waits for the next message")

    def test_a_hermes_without_the_helpers_resets_nothing_and_does_not_fail(self):
        store, _ = self.route(time.time() - 30 * 3600)
        self.assertIsNone(self.send(types.SimpleNamespace(), store, "Hallo"))
        self.assertEqual(store.entry.session_id, "20261029_170135_alt")

    def test_a_route_from_before_the_plugin_uses_hermes_updated_at_once(self):
        store, gw = self.route(None)
        store.entry.metadata = {}
        store.entry.updated_at = datetime.datetime.now() - datetime.timedelta(days=2)
        self.send(gw, store, "Hallo")
        self.assertEqual(gw.resets, [""], "the October session ends on the first message after the update")


class Repeat(unittest.TestCase):
    """laib#1422: after Hermes' guard halted laib_propose and the person wrote „weiter“, the Bote started the same
    refused calls again. A tool refused three times in a row in a conversation is blocked there."""

    def setUp(self):
        sitzung._refused.clear()

    def refuse(self, session="s1", tool="mcp__laib__laib_propose", error_type="tool_error"):
        sitzung.on_tool_post(tool_name=tool, session_id=session, status="error", error_type=error_type,
                             error_message="laib: over MCP a proposal needs content: --patch …")

    def test_the_third_refusal_blocks_the_tool_for_the_rest_of_the_conversation(self):
        # Ablauf L-141
        for _ in range(2):
            self.refuse()
            self.assertIsNone(sitzung.on_tool_pre(tool_name="mcp__laib__laib_propose", session_id="s1"))
        self.refuse()
        res = sitzung.on_tool_pre(tool_name="mcp__laib__laib_propose", session_id="s1")
        self.assertEqual(res["action"], "block")
        self.assertIn("laib_propose ist in diesem Gespräch 3-mal", res["message"])
        self.assertIn("needs content", res["message"], "the model is told why it was refused")
        self.assertIn("„weiter“", res["message"])
        # the next turn („weiter“) is the same conversation: still blocked; another tool and another conversation are not
        self.assertEqual(sitzung.on_tool_pre(tool_name="mcp__laib__laib_propose", session_id="s1")["action"], "block")
        self.assertIsNone(sitzung.on_tool_pre(tool_name="mcp__laib__laib_status", session_id="s1"))
        self.assertIsNone(sitzung.on_tool_pre(tool_name="mcp__laib__laib_propose", session_id="s2"))

    def test_a_success_forgets_and_a_plugins_own_block_is_no_refusal(self):
        self.refuse()
        self.refuse()
        sitzung.on_tool_post(tool_name="mcp__laib__laib_propose", session_id="s1", status="ok")
        self.refuse()
        self.assertIsNone(sitzung.on_tool_pre(tool_name="mcp__laib__laib_propose", session_id="s1"))
        for _ in range(3):
            self.refuse(tool="mcp__laib__laib_wish", error_type="plugin_block")
        self.assertIsNone(sitzung.on_tool_pre(tool_name="mcp__laib__laib_wish", session_id="s1"),
                          "laib-auftrag's card for an admin's wish is a block too, and no refusal")

    def test_the_block_ends_half_an_hour_after_the_last_try(self):
        for _ in range(3):
            self.refuse()
        sitzung._refused[("s1", "mcp__laib__laib_propose")][1] -= sitzung.FORGET + 1
        self.assertIsNone(sitzung.on_tool_pre(tool_name="mcp__laib__laib_propose", session_id="s1"))


class PostDeploy(unittest.TestCase):
    def run_hook(self, **env):
        d = tempfile.mkdtemp()
        e = dict(os.environ, LAIB_DATA_DIR=d, LAIB_RENDER_DIR=d + "/none", MODEL_URL="http://127.0.0.1:1/v1", MODEL_NAME="m",
                 THINKING_MODEL="t", LAIB_TZ=TZ, SIGNAL_ACCOUNT="+490000", LAIB_SECRET_BOTE_LAIB_TOKEN="x", **env)
        p = subprocess.run(["bash", str(HERE / "post-deploy")], env=e, capture_output=True, text=True, timeout=60)
        return p, Path(d, "bote/hermes")

    def test_the_policy_and_the_plugin_are_written(self):
        p, h = self.run_hook()
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads((h / "laib-sitzung.json").read_text()), {"stunde": 4, "ruhe_stunden": 6, "zeitzone": TZ})
        self.assertEqual((h / "plugins/laib-sitzung/__init__.py").read_text(), (HERE / "sitzung_plugin.py").read_text())
        self.assertIn("laib-sitzung", (h / "config.yaml").read_text())
        self.assertIn("/new", (h / "SOUL.md").read_text(), "the SOUL tells people how to start afresh")
        p, h = self.run_hook(SESSION_RESET_HOUR="", SESSION_IDLE_HOURS="12")
        self.assertEqual(json.loads((h / "laib-sitzung.json").read_text()), {"stunde": None, "ruhe_stunden": 12, "zeitzone": TZ})
        for k, bad in (("SESSION_RESET_HOUR", "24"), ("SESSION_RESET_HOUR", "4 Uhr"), ("SESSION_IDLE_HOURS", "0"), ("SESSION_IDLE_HOURS", "-1")):
            p, _ = self.run_hook(**{k: bad})
            self.assertNotEqual(p.returncode, 0, (k, bad))
            self.assertIn(k, p.stderr)
        vals = (HERE / "values.example.yml").read_text()
        self.assertIn("SESSION_RESET_HOUR: 4", vals)
        self.assertIn("SESSION_IDLE_HOURS: 6", vals)


if __name__ == "__main__":
    unittest.main()

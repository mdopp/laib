"""music-assistant-party.py (owner 2026-12-27), Homes' button for the party, against a fake Music Assistant."""
import datetime, importlib.machinery, importlib.util, json, os, socket, subprocess, sys, tempfile, threading, time, unittest, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "music-assistant-party.py"
loader = importlib.machinery.SourceFileLoader("party", str(SCRIPT))
door = importlib.util.module_from_spec(importlib.util.spec_from_loader("party", loader))
loader.exec_module(door)
MA = {}


class FakeMA(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        code, out = 200, None
        if MA["down"] or self.headers.get("Authorization") != "Bearer ma-token":
            code = 503
        elif b["command"] == "config/providers":
            out = [{"instance_id": "party"}]
        elif b["command"] == "config/providers/save":
            MA["values"] = b["args"]["values"]
        elif b["command"] == "party/url":
            out = "https://music.example/?join=GEHEIM" if (MA["values"] or {}).get("enable_guest_access") else None
        data = json.dumps(out).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class TheDoor(unittest.TestCase):
    def setUp(self):
        MA.update(values=None, down=False)
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeMA)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.tmp = tempfile.TemporaryDirectory()
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.p = None

    def tearDown(self):
        self.stop()
        self.srv.shutdown()
        self.srv.server_close()
        self.tmp.cleanup()

    def start(self, party="off"):
        env = {"PATH": os.environ["PATH"], "MA_URL": f"http://127.0.0.1:{self.srv.server_port}", "MA_TOKEN": "ma-token", "PARTY": party,
               "PARTY_KEY": "homes-key", "STATUS_DIR": self.tmp.name, "PORT": str(self.port), "POLL_S": "0.1"}
        self.p = subprocess.Popen([sys.executable, str(SCRIPT)], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.wait(lambda: self.ask(key="falsch")[0] == 401)

    def stop(self):
        if not self.p:
            return ""
        self.p.terminate()
        out, self.p = self.p.communicate(timeout=10)[0], None
        return out

    def wait(self, so):
        end = time.monotonic() + 10
        while not so():
            self.assertLess(time.monotonic(), end)
            time.sleep(0.05)

    def ask(self, body=None, key="homes-key", path="/party"):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=None if body is None else json.dumps(body).encode(), headers={"Authorization": "Bearer " + key})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
        except OSError:
            return 0, None

    # Ablauf L-222
    def test_one_tap_opens_it_one_closes_it_and_a_restart_changes_nothing(self):
        self.start()
        self.assertEqual(self.ask(), (200, {"an": False, "bis": None, "link": None}))
        code, a = self.ask({"an": True})
        self.assertEqual((code, a["an"], a["link"]), (200, True, "https://music.example/?join=GEHEIM"))
        self.assertGreater(a["bis"], time.time() + 3 * 3600 - 60)
        self.assertEqual((MA["values"]["enable_guest_access"], MA["values"]["enable_skip_song"]), (True, False))
        self.assertEqual(self.ask({"an": True})[1]["bis"], a["bis"], "a second tap moved the end")
        out = self.stop()
        self.start()
        self.assertEqual(self.ask()[1], a)
        self.assertEqual(self.ask({"an": False}), (200, {"an": False, "bis": None, "link": None}))
        self.assertEqual(MA["values"], {"enable_guest_access": False})
        self.assertNotIn("GEHEIM", out + self.stop())

    # Ablauf L-222
    def test_it_ends_by_itself_also_when_music_assistant_was_away(self):
        MA.update(values={"enable_guest_access": True}, down=True)
        (Path(self.tmp.name) / door.KEEP).write_text(json.dumps({"bis": time.time() - 1}))
        self.start()
        time.sleep(0.4)
        MA["down"] = False
        self.wait(lambda: MA["values"] == {"enable_guest_access": False})
        self.wait(lambda: door.open_until(self.tmp.name) == 0)

    def test_without_the_key_or_with_anything_else_nothing_moves(self):
        self.start()
        self.assertEqual(self.ask({"an": True}, key="falsch")[0], 401)
        self.assertEqual(self.ask({"an": True}, path="/api")[0], 404)
        for body in ({"an": "ja"}, {}, []):
            self.assertEqual(self.ask(body)[0], 400)
        self.assertIsNone(MA["values"])
        MA["down"] = True
        self.assertEqual(self.ask({"an": True})[0], 502)

    def test_the_owners_always_open_party_is_not_the_buttons(self):
        MA["values"] = {"enable_guest_access": True}
        self.start(party="on")
        code, a = self.ask({"an": False})
        self.assertEqual((code, a["an"], a["bis"]), (200, True, None))
        self.assertEqual(MA["values"], {"enable_guest_access": True})

    def test_the_end_is_the_next_morning_never_within_three_hours(self):
        at = lambda *a: datetime.datetime(2026, 12, *a)
        self.assertEqual(door.next_end(at(27, 20, 14)), at(28, 6))
        self.assertEqual(door.next_end(at(28, 1, 30)), at(28, 6))
        self.assertEqual(door.next_end(at(28, 5, 0)), at(29, 6))


if __name__ == "__main__":
    unittest.main()

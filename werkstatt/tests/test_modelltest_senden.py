"""werkstatt modelltest → the page Modelltest (laib-apps' app modelltest): each run after every task and at its end,
the progress, a queue when the app is away, the backfill; sending never fails a run."""
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "modelltest"))
import senden  # noqa: E402

KEY = "s" * 32


class App:
    """the app's two routes, as laib-apps apps/modelltest/server.py answers them"""

    def __init__(self):
        self.laeufe, self.staende, self.weg = {}, [], False
        app = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if app.weg:
                    self.send_response(503)
                elif self.headers.get("Authorization") != "Bearer " + KEY:
                    self.send_response(401)
                elif self.path == "/api/lauf":
                    app.laeufe[body["id"]] = body
                    self.send_response(200)
                elif self.path == "/api/fortschritt":
                    app.staende.append(body)
                    self.send_response(200)
                else:
                    self.send_response(404)
                self.end_headers()

            def log_message(self, *a):
                pass

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_port}"

    def stop(self):
        self.srv.shutdown()


def lauf(lid="20261208-204508-qwen4-q4-agent", n=1):
    return {"format": 1, "id": lid, "modell": "qwen4-q4", "aufgaben": [{"suite": "schwer", "id": f"a{i}"} for i in range(n)]}


class Senden(unittest.TestCase):
    def setUp(self):
        self.app = App()
        self.tmp = tempfile.TemporaryDirectory()
        self.ablage = Path(self.tmp.name)
        self.env = mock.patch.dict(os.environ, {"WERKSTATT_MODELLTEST_URL": self.app.url, "WERKSTATT_MODELLTEST_TOKEN": KEY,
                                                "WERKSTATT_DIENSTE": str(self.ablage / "keine.json")})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.app.stop()
        self.tmp.cleanup()

    def test_a_run_and_the_progress_reach_the_app(self):
        self.assertIsNone(senden.lauf(lauf(), self.ablage))
        self.assertIsNone(senden.fortschritt({"laeuft": True, "n": 1, "von": 13}))
        self.assertEqual(self.app.laeufe["20261208-204508-qwen4-q4-agent"]["aufgaben"], [{"suite": "schwer", "id": "a0"}])
        self.assertEqual(self.app.staende, [{"laeuft": True, "n": 1, "von": 13}])
        self.assertFalse((self.ablage / "senden").exists())

    def test_the_app_away_keeps_the_newest_copy_and_sends_it_later(self):
        self.app.weg = True
        self.assertEqual(senden.lauf(lauf(n=1), self.ablage), "Antwort 503")
        self.assertEqual(senden.lauf(lauf(n=2), self.ablage), "Antwort 503")
        self.assertEqual(senden.lauf(lauf("20261208-210000-gemma-agent"), self.ablage), "Antwort 503")
        q = sorted(p.name for p in (self.ablage / "senden").glob("*.json"))
        self.assertEqual(q, ["20261208-204508-qwen4-q4-agent.json", "20261208-210000-gemma-agent.json"])
        self.assertIsNotNone(senden.fortschritt({"laeuft": True}))   # said, not raised, not queued
        self.app.weg = False
        self.assertIsNone(senden.lauf(lauf("20261208-220000-bonsai-agent"), self.ablage))
        self.assertEqual(len(self.app.laeufe["20261208-204508-qwen4-q4-agent"]["aufgaben"]), 2)
        self.assertEqual(set(self.app.laeufe), {"20261208-204508-qwen4-q4-agent", "20261208-210000-gemma-agent",
                                                "20261208-220000-bonsai-agent"})
        self.assertEqual(list((self.ablage / "senden").glob("*")), [])

    def test_nothing_answering_never_raises(self):
        with mock.patch.dict(os.environ, {"WERKSTATT_MODELLTEST_URL": "http://127.0.0.1:9"}):
            self.assertIsNotNone(senden.lauf(lauf(), self.ablage))
            self.assertIsNotNone(senden.fortschritt({}))
        with mock.patch.object(senden, "post", side_effect=RuntimeError("kaputt")):
            self.assertEqual(senden.lauf(lauf(), self.ablage), "kaputt")
            self.assertEqual(senden.fortschritt({}), "kaputt")

    def test_a_wrong_key_is_kept_for_later(self):
        with mock.patch.dict(os.environ, {"WERKSTATT_MODELLTEST_TOKEN": "falsch"}):
            self.assertEqual(senden.lauf(lauf(), self.ablage), "Antwort 401")
        self.assertEqual(self.app.laeufe, {})
        self.assertTrue((self.ablage / "senden" / "20261208-204508-qwen4-q4-agent.json").exists())

    def test_without_a_page_nothing_is_sent_or_kept(self):
        with mock.patch.dict(os.environ, {"WERKSTATT_MODELLTEST_URL": "", "WERKSTATT_MODELLTEST_TOKEN": ""}):
            self.assertEqual(senden.lauf(lauf(), self.ablage), "keine Seite eingerichtet")
            self.assertEqual(senden.alle(self.ablage, say=lambda _: None), 1)
        self.assertFalse((self.ablage / "senden").exists())

    def test_the_key_from_the_entrypoints_file(self):
        d = self.ablage / "dienste.json"
        d.write_text(json.dumps({"messen": {"url": "x", "token": "y"}, "modelltest": {"url": self.app.url + "/", "token": KEY}}))
        with mock.patch.dict(os.environ, {"WERKSTATT_MODELLTEST_URL": "", "WERKSTATT_MODELLTEST_TOKEN": "", "WERKSTATT_DIENSTE": str(d)}):
            self.assertEqual(senden.ziel(), (self.app.url, KEY))

    def test_the_backfill_sends_every_stored_run_and_writes_nothing(self):
        ordner = self.ablage / "laeufe"
        ordner.mkdir()
        for lid in ("20261206-091825-qwen4-q3-agent", "20261207-091825-claude-agent"):
            (ordner / f"{lid}.json").write_text(json.dumps(lauf(lid)))
        (ordner / "kaputt.json").write_text("{")
        vorher = sorted(p.name for p in self.ablage.rglob("*"))
        out = []
        self.assertEqual(senden.alle(ordner, say=out.append), 1)
        self.assertEqual(set(self.app.laeufe), {"20261206-091825-qwen4-q3-agent", "20261207-091825-claude-agent"})
        self.assertIn("2 Läufe an die Seite gesendet, 1 nicht.", out[-1])
        self.assertEqual(sorted(p.name for p in self.ablage.rglob("*")), vorher)


class ImLauf(unittest.TestCase):
    """the run loop hands each write of a run and each task's start to the sender"""

    def test_schreiben_sends_a_run_and_nothing_else(self):
        import modelltest
        with tempfile.TemporaryDirectory() as t, mock.patch.object(modelltest.senden, "lauf") as gesendet:
            modelltest.schreiben(Path(t) / "laeufe" / "x.json", {"id": "x"})
            modelltest.schreiben(Path(t) / "ergebnisse.json", {"id": "y"})
        self.assertEqual([c.args[0] for c in gesendet.call_args_list], [{"id": "x"}])

    def test_stand_says_task_n_of_m(self):
        import modelltest
        erg = {"id": "l", "modell": "qwen4-q4", "suiten": {"schwer": {}}, "modus": "agent", "denken": "hoch", "web": "an",
               "skill": None, "datum": "2026-12-08T20:45:08+00:00"}
        s = modelltest.stand(erg, 4, 13, {"suite": "schwer", "id": "sql"}, 1)
        self.assertEqual((s["laeuft"], s["n"], s["von"], s["aufgabe"]["id"], s["aufgabe"]["probe"]), (True, 4, 13, "sql", 1))
        self.assertEqual(s["bedingungen"], "agent · Denken hoch · mit Websuche")
        fertig = modelltest.stand(erg, 13, 13, laeuft=False)
        self.assertFalse(fertig["laeuft"])
        self.assertIsNotNone(fertig["ende"])


if __name__ == "__main__":
    unittest.main()

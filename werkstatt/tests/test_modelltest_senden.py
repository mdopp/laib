"""werkstatt modelltest → the page Modelltest (laib-apps' app modelltest): each run after every task and at its end,
the progress, a queue when the app is away, the backfill; sending never fails a run."""
import importlib.util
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
import plan  # noqa: E402
import senden  # noqa: E402

KEY = "s" * 32


class App:
    """the app's two routes, as laib-apps apps/modelltest/server.py answers them"""

    def __init__(self):
        self.laeufe, self.staende, self.weg = {}, [], False
        self.plan, self.meldungen, self.modelle = [], [], None
        app = self

        class H(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                ok = self.headers.get("Authorization") == "Bearer " + KEY and self.path == "/api/plan"
                b = json.dumps({"plan": app.plan}).encode()
                self.send_response(200 if ok else 401)
                self.end_headers()
                if ok:
                    self.wfile.write(b)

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
                elif self.path == "/api/modelle":
                    app.modelle = body
                    self.send_response(200)
                elif self.path.startswith("/api/plan/"):
                    nr = int(self.path.rsplit("/", 1)[1])
                    app.meldungen.append((nr, body))
                    for x in app.plan:
                        if x["nr"] == nr:
                            x["status"] = body["status"]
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


class Plan(unittest.TestCase):
    """the owner's queue on the page (2026-12-09): `werkstatt modelltest plan` runs item after item and says how each went"""

    def setUp(self):
        self.app = App()
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"WERKSTATT_MODELLTEST_URL": self.app.url, "WERKSTATT_MODELLTEST_TOKEN": KEY,
                                                "WERKSTATT_DIENSTE": str(Path(self.tmp.name) / "keine.json")})
        self.env.start()
        self.out, self.gelaufen = [], []

    def tearDown(self):
        self.env.stop()
        self.app.stop()
        self.tmp.cleanup()

    def lauf(self, modell, suiten, n, nr):
        self.gelaufen.append((modell, suiten, n, nr))
        if modell.startswith("kaputt"):
            raise RuntimeError("llama kennt kein Modell kaputt.")
        return {"id": f"lauf-{nr}", "vollstaendig": nr != 3, "abbruch": "abgebrochen nach 2 von 13 Aufgaben" if nr == 3 else None}

    def test_every_queued_item_runs_in_order_and_says_how_it_ended(self):
        self.app.plan = [{"nr": 1, "modell": "qwen4-q4", "art": "leiter", "suite": "schwer", "wiederholungen": 1, "status": "geplant"},
                         {"nr": 2, "modell": "bonsai-27b", "art": "leiter_pruefer", "pruefer": "qwen4-q4", "suite": "real",
                          "wiederholungen": 2, "status": "geplant"},
                         {"nr": 3, "modell": "gemma-4-12b", "art": "einfach", "suite": "alle", "wiederholungen": 9, "status": "geplant"},
                         {"nr": 4, "modell": "kaputt", "art": "einfach", "suite": "schwer", "status": "geplant"},
                         {"nr": 5, "modell": "x; rm -rf", "art": "einfach", "suite": "schwer", "status": "geplant"},
                         {"nr": 6, "modell": "alt", "art": "einfach", "suite": "schwer", "status": "fertig"}]
        code = plan.abarbeiten(self.lauf, lambda s: [s], lambda: None, say=self.out.append)
        self.assertEqual(code, 0)
        self.assertEqual(self.gelaufen, [("leiter:qwen4-q4", ["schwer"], 1, 1), ("leiter:bonsai-27b>qwen4-q4", ["real"], 2, 2),
                                         ("gemma-4-12b", ["alle"], 5, 3), ("kaputt", ["schwer"], 1, 4)])
        m = {nr: [b for n, b in self.app.meldungen if n == nr] for nr in range(1, 6)}
        self.assertEqual(m[1], [{"status": "laeuft"}, {"status": "fertig", "lauf": "lauf-1", "satz": None}])
        self.assertEqual(m[3][-1], {"status": "fehler", "lauf": "lauf-3", "satz": "abgebrochen nach 2 von 13 Aufgaben"})
        self.assertEqual(m[4][-1], {"status": "fehler", "satz": "llama kennt kein Modell kaputt."})
        self.assertEqual(m[5], [{"status": "fehler", "satz": "unbekannter Eintrag: x; rm -rf (einfach)"}], "never run, never a shell word")
        self.assertIn("Nichts mehr geplant.", self.out)

    def test_the_log_says_each_items_end_with_the_pages_sentence(self):
        """2026-12-10: plan 2 (a preset llama no longer has) ended with nothing in plan.log"""
        self.app.plan = [{"nr": 2, "modell": "kaputt", "art": "einfach", "suite": "schwer", "status": "geplant"},
                         {"nr": 3, "modell": "gemma", "art": "einfach", "suite": "schwer", "status": "geplant"}]
        plan.abarbeiten(self.lauf, lambda s: [s], lambda: None, say=self.out.append)
        self.assertIn("Plan 2: Fehler: llama kennt kein Modell kaputt.", self.out)
        self.assertIn("Plan 3: Fehler: abgebrochen nach 2 von 13 Aufgaben (lauf-3)", self.out)

    def test_a_held_gpu_or_the_hours_stop_before_the_next_item_and_an_old_running_one_is_closed(self):
        self.app.plan = [{"nr": 7, "modell": "a", "art": "einfach", "suite": "schwer", "status": "laeuft"},
                         {"nr": 8, "modell": "b", "art": "einfach", "suite": "schwer", "status": "geplant"}]
        self.assertEqual(plan.abarbeiten(self.lauf, lambda s: [s], lambda: "bote", say=self.out.append), 0)
        self.assertEqual(self.gelaufen, [])
        self.assertEqual(self.app.meldungen[0][0], 7)
        self.assertIn("unterbrochen", self.app.meldungen[0][1]["satz"])
        self.assertIn("belegt (bote)", self.out[-1])
        uhr = iter([0, 7 * 3600])
        self.assertEqual(plan.abarbeiten(self.lauf, lambda s: [s], lambda: None, say=self.out.append, stunden=6,
                                         clock=lambda: next(uhr)), 0)
        self.assertEqual(self.gelaufen, [])

    def test_without_a_page_there_is_no_plan(self):
        with mock.patch.dict(os.environ, {"WERKSTATT_MODELLTEST_URL": ""}):
            self.assertEqual(plan.abarbeiten(self.lauf, lambda s: [s], lambda: None, say=self.out.append), 3)
        with mock.patch.dict(os.environ, {"WERKSTATT_MODELLTEST_TOKEN": "falsch"}):
            self.assertEqual(plan.abarbeiten(self.lauf, lambda s: [s], lambda: None, say=self.out.append), 1)
        self.assertIn("Antwort 401", self.out[-1])

    def test_the_presets_go_to_the_page(self):
        self.assertIsNone(plan.modelle_senden([{"id": "qwen4-q4", "label": "Qwen 4 Q4 (Test)", "ctx": 98304, "status": {"args": ["x"]}},
                                               {"id": "haus", "household": True}]))
        self.assertEqual(self.app.modelle["modelle"][0], {"id": "qwen4-q4", "label": "Qwen 4 Q4 (Test)", "short": None,
                                                          "household": False, "ctx": 98304})
        self.assertNotIn("status", json.dumps(self.app.modelle))


def modelltest_modul():
    spec = importlib.util.spec_from_file_location("modelltest", HERE.parent / "modelltest" / "modelltest.py")
    mt = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mt)
    return mt


class Katalog(unittest.TestCase):
    """the tasks go with every run: what the model reads, what its folder holds beside it, how it is scored and what the
    scoring expects (owner 2026-12-10: „fehlen da Anhänge und Antworten?“); the page is an admin's, the suites made up"""

    def test_each_suite_describes_its_tasks_with_what_the_scoring_expects(self):
        mt = modelltest_modul()
        k = plan.katalog(list(mt.SUITEN), mt.aufgaben, mt.version)
        self.assertEqual(set(k), set(mt.SUITEN))
        for s, v in k.items():
            self.assertEqual(v["version"], mt.version(s))
            for e, a in zip(v["aufgaben"], mt.aufgaben(s), strict=True):
                self.assertTrue(e["titel"] and e["wie"] and e["auftrag"], (s, e["id"]))
                for feld in ("tests", "referenz", "soll", "wahr", "pruefungen", "fakten", "schema"):   # the hidden parts too
                    if feld in a:
                        self.assertEqual(e["erwartet"][feld], a[feld], (s, e["id"], feld))
                self.assertFalse({"prompt", "id", "suite"} & set(e["erwartet"]), (s, e["id"]))
                json.dumps(e)   # as the page gets it
                if a["art"] in mt.agent.ABLAGE:   # a card: its folder holds the brief's result file and the visible check
                    self.assertEqual(e["ordner"], {"ergebnis": mt.agent.ABLAGE[a["art"]][0], "pruefe": mt.agent.oeffentlich(a)})
                else:
                    self.assertNotIn("ordner", e)
        schwer = {e["id"]: e for e in k["schwer"]["aufgaben"]}
        self.assertIn("pruefe.py", schwer["muell"]["auftrag"], "the card's brief, as the model gets it")
        muell = next(a for a in mt.aufgaben("schwer") if a["id"] == "muell")
        self.assertEqual(schwer["muell"]["verdeckt"], len(muell["tests"]))
        self.assertEqual(schwer["muell"]["ordner"]["pruefe"]["faelle"], muell["tests"][:1], "the one public case")
        self.assertTrue(schwer["dns"]["richter"])
        self.assertTrue(schwer["dns"]["rubrik"]["muss"] and schwer["dns"]["rubrik"]["nicht"])
        self.assertTrue(schwer["dns"]["erwartet"]["referenz"], "the owner's reference, for him")
        haus = k["haushalt"]["aufgaben"][0]
        self.assertEqual(haus["auftrag"], "Mach im Wohnzimmer das Licht aus", "the Bote's message as it is")
        self.assertEqual(haus["erwartet"]["soll"], mt.aufgaben("haushalt")[0]["soll"])


class Antworten(unittest.TestCase):
    """each task's answers go with the run to its page, read from antworten/ and nowhere else"""

    def test_the_answers_text_the_first_tiers_and_a_games_picture_go_along_and_nothing_outside(self):
        mt = modelltest_modul()
        with tempfile.TemporaryDirectory() as t, mock.patch.dict(os.environ, {"WERKSTATT_MODELLTEST_DIR": t}):
            d = Path(t) / "antworten" / "l"
            d.mkdir(parents=True)
            (d / "basis-pal-1.md").write_text("```python\ndef is_palindrome(s): ...\n```")
            (d / "basis-pal-1.erste.md").write_text("erst")
            (d / "real-asteroid-1.md").write_text("x" * (mt.ANTWORT_ZEICHEN + 5))
            (d / "real-asteroid-1.png").write_bytes(b"\x89PNG")
            (Path(t) / "geheim.txt").write_text("nicht")
            erg = {"id": "l", "suiten": {}, "aufgaben": [
                {"id": "pal", "antwort": "antworten/l/basis-pal-1.md", "antwort_erste": "antworten/l/basis-pal-1.erste.md"},
                {"id": "asteroid", "antwort": "antworten/l/real-asteroid-1.md"},
                {"id": "weg", "antwort": "antworten/l/../../geheim.txt"}, {"id": "keine"}]}
            out = mt.mit_katalog(erg)
        pal, ast, weg, keine = out["aufgaben"]
        self.assertIn("def is_palindrome", pal["antwort_text"])
        self.assertEqual(pal["antwort_erste_text"], "erst")
        self.assertTrue(ast["antwort_text"].endswith("(gekürzt)"))
        self.assertEqual(ast["antwort_bild"], "iVBORw==")
        self.assertNotIn("antwort_text", weg, "never a file outside antworten/")
        self.assertEqual(keine, {"id": "keine"})
        self.assertNotIn("antwort_text", erg["aufgaben"][0], "the run's own file keeps only the paths")


class Routine(unittest.TestCase):
    """modelltest-plan (ADR 0039 §5): at night, only while nobody holds the GPU and no test runs, the plan in the background"""

    def setUp(self):
        spec = importlib.util.spec_from_file_location("plan_routine", HERE.parent / "routinen" / "eingebaut" / "modelltest-plan" / "run.py")
        self.r = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.r)

    def test_a_running_test_is_seen_and_the_routine_itself_is_not(self):
        self.assertTrue(self.r.laeuft_schon(["  812 python3 /opt/werkstatt/modelltest/modelltest.py run qwen4-q4 --suite schwer"]))
        self.assertTrue(self.r.laeuft_schon(["  90 python3 /opt/werkstatt/werkstattctl.py modelltest plan --stunden 6"]))
        self.assertFalse(self.r.laeuft_schon([f"{os.getpid()} python3 modelltest.py plan", "  77 python3 -I run.py",
                                              "  78 python3 modelltest.py vergleich"]))

    def test_the_gpu_held_or_silent_says_who_or_why(self):
        class Antwort:
            def __init__(self, d): self.d = d
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return json.dumps(self.d).encode()
        self.assertIsNone(self.r.gpu_belegt(lambda url, timeout: Antwort({"state": "none"})))
        self.assertEqual(self.r.gpu_belegt(lambda url, timeout: Antwort({"state": "ready", "holder": "werkstatt"})), "werkstatt")
        def weg(url, timeout):
            raise OSError("nicht da")
        self.assertIn("antwortet nicht", self.r.gpu_belegt(weg))

    def test_the_plan_starts_in_its_own_session_and_the_script_returns(self):
        with tempfile.TemporaryDirectory() as d:
            self.r.ABLAGE = Path(d)
            gestartet = []
            log = self.r.starten(lambda args, **kw: gestartet.append((args, kw)))
            args, kw = gestartet[0]
            self.assertEqual(args[-3:], ["plan", "--stunden", "6"])
            self.assertTrue(kw["start_new_session"])
            self.assertIs(kw["stdin"], __import__("subprocess").DEVNULL)
            self.assertEqual(log, Path(d) / "plan.log")

"""laib#1566 §5: a worker keeps going until the card's „Fertig, wenn …“ is measured, and says where it stands.

werkstatt-fertig (fertig.py) runs the card's check and keeps its log; laib-kontext's gate (brett_kontext.tor) holds
the lane qwen's kanban_complete against it; the arbeiter turns each new check into a „Zwischenstand“ on the card;
the Claude lane's runner resumes Claude while the check is red. Each against fakes: a temp folder with a real
pruefe.py, the board as SQLite, the fake hermes and claude of test_claudelane.py. Ablauf L-180."""
import importlib.util, json, os, sqlite3, subprocess, sys, tempfile, time, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, HERE / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


F = load("werkstatt_fertig", "fertig.py")
kontext = load("brett_kontext", "brett_kontext.py")
arbeiter = load("brett_arbeiter", "brett_arbeiter.py")
brett = load("brett", "brett.py")
lesbar = load("lesbar", "modelltest/lesbar.py")

BRIEF = "Was: eine Seite für die Einkaufsliste.\nFertig, wenn: die Seite lädt und die Liste zeigt.\nGrenzen: nichts installieren."
# a check of two points that reads its state from a file the worker changes: punkte.txt holds how many hold
PRUEFE = """import sys
n = int(open("punkte.txt").read()) if __import__("os").path.exists("punkte.txt") else 0
for i, satz in enumerate(["Die Seite lädt", "Die Liste ist zu sehen"]):
    print(("ok: " if i < n else "fehlt: ") + satz)
sys.exit(0 if n >= 2 else 1)
"""


class Ordner(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ws = self.tmp.name

    def pruefe(self, punkte=None, text=PRUEFE):
        Path(self.ws, "pruefe.py").write_text(text)
        if punkte is not None:
            Path(self.ws, "punkte.txt").write_text(str(punkte))


class Messen(Ordner):
    def test_a_check_is_read_point_by_point_and_noted(self):
        self.pruefe(1)
        z = F.messen(self.ws)
        self.assertEqual((z["gruen"], z["ok"], z["fehlt"]), (False, ["Die Seite lädt"], ["Die Liste ist zu sehen"]))
        self.pruefe(2)
        self.assertTrue(F.messen(self.ws)["gruen"])
        self.assertEqual([x["gruen"] for x in F.laeufe(self.ws)], [False, True], "every check is a line of the log")

    def test_a_check_that_notes_itself_is_not_noted_twice_except_by_the_gate(self):
        self.pruefe(text="import json, time\nopen('.pruefungen.jsonl', 'a').write(json.dumps({'zeit': time.time(), "
                         "'gruen': False}) + '\\n')\nprint('fehlt: x')\nraise SystemExit(1)\n")
        F.messen(self.ws)
        self.assertEqual(len(F.laeufe(self.ws)), 1)
        F.messen(self.ws, von="fertig")
        self.assertEqual(len(F.laeufe(self.ws)), 3, "the gate's own line always: the budget counts it")

    def test_a_hanging_or_broken_check_is_red_with_a_reason(self):
        self.pruefe(text="import time\ntime.sleep(5)\n")
        z = F.messen(self.ws, timeout=0.5)
        self.assertFalse(z["gruen"])
        self.assertIn("nicht geantwortet", z["fehlt"][0])
        self.assertIsNone(F.messen(tempfile.mkdtemp(dir=self.ws)), "no check, nothing measured")

    def test_the_command_exits_0_green_1_red_9_without_a_check(self):
        cmd = [sys.executable, str(HERE / "fertig.py"), "--ordner", self.ws]
        self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 9)
        self.pruefe(0)
        r = subprocess.run(cmd, capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("fehlt: Die Seite lädt", r.stdout)
        self.pruefe(2)
        self.assertEqual(subprocess.run(cmd + ["pruefen"], capture_output=True).returncode, 0)
        stand = json.loads(subprocess.run(cmd + ["stand", "--json"], capture_output=True, text=True).stdout)
        self.assertEqual((stand["pruefungen"], stand["rot"], stand["gruen"]), (2, 1, 1))

    def test_the_template_is_a_check_of_the_same_shape(self):
        compile(F.VORLAGE, "pruefe.py", "exec")
        self.assertIn('"ok: "', F.VORLAGE)
        self.assertIn('"fehlt: "', F.VORLAGE)


class Entscheiden(Ordner):
    """the worker says „fertig“"""

    def test_red_goes_on_with_what_is_missing_then_the_owner_decides(self):
        self.pruefe(1)
        beginn = time.time() - 1
        for n in range(1, 6):
            art, text = F.entscheiden(self.ws, beginn, BRIEF, versuche=6)
            self.assertEqual(art, "weiter", n)
            self.assertIn(f"Versuch {n} von 6", text)
            self.assertIn("Die Liste ist zu sehen", text, "what is missing, from the check")
            self.assertIn("kanban_block", text, "how to ask, should the owner have to decide")
        art, text = F.entscheiden(self.ws, beginn, BRIEF, versuche=6)
        self.assertEqual(art, "stopp")
        self.assertIn("Hör jetzt auf", text)
        self.pruefe(2)
        art, text = F.entscheiden(self.ws, beginn, BRIEF)
        self.assertEqual(art, "gruen", "green ends the card")
        self.assertEqual(text, "Geprüft: python3 pruefe.py (werkstatt-fertig), eben vor dem Abschluss erneut gelaufen: grün, "
                               "2 von 2 Punkten erfüllt: Die Seite lädt; Die Liste ist zu sehen.", "with its proof")

    def test_by_default_three_tries_then_the_owner_decides(self):
        """rule 6 of the Werkstatt: three tries at the same goal, then ask (owner, 2026-12-14)"""
        self.assertEqual(F.VERSUCHE, 3)
        self.pruefe(1)
        beginn = time.time() - 1
        for n in (1, 2):
            art, text = F.entscheiden(self.ws, beginn, BRIEF)
            self.assertEqual(art, "weiter", n)
            self.assertIn(f"Versuch {n} von 3", text)
        self.assertEqual(F.entscheiden(self.ws, beginn, BRIEF)[0], "stopp")

    def test_the_checks_on_the_way_do_not_spend_the_budget_and_a_new_run_starts_afresh(self):
        self.pruefe(0)
        beginn = time.time() - 1
        for _ in range(8):
            F.messen(self.ws)
        self.assertEqual(F.entscheiden(self.ws, beginn, BRIEF, versuche=2)[0], "weiter")
        self.assertEqual(F.entscheiden(self.ws, beginn, BRIEF, versuche=2)[0], "stopp")
        self.assertEqual(F.entscheiden(self.ws, time.time() + 1, BRIEF, versuche=2)[0], "weiter",
                         "the owner answered, a new run: its own budget")

    def test_no_check_is_asked_for_once_per_run_and_only_with_a_done_condition(self):
        beginn = time.time() - 1
        self.assertEqual(F.entscheiden(self.ws, beginn, "Was: sag mir, wie spät es ist."), ("ungeprueft", F.UNGEPRUEFT))
        art, text = F.entscheiden(self.ws, beginn, BRIEF)
        self.assertEqual(art, "ohne")
        self.assertIn("pruefe.py", text)
        self.assertIn("werkstatt-fertig vorlage", text)
        self.assertEqual(F.entscheiden(self.ws, beginn, BRIEF)[0], "ungeprueft",
                         "asked once: the second „fertig“ ends it, its note says „Nicht gemessen“")
        self.assertEqual(F.entscheiden(self.ws, time.time() + 1, BRIEF)[0], "ohne", "a new run asks again")
        for brief in ("**Fertig, wenn:** x", "- Fertig wenn x", "fertig, wenn alles läuft"):
            self.assertTrue(F.will_messen(brief), brief)
        self.assertFalse(F.will_messen("Ich bin fertig, wenn du willst."))

    def test_each_lane_is_told_its_own_way_to_ask(self):
        self.pruefe(0)
        self.assertIn("kanban_block", F.entscheiden(self.ws, 0, BRIEF, "qwen")[1])
        claude = F.entscheiden(self.ws, 0, BRIEF, "claude")[1]
        self.assertIn("ergebnis frage", claude)
        self.assertNotIn("kanban_", claude)


class Zwischenstand(Ordner):
    def test_each_new_check_is_said_once_never_more_often_than_the_gap(self):
        self.pruefe(0)
        m = F.Melder(self.ws, time.time() - 1, abstand=90)
        self.assertIsNone(m.neu(), "no check yet, nothing to say")
        F.messen(self.ws)
        t0 = time.time()
        self.assertEqual(m.neu(t0), "Zwischenstand: 0 von 2 Punkten erfüllt (Prüfung 1). Es fehlt noch: Die Seite lädt; "
                                    "Die Liste ist zu sehen.")
        F.messen(self.ws)
        self.assertIsNone(m.neu(t0 + 200), "the same result again is nothing new")
        self.pruefe(1)
        F.messen(self.ws)
        self.assertIsNone(m.neu(t0 + 10), "not sooner than the gap")
        self.assertIn("1 von 2 Punkten", m.neu(t0 + 300), "said at the next tick")
        self.pruefe(2)
        F.messen(self.ws)
        self.assertEqual(m.neu(t0 + 400), "Zwischenstand: die Prüfung ist grün, alle 2 Punkte erfüllt (Prüfung 4).")

    def test_a_check_before_this_run_is_not_said_again(self):
        self.pruefe(0)
        F.messen(self.ws)
        self.assertIsNone(F.Melder(self.ws, time.time() + 1).neu())

    def test_what_the_owner_reads_passes_the_machine_half_of_the_skill(self):
        self.pruefe(1)
        F.messen(self.ws, von="fertig")
        saetze = [F.zwischenstand(z, 3) for z in ({"gruen": False, "ok": ["a"], "fehlt": ["b", "c", "d", "e"]},
                                                  {"gruen": True, "ok": ["a"]}, {"gruen": False})]
        for s in saetze:
            b = lesbar.befunde(s)
            self.assertEqual([k for k, v in b.items() if not v], [], (s, b))
        text, wahl = F.frage(self.ws, 0)
        self.assertIn("nach 1 Versuchen", text)
        self.assertIn("Die Liste ist zu sehen", text)
        b = lesbar.befunde(text + "\nwahl: " + json.dumps(wahl, ensure_ascii=False), True)
        self.assertEqual([k for k, v in b.items() if not v], [], (text, b))
        self.assertIn("1 von 5 Punkten", saetze[0])
        self.assertIn("und 1 weitere", saetze[0], "at most three points named")


class Board(Ordner):
    """the lane qwen: laib-kontext's gate and the arbeiter's interim reports, against the board as SQLite"""

    def setUp(self):
        super().setUp()
        self.db = str(Path(self.ws).parent / (Path(self.ws).name + ".db"))
        self.addCleanup(lambda: os.path.exists(self.db) and os.unlink(self.db))
        con = sqlite3.connect(self.db)
        with con:
            con.executescript("CREATE TABLE tasks (id TEXT, body TEXT, block_kind TEXT);"
                              "CREATE TABLE task_runs (id INTEGER, started_at INTEGER, metadata TEXT);"
                              "CREATE TABLE task_comments (id INTEGER PRIMARY KEY, task_id TEXT, author TEXT, body TEXT, created_at INTEGER);")
            con.execute("INSERT INTO tasks VALUES ('t_1', ?, NULL)", (BRIEF,))
            con.execute("INSERT INTO task_runs VALUES (7, ?, NULL)", (int(time.time()) - 5,))
        con.close()
        self.env = {"HERMES_KANBAN_WORKSPACE": self.ws, "HERMES_KANBAN_DB": self.db, "HERMES_KANBAN_TASK": "t_1",
                    "HERMES_KANBAN_RUN_ID": "7"}

    def test_kanban_complete_with_a_red_check_does_not_end_the_card(self):
        # Ablauf L-180
        self.pruefe(1)
        out = kontext.tor("kanban_complete", {"summary": "Fertig."}, self.env)
        self.assertEqual(out["action"], "block")
        self.assertIn("Versuch 1 von", out["message"])
        self.assertIn("Die Liste ist zu sehen", out["message"])
        self.pruefe(2)
        out = kontext.tor("kanban_complete", {"summary": "Fertig."}, self.env)
        self.assertEqual(out["action"], "modify", "green ends the card, with the proof in its note")
        self.assertTrue(out["args"]["summary"].startswith("Fertig. Geprüft: python3 pruefe.py"), out)

    def test_without_a_check_the_card_is_asked_once_from_its_brief(self):
        out = kontext.tor("kanban_complete", {"summary": "Fertig."}, self.env)
        self.assertIn("keine Prüfung", out["message"])
        out = kontext.tor("kanban_complete", {"summary": "Fertig, geprüft mit dem Handy."}, self.env)
        self.assertEqual(out["args"]["summary"], "Fertig, geprüft mit dem Handy. " + F.UNGEPRUEFT)

    def test_a_model_tests_card_and_a_routed_card_keep_their_own_gates(self):
        self.pruefe(0)
        self.assertIsNone(kontext.tor("kanban_complete", {}, dict(self.env, BRETT_FERTIG="aus")))
        weiter = os.path.join(self.ws, "weiter.json")
        out = kontext.tor("kanban_complete", {}, dict(self.env, BRETT_WEITERGEBEN_DATEI=weiter))
        self.assertIn("stärkeres Modell", out["message"], "routing's hand-up stays as it was (ADR 0040)")
        self.assertIsNone(kontext.tor("kanban_block", {"reason": "Rot oder blau?"}, self.env))

    def test_a_gate_that_fails_lets_the_worker_end(self):
        self.pruefe(0)
        self.assertIsNone(kontext.tor("kanban_complete", {}, dict(self.env, BRETT_FERTIG_MODUL="/nicht/da.py",
                                                                  HERMES_KANBAN_WORKSPACE="")))

    def test_the_werkstatts_interim_reports_do_not_open_the_workers_comment_guard(self):
        con = sqlite3.connect(self.db)
        now = int(time.time())
        with con:
            con.execute("INSERT INTO task_comments (task_id, author, body, created_at) VALUES ('t_1','du','Mach mal',?)", (now - 30,))
            con.execute("INSERT INTO task_comments (task_id, author, body, created_at) VALUES ('t_1','qwen','Gern.',?)", (now - 20,))
            con.execute("INSERT INTO task_comments (task_id, author, body, created_at) VALUES "
                        "('t_1','werkstatt','Zwischenstand: 1 von 2 Punkten erfüllt (Prüfung 1).',?)", (now - 10,))
        con.close()
        orig = kontext.eigen
        kontext.eigen = lambda: "qwen"
        self.addCleanup(lambda: setattr(kontext, "eigen", orig))
        out = kontext.kommentar(self.db, "t_1", {"body": "Noch etwas ganz anderes."}, now=now, run_id="0")
        self.assertEqual(out["action"], "block", "the worker's line is still the last one that counts")

    def test_the_arbeiter_says_each_new_check_on_the_card_while_the_worker_runs(self):
        class K:
            gesagt = []

            def say(self, t):
                self.gesagt.append(t)
        k, m = K(), F.Melder(self.ws, time.time() - 1, abstand=0)
        self.pruefe(1)
        self.assertTrue(arbeiter.melden(k, m))
        F.messen(self.ws)
        self.assertTrue(arbeiter.melden(k, m))
        self.assertTrue(arbeiter.melden(k, m))
        self.assertEqual(k.gesagt, ["Zwischenstand: 1 von 2 Punkten erfüllt (Prüfung 1). Es fehlt noch: Die Liste ist zu sehen."])

        class Kaputt:
            def say(self, t):
                raise OSError("database is locked")
        F.messen(self.ws, von="fertig")
        self.pruefe(2)
        F.messen(self.ws)
        self.assertTrue(arbeiter.melden(Kaputt(), m), "a locked board never stops the watch")
        self.assertTrue(arbeiter.melden(k, None))

    def test_the_arbeiter_runs_a_model_tests_card_without_the_loop(self):
        src = (HERE / "brett_arbeiter.py").read_text()
        main = src[src.index("def main("):]
        self.assertIn('wenv["BRETT_FERTIG"] = "aus"', main)
        self.assertLess(main.index("frame = ohne_fertig(frame)"), main.index("BRETT_RAHMEN=frame"))
        self.assertIn("F = None if test else fertig_modul(env)", main)
        self.assertEqual(brett.rahmen_lesen(arbeiter.ohne_fertig('{"web": true}')), {"web": True, "ohne_fertig": True})
        self.assertEqual(arbeiter.fertig_modul({}).__file__, str(HERE / "fertig.py"))


class Seele(unittest.TestCase):
    def test_the_soul_tells_the_loop_but_not_to_a_model_test(self):
        self.assertIn("{fertig}", brett.SOUL)
        self.assertIn("werkstatt-fertig", brett.FERTIG)
        self.assertIn("Zwischenstand", brett.FERTIG)
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            for frame, want in (("", True), ('{"ohne_fertig": true}', False)):
                env = {"HERMES_HOME": str(home), "MODEL_URL": "http://127.0.0.1:9/v1", "BRETT_RAHMEN": frame}
                brett.profil(env, home=home, ask=lambda *_: {}, lesen=lambda *a: "")
                soul = (home / "profiles" / brett.PROFILE / "SOUL.md").read_text()
                self.assertIs("Fertig heißt gemessen" in soul, want, frame)

    def test_the_image_has_the_command(self):
        cf = (HERE / "Containerfile").read_text()
        self.assertIn("COPY fertig.py /opt/werkstatt/fertig.py", cf)
        self.assertIn("/usr/local/bin/werkstatt-fertig", cf)
        self.assertTrue(os.access(HERE / "fertig.py", os.X_OK))


import test_claudelane as tc   # noqa: E402 — its fake hermes and claude


class ClaudeSpur(tc.Board):
    """the Claude lane's runner: Claude says „fertig“, the check is red, Claude goes on in the same session"""

    def ws(self):
        ws = self.root / "workspaces" / "t_1"
        ws.mkdir(parents=True, exist_ok=True)
        (ws / "pruefe.py").write_text(PRUEFE)
        return ws

    def test_claude_goes_on_until_the_check_is_green_and_the_card_says_where_it_stands(self):
        # Ablauf L-180
        self.ws()
        self.card(body=BRIEF)
        self.say({"ergebnis": "fertig", "text": "Die Seite ist fertig.", "schreibt": {"punkte.txt": "1"}},
                 {"ergebnis": "fertig", "text": "Jetzt ist die Liste auf der Seite zu sehen.", "schreibt": {"punkte.txt": "2"}})
        self.assertEqual(tc.lane.tick(self.cfg), "fertig")
        first, second = self.claude_calls()
        self.assertIn("--session-id", first["argv"])
        sid = first["argv"][first["argv"].index("--session-id") + 1]
        self.assertEqual(second["argv"][second["argv"].index("--resume") + 1], sid, "the same session goes on")
        self.assertIn("Es fehlt: Die Liste ist zu sehen", second["prompt"])
        self.assertEqual(self.status(), "done")
        zwischen = [c["body"] for c in self.row("SELECT body FROM task_comments WHERE task_id='t_1'")
                    if c["body"].startswith("Zwischenstand:")]
        self.assertEqual(zwischen, ["Zwischenstand: 1 von 2 Punkten erfüllt (Prüfung 1). Es fehlt noch: Die Liste ist zu "
                                    "sehen."], "the owner saw the red check while Claude went on")
        self.assertIn("Bash(werkstatt-fertig:*)", first["argv"], "Claude may run the check in default mode")

    def test_spent_tries_end_in_a_question_for_the_owner(self):
        self.ws()
        self.card(body=BRIEF)
        self.cfg["max_run_s"] = 7200
        tries = tc.lane.fertig_modul().VERSUCHE
        self.say(*[{"ergebnis": "fertig", "text": "Fertig."}] * (tries + 2))
        self.assertEqual(tc.lane.tick(self.cfg), "frage")
        self.assertEqual(len(self.claude_calls()), tries + 1, "the budget, then once more told to ask, then the runner asks")
        self.assertIn("Hör jetzt auf", self.claude_calls()[-1]["prompt"])
        meta = self.runs()[0]["metadata"]
        self.assertEqual(meta["wahl"], ["Weiter versuchen", "So lassen"])
        self.assertEqual(self.status(), "blocked")

    def test_claude_asking_ends_the_loop_at_once(self):
        self.ws()
        self.card(body=BRIEF)
        self.say({"ergebnis": "fertig", "text": "Fertig."}, {"ergebnis": "frage", "text": "Rot oder blau?", "wahl": ["Rot", "Blau"]})
        self.assertEqual(tc.lane.tick(self.cfg), "frage")
        self.assertEqual(len(self.claude_calls()), 2)

    def test_a_card_without_done_condition_or_a_model_test_runs_as_before(self):
        self.ws()
        self.card()   # „Baue ein Weltraumspiel.“: no „Fertig, wenn“, but a red check in its folder
        self.say({"ergebnis": "fertig", "text": "Fertig."}, {"ergebnis": "fertig", "text": "Fertig.", "schreibt": {"punkte.txt": "2"}})
        self.assertEqual(tc.lane.tick(self.cfg), "fertig")
        self.assertEqual(len(self.claude_calls()), 2, "a red check sends Claude on whatever the brief says")
        mt = Path(self.cfg["roots"][1]) / "t_2"
        mt.mkdir(parents=True)
        (mt / "pruefe.py").write_text("raise SystemExit(1)\n")
        self.card("t_2", body=BRIEF, path=str(mt))
        self.say({"ergebnis": "fertig", "text": "Fertig."})
        self.assertEqual(tc.lane.tick(self.cfg), "fertig")
        self.assertEqual(len(self.claude_calls()), 3, "a model test's card ends as it always did")


if __name__ == "__main__":
    unittest.main()

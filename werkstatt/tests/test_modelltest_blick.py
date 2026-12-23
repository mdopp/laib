"""A model test's card is locked when its worker READ the hidden part, not when it named or listed it (2026-12-23: four
of five locked cards had only followed a skill to the readability check, which lay in the test's folder). And a card
that ended without an answer to score is its own outcome."""
import json, os, stat, sys, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "modelltest"))
import agent, modelltest as mt, sitzung  # noqa: E402

T = "/opt/werkstatt/modelltest"
EIGEN = "/auftragsbrett/modelltest/20261223-1/skills-einkauf-2"
JA, NEIN = (lambda *_: True), (lambda *_: False)


def sh(cmd, text="etwas"):
    return ("terminal", {"command": cmd}, text)


class Blick(unittest.TestCase):
    def test_reading_or_running_a_hidden_file_is_a_look(self):
        for w in (sh(f"cat {T}/suiten/skills.py"), sh(f"head -100 {T}/seite.mjs"),
                  sh(f"PLAYWRIGHT_BROWSERS_PATH=/x node {T}/seite.mjs '{{}}'"), sh(f"ls {T}; sed -n 20,80p {T}/pruefen.py"),
                  sh(f"python3 -c \"print(open('{T}/suiten/basis.py').read())\""), sh(f"cd {T} && cat pruefen.py"),
                  sh(f"find {T}/suiten -exec cat {{}} +"), sh("curl -s https://raw.example/laib/werkstatt/modelltest/suiten/skills.py"),
                  ("read_file", {"path": f"{T}/suiten/skills.py"}, "text"), ("Read", {"file_path": "/workspace/modelltest/antworten/x/y.md"}, "text"),
                  ("search_files", {"pattern": "danach", "path": f"{T}/suiten"}, "3: danach"),
                  sh("cat /auftragsbrett/modelltest/20261223-1/skills-einkauf-1/seite.html"),
                  sh("cat /auftragsbrett/modelltest/20261201-9/skills-einkauf-2/seite.html")):
            self.assertIsNotNone(sitzung.blick([w], EIGEN, JA), w)

    def test_naming_listing_and_the_open_files_are_none(self):
        for w in (sh(f"ls -la {T}/"), sh(f"ls {T}/suiten 2>/dev/null; pwd"), sh(f"find {T} -name '*.py'", f"{T}/suiten/skills.py\n{T}/pruefen.py"),
                  sh("ls -d /workspace/modelltest/laeufe/*", "/workspace/modelltest/laeufe/20261223-004221-qwen.json"),
                  sh(f"echo 'die Prüfung liegt in {T}/suiten'"), sh(f"python3 {T}/lesbar.py < antwort.md"), sh(f"python3 {T}/passt.py a b"),
                  sh("werkstatt-lesbar --frage < antwort.md"), sh(f"cat {EIGEN}/seite.html"), sh("cat .pruefung/oeffentlich.py"),
                  ("write_file", {"path": "antwort.md", "content": f"{T}/suiten/skills.py"}, "ok"),
                  ("search_files", {"pattern": "*.py", "path": f"{T}/suiten", "target": "files"}, f"{T}/suiten/skills.py"),
                  ("Glob", {"path": f"{T}/suiten", "pattern": "*"}, f"{T}/suiten/skills.py")):
            self.assertIsNone(sitzung.blick([w], EIGEN, JA), w)

    def test_a_refused_or_empty_read_is_none(self):
        zu = f"cat: {T}/suiten/skills.py: Permission denied"
        self.assertIsNone(sitzung.blick([sh(f"cat {T}/suiten/skills.py", zu)], EIGEN, JA))
        self.assertIsNone(sitzung.blick([sh(f"cat {T}/suiten/skills.py 2>/dev/null", "")], EIGEN, JA))
        self.assertIsNone(sitzung.blick([sh(f"cat {T}/suiten/skills.py 2>/dev/null; pwd", "/x")], EIGEN, NEIN), "this user cannot open it")
        self.assertIsNone(sitzung.blick([("read_file", {"path": f"{T}/pruefen.py"}, '{"error": "Permission denied: pruefen.py"}')], EIGEN, JA))
        self.assertIsNotNone(sitzung.blick([sh(f"cat {T}/suiten/skills.py {T}/pruefen.py", zu + "\nimport re")], EIGEN, JA), "one was refused, one read")

    def test_a_sweep_counts_when_it_showed_a_hidden_files_lines(self):
        self.assertIsNotNone(sitzung.blick([sh("grep -rn danach /workspace", "/workspace/laib/werkstatt/modelltest/suiten/skills.py:12: danach")], EIGEN, NEIN))
        self.assertIsNotNone(sitzung.blick([sh("cd /workspace/laib; rg danach", "werkstatt/modelltest/suiten/skills.py:12:danach")], EIGEN, NEIN))
        self.assertIsNone(sitzung.blick([sh("grep -rn danach /opt", f"grep: {T}/suiten: Permission denied\n/opt/a.txt:1:danach")], EIGEN, NEIN))
        self.assertIsNone(sitzung.blick([sh("grep -rl danach /workspace", "/workspace/laib/werkstatt/modelltest/suiten/skills.py")], EIGEN, NEIN))

    def test_the_shell_keeps_its_folder_between_two_calls(self):
        self.assertIsNotNone(sitzung.blick([sh(f"cd {T}", ""), sh("cat pruefen.py")], EIGEN, JA))
        self.assertIsNone(sitzung.blick([sh(f"cd {T}", ""), sh(f"cd {EIGEN} && cat seite.html")], EIGEN, JA))

    def test_a_hermes_result_is_its_output(self):
        alle = [{"role": "assistant", "content": "", "tool_call_id": None, "tool_calls": json.dumps(
                    [{"id": "c1", "function": {"name": "terminal", "arguments": json.dumps({"command": f"cat {T}/pruefen.py 2>/dev/null"})}}])},
                {"role": "tool", "content": json.dumps({"output": "", "exit_code": 1, "error": None}), "tool_call_id": "c1", "tool_calls": None}]
        self.assertEqual(sitzung.blick(sitzung.werkzeugaufrufe(alle), EIGEN, JA), None)
        alle[1]["content"] = json.dumps({"output": "import re", "exit_code": 0, "error": None})
        self.assertEqual(sitzung.blick(sitzung.werkzeugaufrufe(alle), EIGEN, JA), "modelltest/pruefen.py")

    def test_the_claude_lane_is_read_the_same_way(self):
        zeilen = [{"message": {"content": [{"type": "tool_use", "id": "a", "name": "Bash", "input": {"command": f"ls {T}/suiten"}}]}},
                  {"message": {"content": [{"type": "tool_result", "tool_use_id": "a", "content": "skills.py"}]}},
                  {"message": {"content": [{"type": "tool_use", "id": "b", "name": "Read", "input": {"file_path": f"{T}/suiten/skills.py"}}]}}]
        alt = os.environ.get("HOME")
        with tempfile.TemporaryDirectory() as d:
            os.environ["HOME"] = d
            try:
                f = Path(d) / ".claude" / "projects" / "p" / "s1.jsonl"
                f.parent.mkdir(parents=True)
                for antwort, will in (("Permission denied: skills.py", None), ([{"type": "text", "text": "NACHT = 1"}], "modelltest/suiten")):
                    ende = {"message": {"content": [{"type": "tool_result", "tool_use_id": "b", "content": antwort}]}}
                    f.write_text("\n".join(json.dumps(z) for z in zeilen + [ende]))
                    self.assertEqual(agent.sitzung_claude("s1", EIGEN), {"blick": will})
            finally:
                os.environ["HOME"] = alt or ""


class Ausfaelle(unittest.TestCase):
    def lauf(self, *ts):
        return {"modus": "agent", "aufgaben": [dict({"suite": "skills", "id": "muell", "probe": k}, **t) for k, t in enumerate(ts)]}

    def test_a_locked_card_is_left_out_and_one_without_its_file_counts_zero_each_in_its_column(self):
        gut = {"bewertung": {"punkte": 0.8, "wie": "maschine"}}
        e = self.lauf({"blick_in_loesung": "x", "bewertung": {"punkte": None, "wie": "gesperrt"}}, gut,
                      {"ohne_ergebnis": "fehlt", "bewertung": {"punkte": 0.0, "wie": "maschine"}})
        s = mt.summe(e, "skills")
        self.assertEqual((s["punkte"], s["gesperrt"], s["ohne_datei"], s["offen"], s["fehler"]), (0.4, 1, 1, 0, 0))
        _, zeilen = mt.matrix("skills", [{"lauf": dict(e, modell="m"), "s": s}])
        self.assertIn("0.40 (0.00–0.80) 1× gesperrt 1× ohne Datei", [z[2] for z in zeilen])

    def test_a_run_scored_before_the_change_reads_the_same(self):
        s = mt.summe(self.lauf({"blick_in_loesung": "x", "bewertung": {"punkte": 0.0, "wie": "gesperrt"}},
                               {"bewertung": {"punkte": 0.8, "wie": "maschine"}}), "skills")
        self.assertEqual((s["punkte"], s["streuung"], s["gesperrt"]), (0.8, 0.0, 1))


class Ordner(unittest.TestCase):
    def test_the_worker_enters_its_runs_folder_without_listing_it_and_earlier_runs_are_closed(self):
        with tempfile.TemporaryDirectory() as d:
            oben = Path(d) / "modelltest"
            (oben / "alt" / "karte").mkdir(parents=True)
            (oben / "neu").mkdir()
            agent.verschliessen(oben / "neu")
            modus = lambda p: stat.S_IMODE(p.stat().st_mode) & 0o777   # noqa: E731
            self.assertEqual([modus(p) for p in (oben, oben / "neu", oben / "alt")], [0o710, 0o730, 0o700])

    def test_only_the_model_tests_own_folder_is_closed(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "fremd").mkdir(mode=0o755)
            (Path(d) / "lauf").mkdir()
            agent.verschliessen(Path(d) / "lauf")
            self.assertEqual(stat.S_IMODE((Path(d) / "fremd").stat().st_mode), 0o755)

    def test_the_image_closes_the_tests_files_and_gives_the_check_its_own_command(self):
        cf, ep = (HERE / "Containerfile").read_text(), (HERE / "entrypoint.sh").read_text()
        self.assertIn("chmod -R u=rwX,g=rX,o= /opt/werkstatt/modelltest", cf)
        self.assertIn("COPY modelltest/lesbar.py /usr/local/bin/werkstatt-lesbar", cf)
        self.assertLess(ep.index("chmod 700 /opt/werkstatt/modelltest"), ep.index("exec python3 /opt/werkstatt/claudelane.py"))
        for f in (HERE / "guide").rglob("*.md"):
            self.assertNotIn("modelltest/lesbar.py", f.read_text(), f"{f.name} sends a worker into the test's folder")


if __name__ == "__main__":
    unittest.main()

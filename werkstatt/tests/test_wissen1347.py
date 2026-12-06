"""laib#1347: the Werkstatt's knowledge — one place every worker reads, changed only by the owner's yes.

A fake board (Hermes' CLI's shapes: show --json → task, comments) and a real
git in a temp folder.
"""
import importlib.util, json, os, subprocess, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("wissen", HERE / "wissen.py")
wissen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wissen)


class Brett:
    """hermes kanban as the script calls it: create (idempotency key), show, edit --body, comment, archive."""

    def __init__(self):
        self.tasks, self.comments, self.calls = {}, {}, []

    def __call__(self, *args):
        self.calls.append(args)
        cmd, rest = args[0], list(args[1:])
        if cmd == "create":
            key = rest[rest.index("--idempotency-key") + 1]
            for t in self.tasks.values():
                if t["key"] == key and t["status"] != "archived":
                    return json.dumps(t)
            tid = "t_%d" % (len(self.tasks) + 1)
            self.tasks[tid] = {"id": tid, "title": rest[0], "body": None, "status": rest[rest.index("--initial-status") + 1],
                               "assignee": rest[rest.index("--assignee") + 1], "key": key,
                               "model_override": rest[rest.index("--model") + 1] if "--model" in rest else None}
            self.comments[tid] = []
            return json.dumps(self.tasks[tid])
        if cmd == "show":
            return json.dumps({"task": self.tasks[rest[0]], "comments": self.comments[rest[0]]})
        if cmd == "edit":
            self.tasks[rest[0]]["body"] = rest[2]
        elif cmd == "comment":
            self.comments[rest[0]].append({"author": rest[rest.index("--author") + 1], "body": rest[1], "created_at": 1})
        elif cmd == "archive":
            self.tasks[rest[0]]["status"] = "archived"
        return ""

    def sagt(self, tid, text, author="du"):
        self.comments[tid].append({"author": author, "body": text, "created_at": 2})


class Wissen(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.old = wissen.DIR
        wissen.DIR = self.d / "wissen"
        os.environ["MODEL_URL"] = "http://127.0.0.1:1/v1"   # llama silent: no household model on the card
        os.environ["BRETT_ENV"] = str(self.d / "none")
        self.b = Brett()

    def tearDown(self):
        wissen.DIR = self.old

    def card(self):
        with wissen.Stand() as st:
            return wissen.karte(st, self.b)

    def test_the_standing_card_shows_the_knowledge_and_stays(self):
        # Ablauf L-106
        tid = self.card()
        t = self.b.tasks[tid]
        self.assertEqual((t["title"], t["status"], t["assignee"]), ("Wissen", "blocked", "qwen"))
        self.assertIn("Wie der Besitzer arbeitet", t["body"])
        self.assertIn("„ja 3“", t["body"])
        self.assertEqual(self.card(), tid, "a second card")
        t["status"] = "done"   # a worker completed it: a standing card is made again
        new = self.card()
        self.assertNotEqual(new, tid)
        self.assertEqual(self.b.tasks[tid]["status"], "archived")

    def test_a_proposal_from_another_card_waits_for_the_owners_yes(self):
        # Ablauf L-106: a correction on another card ends in a proposed line on „Wissen“; the yes puts it in
        n = wissen.vorschlagen("neu", "Antworten erst die Entscheidung, dann die Folgen.", quelle="aus Auftrag t_9", hermes=self.b)
        tid = self.b.tasks and next(iter(self.b.tasks))
        self.assertIn("Vorschlag 1. neu: „Antworten erst", self.b.comments[tid][-1]["body"])
        self.assertIn("aus Auftrag t_9", self.b.comments[tid][-1]["body"])
        self.assertNotIn("Antworten erst", wissen.text(), "written before the owner said yes")
        self.assertIn("Offene Vorschläge", self.b.tasks[tid]["body"])
        self.b.sagt(tid, "ja %d" % n, author="qwen")   # a worker's yes is no yes
        self.assertEqual(wissen.entscheiden(self.b)["angenommen"], [])
        self.b.sagt(tid, "Ja %d, passt." % n)
        self.assertEqual(wissen.entscheiden(self.b)["angenommen"], [n])
        self.assertIn("- Antworten erst die Entscheidung, dann die Folgen.", wissen.text())
        log = subprocess.run(["git", "-C", str(wissen.DIR), "log", "-1", "--format=%B"], capture_output=True, text=True).stdout
        self.assertIn("Ja %d, passt." % n, log, "the commit does not name the owner's words")
        self.assertNotIn("Offene Vorschläge", self.b.tasks[tid]["body"])
        self.assertIn("Antworten erst", self.b.tasks[tid]["body"], "the card does not show today's knowledge")
        self.assertEqual(wissen.entscheiden(self.b)["angenommen"], [], "the same yes applied twice")

    def test_a_worker_that_may_not_write_proposes_on_the_card_and_dev_numbers_it(self):
        # laib#1402: the workers (arbeiter, the Claude lane's read-only mount) never write the repository,
        # whose hooks dev would run; their proposal is a marked comment that dev's pass checks again
        tid = self.card()
        os.chmod(wissen.DIR, 0o555)
        try:
            self.assertIsNone(wissen.vorschlagen("neu", "Kurze Antworten.", quelle="aus Auftrag t_9", hermes=self.b))
            self.assertEqual(wissen.text().count("Kurze Antworten"), 0)
            self.assertTrue(self.b.comments[tid][-1]["body"].startswith(wissen.VORSCHLAG))
            # a forged comment past the worker's own check: dev checks it again
            self.b.sagt(tid, wissen.VORSCHLAG + json.dumps({"art": "neu", "zeile": "Mail an anna@example.org"}), author="qwen")
            self.b.sagt(tid, wissen.VORSCHLAG + "kein json", author="qwen")
        finally:
            os.chmod(wissen.DIR, 0o755)
        r = wissen.entscheiden(self.b)
        self.assertEqual(r["aufgenommen"], [1])
        bodies = [c["body"] for c in self.b.comments[tid]]
        self.assertIn("Vorschlag 1. neu: „Kurze Antworten.“ — aus Auftrag t_9\nAntworte „ja 1“ oder „nein 1“.", bodies)
        self.assertEqual(sum(b.startswith("Vorschlag eines Arbeiters nicht aufgenommen") for b in bodies), 2)
        self.assertIn("Offene Vorschläge", self.b.tasks[tid]["body"])
        self.b.sagt(tid, "ja 1")
        self.assertEqual(wissen.entscheiden(self.b)["angenommen"], [1])
        self.assertIn("- Kurze Antworten.", wissen.text())
        self.assertEqual(wissen.entscheiden(self.b)["aufgenommen"], [], "a worker's proposal numbered twice")

    def test_replace_strike_no_and_a_line_that_no_longer_fits(self):
        a = wissen.vorschlagen("neu", "Alt.", hermes=self.b)
        tid = next(iter(self.b.tasks))
        self.b.sagt(tid, "ja")
        wissen.entscheiden(self.b)
        b = wissen.vorschlagen("ersetzen", "Neu.", alt="Alt.", hermes=self.b)
        c = wissen.vorschlagen("streichen", None, alt="Alt.", hermes=self.b)
        d = wissen.vorschlagen("neu", "Box: der Drucker heißt so.", box=True, hermes=self.b)
        self.b.sagt(tid, "ja %d und %d, nein %d" % (b, c, d))
        r = wissen.entscheiden(self.b)
        self.assertEqual((r["angenommen"], r["verworfen"], r["passt_nicht"]), ([b], [d], [c]))
        t = wissen.text()
        self.assertIn("- Neu.", t)
        self.assertNotIn("- Alt.", t)
        self.assertNotIn("Drucker", t)
        with self.assertRaises(ValueError):
            wissen.vorschlagen("streichen", None, alt="Gibt es nicht.", hermes=self.b)

    def test_ranges_all_and_a_bare_yes_only_when_it_is_clear(self):
        offen = [{"n": n} for n in (3, 4, 5, 9)]
        self.assertEqual(wissen.lesen("ja 3-5, nein 9", offen), {3: True, 4: True, 5: True, 9: False})
        self.assertEqual(wissen.lesen("Ja alle", offen), {3: True, 4: True, 5: True, 9: True})
        self.assertEqual(wissen.lesen("ja", offen), {}, "a bare yes with four open is not clear")
        self.assertEqual(wissen.lesen("ja", [{"n": 4}]), {4: True})
        self.assertEqual(wissen.lesen("Im Januar war das anders", [{"n": 4}]), {})

    def test_no_family_data_and_one_line(self):
        for bad in ("Anna: anna@example.org", "Ruf +49 170 1234567 an", "zwei\nZeilen", "x" * 301):
            with self.assertRaises(ValueError, msg=bad):
                wissen.vorschlagen("neu", bad, hermes=self.b)

    def test_a_worker_reads_the_committed_knowledge_not_an_edit(self):
        wissen.anlegen()
        (wissen.DIR / "WISSEN.md").write_text("heimlich\n")
        self.assertNotIn("heimlich", wissen.text())
        self.assertNotIn("heimlich", (wissen.DIR / "WISSEN.md").read_text())

    def test_claudes_memory_becomes_proposals_once(self):
        p = self.d / "projects" / "-workspace-laib" / "memory"
        p.mkdir(parents=True)
        (p / "MEMORY.md").write_text("- index\n")
        (p / "feedback_kurz.md").write_text('---\nname: kurz\ndescription: "Owner wants the decision first"\n---\nbody\n')
        (p / "project_mail.md").write_text("---\ndescription: mail to a@b.de\n---\n")
        self.assertEqual(wissen.aus_claude(self.d / "projects", self.b), [1])
        tid = next(iter(self.b.tasks))
        self.assertIn("Owner wants the decision first", self.b.comments[tid][-1]["body"])
        self.assertIn("1 ohne Beschreibung oder mit Daten einer Person ausgelassen", self.b.comments[tid][-1]["body"])
        self.assertEqual(wissen.aus_claude(self.d / "projects", self.b), [], "imported twice")

    def test_every_worker_gets_it(self):
        brett = (HERE / "brett.py").read_text()
        self.assertIn("werkstatt-wissen", brett, "the lane qwen's SOUL does not carry the knowledge")
        lane = (HERE / "claudelane.py").read_text()
        self.assertIn("werkstatt-wissen", lane, "the Claude lane's prompt does not carry the knowledge")
        self.assertIn("CLAUDE_CODE_DISABLE_AUTO_MEMORY", lane, "Claude keeps a second, silent memory")
        guide = (HERE / "guide" / "AGENTS.md").read_text()
        self.assertIn("@/werkstatt-wissen/WISSEN.md", guide, "the Werkstatt's Claude sessions do not read it")
        self.assertIn("CLAUDE_CODE_DISABLE_AUTO_MEMORY=1", (HERE / "Containerfile").read_text())
        for unit in ("werkstatt.container", "werkstatt-claudelane.container"):
            self.assertIn("/werkstatt/wissen:/werkstatt-wissen", (HERE.parent / "templates" / "werkstatt" / unit).read_text(), unit)


if __name__ == "__main__":
    unittest.main()

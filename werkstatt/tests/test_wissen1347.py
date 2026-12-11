"""laib#1347: the Werkstatt's knowledge — one place every worker reads, changed only by the owner's yes.

A fake board (Hermes' CLI's shapes: show --json → task, comments) and a real
git in a temp folder.
"""
import importlib.util, json, os, re, shutil, subprocess, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("wissen", HERE / "wissen.py")
wissen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wissen)


class Brett:
    """hermes kanban as the script calls it: create (idempotency key), show, edit --body, comment, archive, unblock,
    attach, attachments --json, attach-rm (the files under root, as Hermes keeps them under the board's folder)."""

    def __init__(self, root=None):
        self.tasks, self.comments, self.calls, self.files, self.root = {}, {}, [], {}, root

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
        elif cmd == "unblock":
            assert self.tasks[rest[0]]["status"] == "blocked"
            self.tasks[rest[0]]["status"] = "ready"
        elif cmd == "attach":
            aid = len(self.files) + 1
            dest = self.root / "attachments" / rest[0] / ("%d-%s" % (aid, rest[rest.index("--name") + 1]))
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(rest[1], dest)
            self.files[aid] = {"id": aid, "task": rest[0], "filename": rest[rest.index("--name") + 1], "stored_path": str(dest)}
        elif cmd == "attachments":
            return json.dumps([f for f in self.files.values() if f["task"] == rest[0]])
        elif cmd == "attach-rm":
            del self.files[int(rest[0])]
        return ""

    def sagt(self, tid, text, author="du"):
        self.comments[tid].append({"author": author, "body": text, "created_at": 2})


class Grund(unittest.TestCase):
    """a temp repository, a fake board, no model"""

    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.old = wissen.DIR
        wissen.DIR = self.d / "wissen"
        os.environ["MODEL_URL"] = "http://127.0.0.1:1/v1"   # llama silent: no household model on the card
        os.environ["BRETT_ENV"] = str(self.d / "none")
        self.old_brett, wissen.BRETT = wissen.BRETT, str(self.d / "brett")
        self.b = Brett(self.d / "brett")

    def tearDown(self):
        wissen.DIR, wissen.BRETT = self.old, self.old_brett

    def card(self):
        with wissen.Stand() as st:
            return wissen.karte(st, self.b)


class Wissen(Grund):
    def test_the_standing_card_shows_the_knowledge_and_stays(self):
        # Ablauf L-106
        tid = self.card()
        t = self.b.tasks[tid]
        self.assertEqual((t["title"], t["status"], t["assignee"]), ("Wissen", "blocked", "qwen"))
        self.assertIn("Wie der Besitzer arbeitet", t["body"])
        self.assertIn("eins nach dem anderen", t["body"])
        self.assertEqual(self.card(), tid, "a second card")
        t["status"] = "done"   # a worker completed it: a standing card is made again
        new = self.card()
        self.assertNotEqual(new, tid)
        self.assertEqual(self.b.tasks[tid]["status"], "archived")

    def test_a_proposal_from_another_card_waits_for_the_owners_yes(self):
        # Ablauf L-106: a correction on another card ends in a proposed line on „Wissen“; the yes puts it in
        n = wissen.vorschlagen("neu", "Antworten erst die Entscheidung, dann die Folgen.", quelle="aus Auftrag t_9", hermes=self.b)
        tid = self.b.tasks and next(iter(self.b.tasks))
        self.assertEqual(self.b.comments[tid][-1]["body"], "1 von 1 · Neu gelernt (aus einem Auftrag)\nSoll sich jeder Arbeiter das merken: „Antworten erst "
                         "die Entscheidung, dann die Folgen.“?\nwahl: [\"Übernehmen\", \"Weglassen\", \"Ändern …\", \"Später weiter\"]")
        self.assertNotIn("Antworten erst", wissen.text(), "written before the owner said yes")
        self.assertIn("Offen: 1 Vorschlag in 1 Thema", self.b.tasks[tid]["body"])
        self.b.sagt(tid, "ja %d" % n, author="qwen")   # a worker's yes is no yes
        self.assertEqual(wissen.entscheiden(self.b)["angenommen"], [])
        self.b.sagt(tid, "Ja %d, passt." % n)
        self.assertEqual(wissen.entscheiden(self.b)["angenommen"], [n])
        self.assertIn("- Antworten erst die Entscheidung, dann die Folgen.", wissen.text())
        log = subprocess.run(["git", "-C", str(wissen.DIR), "log", "-1", "--format=%B"], capture_output=True, text=True).stdout
        self.assertIn("Ja %d, passt." % n, log, "the commit does not name the owner's words")
        self.assertNotIn("Offen:", self.b.tasks[tid]["body"])
        self.assertIn("Antworten erst", self.b.tasks[tid]["body"], "the card does not show today's knowledge")
        self.assertEqual(self.b.comments[tid][-1]["body"], "Übernommen: „Antworten erst die Entscheidung, dann die Folgen.“.\n"
                         "Fertig, es ist nichts mehr offen. Im Wissen stehen jetzt 1 Zeilen: 1 über dich, 0 über die Box.\n"
                         "In dieser Runde: 1 übernommen, 0 weggelassen.")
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
        self.assertTrue(bodies[-1].startswith("1 von 1 · Neu gelernt (aus einem Auftrag)\nSoll sich jeder Arbeiter das merken: „Kurze Antworten.“?"), bodies[-1])
        self.assertEqual(sum(b.startswith("Vorschlag eines Arbeiters nicht aufgenommen") for b in bodies), 2)
        self.assertIn("Offen: 1 Vorschlag", self.b.tasks[tid]["body"])
        self.b.sagt(tid, "ja 1")
        self.assertEqual(wissen.entscheiden(self.b)["angenommen"], [1])
        self.assertIn("- Kurze Antworten.", wissen.text())
        self.assertEqual(wissen.entscheiden(self.b)["aufgenommen"], [], "a worker's proposal numbered twice")

    def test_the_card_asks_him_only_while_something_is_open(self):
        # Ablauf L-109: the standing card stays blocked to be talked to; Homes counts it as waiting for him only while
        # the Werkstatt's newest line on it ends with chips, so that line asks exactly while a proposal is open
        def fragt():
            von_ihr = [c["body"] for c in self.b.comments[tid] if c["author"] == wissen.AUTHOR]
            m = von_ihr and re.search(r"\nwahl: (\[.+\])$", von_ihr[-1])
            return bool(m) and 2 <= len(json.loads(m.group(1))) <= 5   # chips as Homes and the app take them

        tid = self.card()
        wissen.entscheiden(self.b)
        self.assertFalse(fragt(), "nothing open, yet the card asks")
        self.b.sagt(tid, "Was weißt du über mich?")
        self.b.sagt(tid, "Dass du kurze Antworten magst.", author="qwen")
        wissen.entscheiden(self.b)
        self.assertFalse(fragt(), "a talk with the worker is no question to him")
        wissen.vorschlagen("neu", "Kurze Antworten.", hermes=self.b)
        wissen.vorschlagen("neu", "Erst die Entscheidung.", hermes=self.b)
        self.assertTrue(fragt())
        self.b.sagt(tid, wissen.VORSCHLAG + "kein json", author="qwen")   # said while a question is open
        wissen.entscheiden(self.b)
        self.assertTrue(any(c["body"].startswith("Vorschlag eines Arbeiters nicht aufgenommen") for c in self.b.comments[tid]))
        self.assertTrue(fragt(), "a line that asks nothing hid the open question")
        self.b.sagt(tid, "nein 2")   # another number than the one asked: said, and the open one asked again
        wissen.entscheiden(self.b)
        self.assertTrue(self.b.comments[tid][-1]["body"].startswith("Weggelassen.\n2 von 2 · Neu gelernt\nSoll sich jeder Arbeiter das merken: „Kurze Antworten.“?"), self.b.comments[tid][-1]["body"])
        self.assertTrue(fragt())
        self.b.sagt(tid, "Was heißt das?")
        self.b.sagt(tid, "Dass ich kurz antworte.", author="qwen")
        wissen.entscheiden(self.b)
        self.assertTrue(fragt(), "his talk with the worker dropped the open question")
        self.b.sagt(tid, "Später weiter")
        wissen.entscheiden(self.b)
        self.assertTrue(fragt(), "paused, the open proposal no longer waits for him")
        self.b.sagt(tid, "Weiter")
        wissen.entscheiden(self.b)
        self.assertTrue(fragt())
        self.b.sagt(tid, "Übernehmen")
        wissen.entscheiden(self.b)
        self.assertTrue(self.b.comments[tid][-1]["body"].startswith("Übernommen: „Kurze Antworten.“.\nFertig"), self.b.comments[tid][-1]["body"])
        self.assertFalse(fragt(), "nothing open any more, yet the card asks")
        self.assertEqual(self.b.tasks[tid]["status"], "blocked", "the standing card left blocked: he could no longer talk to it")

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
        self.assertNotIn("Owner wants", json.dumps(self.b.comments[tid]), "a raw entry said on the card")
        with wissen.Stand() as st:
            self.assertEqual([e["zeile"] for e in st.d["roh"]], ["Owner wants the decision first"])
            self.assertEqual(st.d["roh_weg"], {"ohne Text oder mit Daten einer Person": 1})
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


FIXTURE = json.loads((HERE / "tests" / "testdata" / "wissen_claude55.json").read_text())


class Themen(Grund):
    """The owner on the card's 55 raw lines (2026-12-06): „das ist nicht menschenfreundlich dargestellt. das ließt sich
    kein mensch durch“. The card's worker orders them; the owner is asked one topic at a time."""

    def alte_karte(self):
        """the card as the box has it: the 55 numbered raw, from before the topics"""
        tid = self.card()
        with wissen.Stand() as st:
            st.d["offen"] = [{"n": r["n"], "art": "neu", "zeile": r["zeile"], "alt": None, "box": False,
                              "quelle": r["quelle"], "at": 1} for r in FIXTURE["roh"]]
            st.d["naechste"], st.d["claude"] = 56, True
        return tid

    def fragen(self, tid):
        """the questions on the card: [(progress, topic, question, [lines], wahl)], each one comment"""
        out = []
        for c in self.b.comments[tid]:
            m = re.search(r"^(\d+(?:–\d+)?) von (\d+) · ([^(\n]+?)(?: \(.*\))?\n(.+?)\n((?:– .+\n)*)wahl: (.+)$", c["body"], re.M)
            if m:
                self.assertEqual(c["body"].count("?\n"), 1, "more than one question in one comment: " + c["body"])
                out.append((m.group(1) + " von " + m.group(2), m.group(3), m.group(4),
                            [z[2:] for z in m.group(5).splitlines()], json.loads(m.group(6))))
        return out

    def letzte(self, tid):
        return self.b.comments[tid][-1]["body"]

    def geordnet(self, tid):
        """the board's first pass after the image: the raw go to the worker; the worker (arbeiter) hands its ordering in"""
        wissen.entscheiden(self.b)
        self.assertEqual(self.b.tasks[tid]["status"], "ready", "the card's worker was not sent to order them")
        with wissen.Stand() as st:
            self.assertEqual([e["r"] for e in st.d["roh"]], [r["n"] for r in FIXTURE["roh"]])
            self.assertEqual(st.d["offen"], [])
        os.chmod(wissen.DIR, 0o555)
        try:
            self.assertIn("kanban_block", wissen.ordnen(FIXTURE["ordnung"], hermes=self.b))
        finally:
            os.chmod(wissen.DIR, 0o755)
        self.b.tasks[tid]["status"] = "blocked"   # the worker ends its run with a block
        wissen.entscheiden(self.b)
        self.assertEqual(self.b.files, {}, "the ordering stays on the card")

    def test_the_55_become_one_question_at_a_time_in_german(self):
        # Ablauf L-109
        tid = self.alte_karte()
        self.geordnet(tid)
        bodies = [c["body"] for c in self.b.comments[tid]]
        self.assertIn("Die 55 Einträge aus Claudes Gedächtnis waren zu viele auf einmal", bodies[0])
        self.assertFalse(any("Claudes Gedächtnis (workspace" in b for b in bodies), "a raw line on the card")
        self.assertEqual(len(self.fragen(tid)), 1, "more than one question open")
        self.assertEqual(self.letzte(tid),
                         "Aus Claudes Gedächtnis: 55 Einträge, zusammengefasst zu 25 Zeilen in 5 Themen; 27 weggelassen (19 "
                         "veraltet oder nur für eine alte Sitzung, 7 steht schon in den Regeln oder ADRs, 1 Daten der Familie). Was du übernimmst, liest jeder Arbeiter vor jedem Auftrag; was du weglässt, "
                         "vergisst die Werkstatt.\n1 von 25 · Wie du arbeitest\nSoll sich jeder Arbeiter das merken: „Erst die Entscheidung und ihre Folgen, dann die Erklärung.“?\n"
                         "wahl: [\"Übernehmen\", \"Weglassen\", \"Ändern …\", \"Später weiter\"]")
        self.assertIn("Offen: 25 Vorschläge in 5 Themen", self.b.tasks[tid]["body"])
        # the owner taps through: every answer said in one line, then the next question, until nothing is left
        zeilen, schritte = [], 0
        while "Fertig" not in self.letzte(tid):
            wo, thema, frage, gruppe, wahl = self.fragen(tid)[-1]
            self.assertIn(len(wahl), (2, 3, 4))
            self.assertEqual(wahl[-1], "Später weiter")
            self.assertLessEqual(len(gruppe), 5)
            for z in gruppe or [frage]:
                self.assertFalse(wissen.englisch(z), z)
            self.b.sagt(tid, wahl[0])   # the recommended answer
            wissen.entscheiden(self.b)
            schritte += 1
            first = self.letzte(tid).splitlines()[0]
            self.assertTrue(first.startswith("Übernommen"), first)
        self.assertEqual(schritte, 25 - 5 - 5 + 2, "the two safe groups not asked as one each")
        self.assertEqual(self.letzte(tid), "Übernommen: „%s“.\nFertig," % wissen.kurz(
                         "Was die Familie sieht, ist mehrsprachig (de, en, es, fr); READMEs nur auf Englisch.") + " es ist nichts mehr offen. Im Wissen stehen jetzt 25 Zeilen: 20 über dich, 5 über "
                         "die Box.\nIn dieser Runde: 25 übernommen, 0 weggelassen.")
        t = wissen.text()
        self.assertNotIn("Anna", t + json.dumps(self.b.comments[tid], ensure_ascii=False), "a family member named")
        self.assertIn("- Paperless nimmt doppelte", t.split("## Was wir über diese Box wissen")[1], "a line about the box")
        self.assertNotIn("Offen:", self.b.tasks[tid]["body"])

    def test_a_group_answer_takes_exactly_that_group(self):
        # Ablauf L-109
        tid = self.alte_karte()
        self.geordnet(tid)
        for _ in range(10):   # the first two topics, one by one
            self.b.sagt(tid, "Übernehmen")
            wissen.entscheiden(self.b)
        wo, thema, frage, gruppe, wahl = self.fragen(tid)[-1]
        self.assertEqual((wo, thema, frage, len(gruppe)), ("11–15 von 25", "Code und Prüfungen",
                                                           "Diese 5 zu „Code und Prüfungen“ gehören zusammen: soll sich jeder Arbeiter alle merken?", 5))
        self.assertEqual(wahl, ["Alle übernehmen", "Einzeln", "Keine", "Später weiter"])
        vorher = wissen.zeilen(wissen.text())
        self.b.sagt(tid, "Alle übernehmen")
        self.assertEqual(wissen.entscheiden(self.b)["angenommen"], [11, 12, 13, 14, 15])
        self.assertEqual(wissen.zeilen(wissen.text()), vorher + gruppe, "not exactly that group")
        self.assertTrue(self.letzte(tid).startswith("Übernommen: 5 Zeilen.\n16–20 von 25 · Die Box\n"), self.letzte(tid))
        self.b.sagt(tid, "Einzeln")   # the next group, one by one
        wissen.entscheiden(self.b)
        self.assertTrue(self.letzte(tid).startswith("16 von 25 · Die Box\nSoll sich jeder Arbeiter das merken: „Paperless"), self.letzte(tid))
        self.b.sagt(tid, "Keine")
        self.assertEqual(wissen.entscheiden(self.b)["verworfen"], [16])
        self.assertTrue(self.letzte(tid).startswith("Weggelassen.\n17 von 25 · Die Box\n"), self.letzte(tid))

    def test_spaeter_weiter_keeps_the_place_and_aendern_takes_his_words(self):
        # Ablauf L-109
        tid = self.alte_karte()
        self.geordnet(tid)
        self.b.sagt(tid, "Übernehmen")
        wissen.entscheiden(self.b)
        frage = self.fragen(tid)[-1]
        self.assertEqual(frage[0], "2 von 25")
        self.b.sagt(tid, "Später weiter")
        wissen.entscheiden(self.b)
        self.assertEqual(self.letzte(tid), "Gut, ich warte hier. Tipp „Weiter“ an, dann geht es an derselben Stelle weiter.\n"
                                            "wahl: [\"Weiter\", \"Später weiter\"]")
        self.assertIn("„weiter“ setzt fort", self.b.tasks[tid]["body"])
        wissen.vorschlagen("neu", "Kurze Antworten.", quelle="aus Auftrag t_9", hermes=self.b)   # a new one waits too
        self.assertIn("Gut, ich warte", self.letzte(tid))
        self.b.sagt(tid, "Was meinst du mit Liste?")   # talk to the worker: no question asked
        wissen.entscheiden(self.b)
        self.assertEqual(self.b.comments[tid][-1]["author"], "du")
        self.b.sagt(tid, "weiter")
        wissen.entscheiden(self.b)
        self.assertEqual(self.fragen(tid)[-1][1:], frage[1:], "„weiter“ did not resume at the same question")
        self.assertEqual(self.fragen(tid)[-1][0], "2 von 26")
        self.b.sagt(tid, "Ändern …")
        wissen.entscheiden(self.b)
        self.assertEqual(self.letzte(tid), "Wie soll die Zeile heißen? Schreib sie einfach hin.\n"
                                            "wahl: [\"Doch so übernehmen\", \"Später weiter\"]")
        self.b.sagt(tid, "Wie meinst du das mit der Liste?")   # a question to the worker is not his wording
        self.assertEqual(wissen.entscheiden(self.b)["angenommen"], [])
        self.b.sagt(tid, "Eine Frage mit zwei, drei Antworten zum Antippen, keine Liste.")
        self.assertEqual(wissen.entscheiden(self.b)["angenommen"], [2])
        self.assertIn("- Eine Frage mit zwei, drei Antworten zum Antippen, keine Liste.", wissen.text())
        self.assertNotIn("abgewogenen", wissen.text())
        self.assertTrue(self.letzte(tid).startswith("Übernommen in deinen Worten: „Eine Frage mit zwei"), self.letzte(tid))
        self.assertEqual(self.fragen(tid)[-1][0], "3 von 26")

    def test_a_bearbeiten_card_rewords_or_removes_a_line_through_the_same_path(self):
        # the Skills area's „Bearbeiten“ on „Wissen“: a worker on that card proposes, the owner is asked here
        tid = self.card()
        wissen.vorschlagen("neu", "Lange Antworten.", hermes=self.b)
        self.b.sagt(tid, "Übernehmen")
        wissen.entscheiden(self.b)
        os.chmod(wissen.DIR, 0o555)
        try:
            self.assertIsNone(wissen.vorschlagen("ersetzen", "Kurze Antworten.", alt="Lange Antworten.", quelle="aus Auftrag t_bearb", hermes=self.b))
        finally:
            os.chmod(wissen.DIR, 0o755)
        wissen.entscheiden(self.b)
        self.assertEqual(self.fragen(tid)[-1][2], "Soll sich jeder Arbeiter künftig „Kurze Antworten.“ merken statt „Lange Antworten.“?")
        self.b.sagt(tid, "Übernehmen")
        wissen.entscheiden(self.b)
        self.assertEqual(wissen.zeilen(wissen.text()), ["Kurze Antworten."])
        wissen.vorschlagen("streichen", None, alt="Kurze Antworten.", hermes=self.b)
        self.assertEqual(self.fragen(tid)[-1][2:], ("Soll jeder Arbeiter das vergessen: „Kurze Antworten.“?", [], ["Ja, streichen", "Nein, behalten", "Später weiter"]))
        self.b.sagt(tid, "Ja, streichen")
        wissen.entscheiden(self.b)
        self.assertEqual(wissen.zeilen(wissen.text()), [])

    def test_an_ordering_that_breaks_a_rule_is_refused_with_the_reason(self):
        roh = [{"r": r["n"], "zeile": r["zeile"], "box": False} for r in FIXTURE["roh"]]
        gut = FIXTURE["ordnung"]
        self.assertEqual(len(wissen.ordnung_pruefen(gut, roh)[0]), 5)

        def kaputt(fn):
            o = json.loads(json.dumps(gut))
            fn(o)
            with self.assertRaises(ValueError) as e:
                wissen.ordnung_pruefen(o, roh)
            return str(e.exception)
        self.assertIn("6 Themen", kaputt(lambda o: o["themen"].append({"titel": "Mehr", "zeilen": o["themen"][0]["zeilen"]})))
        self.assertIn("1 bis 5 Zeilen", kaputt(lambda o: o["themen"][0]["zeilen"].append({"zeile": "Noch eine.", "aus": [3]})))
        self.assertIn("nirgends: 8", kaputt(lambda o: o["weggelassen"].pop()), "the family line lost silently")
        self.assertIn("zweimal: 12", kaputt(lambda o: o["weggelassen"][0]["aus"].append(12)))
        for r in FIXTURE["roh"][1:]:   # every raw line but the first is English: none passes as it came
            self.assertIn("nicht deutsch", kaputt(lambda o: o["themen"][0]["zeilen"][0].update(zeile=r["zeile"][:160])), r["zeile"])
        self.assertFalse(wissen.englisch(FIXTURE["roh"][0]["zeile"]))
        self.assertIn("Daten einer Person", kaputt(lambda o: o["themen"][0]["zeilen"][0].update(zeile="Mail an anna@example.org")))
        # a newcomer's words (owner 2026-12-06): no bare number, path or code name in what the owner is asked
        for z in ("Das steht in #1347.", "Siehe laib#1347 dazu.", "Die Karte t_141a5620 bleibt.", "Er liest werkstatt/guide/AGENTS.md.",
                  "Es steht in wissen.py.", "Nie laib_updates aufrufen.", "Nie `diff -u` nehmen."):
            self.assertIn("zum ersten Mal zuhört", kaputt(lambda o: o["themen"][0]["zeilen"][0].update(zeile=z)), z)
        with self.assertRaises(ValueError):
            wissen.vorschlagen("neu", "Wie in #1347 besprochen.", hermes=self.b)

    def test_a_worker_that_does_not_order_is_sent_three_times_then_it_is_said_once(self):
        tid = self.alte_karte()
        for _ in range(5):
            self.b.tasks[tid]["status"] = "blocked"
            wissen.entscheiden(self.b)
        unblocks = [c for c in self.b.calls if c[0] == "unblock"]
        self.assertEqual(len(unblocks), 3)
        said = [c["body"] for c in self.b.comments[tid] if "nicht zu Themen geordnet" in c["body"]]
        self.assertEqual(len(said), 1)
        self.b.sagt(tid, "ordnen")
        wissen.entscheiden(self.b)
        self.assertEqual(len([c for c in self.b.calls if c[0] == "unblock"]), 4, "„ordnen“ did not send it again")

    def test_an_ordering_outside_the_board_is_never_read(self):
        tid = self.alte_karte()
        wissen.entscheiden(self.b)
        geheim = self.d / "geheim.json"
        geheim.write_text(json.dumps(FIXTURE["ordnung"]))
        self.b.files[9] = {"id": 9, "task": tid, "filename": wissen.ORDNUNG, "stored_path": str(geheim)}
        wissen.entscheiden(self.b)
        with wissen.Stand() as st:
            self.assertEqual(len(st.d["roh"]), 55, "a file outside the board was taken")
        self.assertIn("liegt nicht im Auftragsbrett", self.b.comments[tid][-1]["body"])
        self.assertEqual(self.b.files, {})


if __name__ == "__main__":
    unittest.main()

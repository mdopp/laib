"""laib#1577 points 1 and 2 (the owner's audit of 2026-12-14): a card that waits for the owner's tap in the Inbox goes
back to work once he decided, and a card closes only with its proof in the note.

laibctl notes a card's Inbox card in its folder; werkstatt-fertig's entscheiden holds „fertig“ while that card waits
and puts the check it ran once more into the closing note; werkstatt-wecken (dev's pass) gives a blocked card back
once its Inbox card is decided. Each against fakes: a temp folder, the Inbox as JSON, the board as the fake hermes of
test_claudelane.py or as functions. Ablauf L-182, L-183."""
import importlib.util, json, os, sys, tempfile, time, unittest, unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, HERE / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


F = load("werkstatt_fertig", "fertig.py")
W = load("werkstatt_wecken", "wecken.py")
ctl = load("laibctl", "laibctl.py")
kontext = load("brett_kontext", "brett_kontext.py")

PRUEFE_GRUEN = "print('ok: Die Seite antwortet zu Hause')\n"
ISO = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))   # noqa: E731


def inbox_run(*karten):
    """a fake subprocess.run for `laib inbox --all --limit 0` that answers these cards; other calls run for real"""
    import subprocess
    echt = subprocess.run

    def run(argv, **kw):
        if list(argv[1:3]) == ["inbox", "--all"]:
            return subprocess.CompletedProcess(argv, 0, json.dumps(list(karten)), "")
        return echt(argv, **kw)
    return run


class Ordner(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.ws = t.name


class Merken(Ordner):
    """the Werkstatt's `laib` notes the Inbox card a card filed"""

    def test_a_proposal_from_a_card_is_noted_in_its_folder_from_json_or_text(self):
        env = {"HERMES_KANBAN_TASK": "t_1", "HERMES_KANBAN_WORKSPACE": self.ws}
        ctl.merken("propose", json.dumps({"id": 41, "status": "open"}), env, str(HERE / "fertig.py"))
        ctl.merken("repair", "Vorschlag #42 angelegt (services/x).", env, str(HERE / "fertig.py"))
        self.assertEqual(F.vorschlaege(self.ws), [41, 42])
        claude = {"WERKSTATT_KARTE": "t_2", "WERKSTATT_KARTE_ORDNER": self.ws}
        ctl.merken("propose", json.dumps({"id": 43}), claude, str(HERE / "fertig.py"))
        self.assertEqual(F.vorschlaege(self.ws), [41, 42, 43], "the Claude lane's card too")

    def test_nothing_is_noted_outside_a_card_for_a_probe_or_another_verb(self):
        modul = str(HERE / "fertig.py")
        ctl.merken("propose", json.dumps({"id": 1}), {}, modul)
        ctl.merken("propose", json.dumps({"id": 2}), {"HERMES_KANBAN_TASK": "t", "HERMES_KANBAN_WORKSPACE": self.ws,
                                                      "LAIB_PROBE": "1"}, modul)
        ctl.merken("status", json.dumps({"id": 3}), {"HERMES_KANBAN_TASK": "t", "HERMES_KANBAN_WORKSPACE": self.ws}, modul)
        ctl.merken("propose", "kein Vorschlag", {"HERMES_KANBAN_TASK": "t", "HERMES_KANBAN_WORKSPACE": self.ws}, "/nicht/da.py")
        self.assertEqual(F.vorschlaege(self.ws), [])

    def test_the_claude_lane_gives_claude_its_card_and_folder(self):
        lane = load("claudelane", "claudelane.py")
        cfg = lane.config_from_env({})
        env = lane.claude_env(cfg, "t_9", workspace="/auftragsbrett/x/t_9")
        self.assertEqual((env["WERKSTATT_KARTE"], env["WERKSTATT_KARTE_ORDNER"]), ("t_9", "/auftragsbrett/x/t_9"))
        self.assertNotIn("WERKSTATT_KARTE", lane.claude_env(cfg, "faehig"))


class Entscheiden(Ordner):
    """werkstatt-fertig when the worker says „fertig“"""

    def test_a_card_whose_inbox_card_waits_does_not_end(self):
        # Ablauf L-182
        F.merken(self.ws, 7)
        Path(self.ws, "pruefe.py").write_text(PRUEFE_GRUEN)
        for offen in ({"id": 7, "status": "open"}, {"id": 7, "status": "approved", "outcome": "waiting"}):
            art, text = F.entscheiden(self.ws, 0, "Was: eine Seite.", "qwen", run=inbox_run(offen))
            self.assertEqual(art, "wartet", offen)
            self.assertIn("#7", text)
            self.assertIn("kanban_block", text, "the lane qwen's way to wait")
        art, text = F.entscheiden(self.ws, 0, "x", "claude", run=inbox_run({"id": 7, "status": "open"}))
        self.assertNotIn("kanban_", text)
        self.assertIn("Wartet auf deine Freigabe: Karte #7", F.warten_frage(self.ws, run=inbox_run({"id": 7, "status": "open"})))
        art, text = F.entscheiden(self.ws, 0, "x", run=inbox_run({"id": 7, "status": "approved", "outcome": "effective"}))
        self.assertEqual(art, "gruen", "decided and carried out: the check decides")

    def test_an_inbox_that_cannot_be_read_does_not_hold_the_card(self):
        F.merken(self.ws, 7)
        Path(self.ws, "pruefe.py").write_text(PRUEFE_GRUEN)
        art, _ = F.entscheiden(self.ws, 0, "x", run=lambda argv, **kw: (_ for _ in ()).throw(OSError("kein laib")) if argv[1:2] == ["inbox"] else __import__("subprocess").run(argv, **kw))
        self.assertEqual(art, "gruen")

    def test_every_closing_note_carries_the_check_or_says_nothing_measured_it(self):
        # Ablauf L-183
        Path(self.ws, "pruefe.py").write_text("print('ok: Die Route ist grün')\nprint('ok: Das Spiel spielt')\n")
        art, text = F.entscheiden(self.ws, 0, "Was: ein Spiel.")
        self.assertEqual(art, "gruen")
        self.assertIn("Geprüft: python3 pruefe.py (werkstatt-fertig), eben vor dem Abschluss erneut gelaufen: grün", text)
        self.assertIn("Die Route ist grün; Das Spiel spielt", text)
        self.assertEqual(F.laeufe(self.ws)[-1]["von"], "fertig", "the runner ran it once more, right then")
        leer = tempfile.mkdtemp(dir=self.ws)
        self.assertEqual(F.entscheiden(leer, 0, "Was: sag mir, wie spät es ist."), ("ungeprueft", F.UNGEPRUEFT))
        self.assertTrue(F.UNGEPRUEFT.startswith("Nicht gemessen:"), "rule 3's words, never „fertig“ alone")

    def test_a_card_that_filed_something_is_asked_once_for_a_check(self):
        F.merken(self.ws, 9)
        run = inbox_run({"id": 9, "status": "approved", "outcome": "effective"})
        art, text = F.entscheiden(self.ws, time.time() - 1, "Was: eine Seite.", run=run)
        self.assertEqual(art, "ohne", "no „Fertig, wenn“, but it changed the box: measure it")
        self.assertIn("etwas in der Inbox vorgeschlagen", text)
        self.assertEqual(F.entscheiden(self.ws, time.time() - 5, "Was: eine Seite.", run=run)[0], "ungeprueft")


class Tor(Ordner):
    """the lane qwen's gate (laib-kontext) puts the proof into kanban_complete and holds it while the Inbox decides"""

    def env(self):
        return {"HERMES_KANBAN_WORKSPACE": self.ws, "BRETT_FERTIG_MODUL": str(HERE / "fertig.py")}

    def test_the_note_gets_the_proof_and_a_waiting_card_is_held(self):
        Path(self.ws, "pruefe.py").write_text(PRUEFE_GRUEN)
        out = kontext.tor("kanban_complete", {"summary": "Die Seite läuft.", "result": "apps/x"}, self.env())
        self.assertEqual(out["action"], "modify")
        for k in ("summary", "result"):
            self.assertIn("Geprüft: python3 pruefe.py", out["args"][k])
        F.merken(self.ws, 5)
        out = kontext.tor("kanban_complete", {"summary": "Fertig."}, self.env(), run=inbox_run({"id": 5, "status": "open"}))
        self.assertEqual(out["action"], "block")
        self.assertIn("Deine Karte #5", out["message"])

    def test_the_gates_add_up_in_one_note(self):
        tore = (lambda t, a: {"action": "modify", "args": {"summary": a["summary"] + " Geprüft: x."}},
                lambda t, a: {"action": "modify", "args": {"summary": a["summary"] + " Gemessen: y."}})
        out = kontext.zusammen("kanban_complete", {"summary": "Fertig.", "result": "r"}, tore)
        self.assertEqual(out["args"], {"summary": "Fertig. Geprüft: x. Gemessen: y.", "result": "r"})
        halt = (tore[0], lambda t, a: {"action": "block", "message": "nein"})
        self.assertEqual(kontext.zusammen("kanban_complete", {"summary": "s"}, halt)["action"], "block")
        self.assertIsNone(kontext.zusammen("kanban_comment", {}, (lambda t, a: None,)))


class Wecken(unittest.TestCase):
    """dev's pass: a blocked card goes back to work once its Inbox card is decided"""

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.stand = str(self.root / "stand.json")
        self.calls, self.inbox_reads = [], 0
        self.blocked_at = time.time() - 600

    def karte(self, kid, *nummern):
        ws = self.root / kid
        ws.mkdir()
        for n in nummern:
            F.merken(str(ws), n)
        return {"id": kid, "status": "blocked", "workspace_path": str(ws)}

    def hermes(self, karten):
        def h(*args):
            self.calls.append(args)
            if args[0] == "list":
                return json.dumps(karten)
            if args[0] == "show":
                return json.dumps({"events": [{"kind": "blocked", "created_at": int(self.blocked_at)}]})
            return ""
        return h

    def inbox(self, *karten):
        def i():
            self.inbox_reads += 1
            return {c["id"]: c for c in karten}
        return i

    def test_a_decision_after_the_block_wakes_the_card_once_with_a_sentence(self):
        # Ablauf L-182
        karten = [self.karte("t_1", 12)]
        box = self.inbox({"id": 12, "status": "approved", "outcome": "effective", "settled": ISO(time.time() - 60)})
        self.assertEqual(W.wecken(self.hermes(karten), box, self.stand), [("t_1", [12])])
        comment = [c for c in self.calls if c[0] == "comment"][0]
        self.assertEqual(comment[1], "t_1")
        self.assertIn("Du hast Karte #12 freigegeben, und die Box hat sie umgesetzt", comment[2])
        self.assertIn("prüft, ob es wirklich wirkt", comment[2])
        self.assertEqual(comment[3:], ("--author", "werkstatt"))
        self.assertIn(("unblock", "t_1"), self.calls)
        self.calls.clear()
        self.assertEqual(W.wecken(self.hermes(karten), box, self.stand), [], "each decision wakes its card once")
        self.assertNotIn(("unblock", "t_1"), self.calls)

    def test_a_no_a_stale_card_and_a_rollback_wake_it_too_with_what_happened(self):
        jetzt = ISO(time.time() - 30)
        faelle = {13: ({"status": "rejected", "rejectReason": "lieber blau", "decided": jetzt}, "abgelehnt: „lieber blau“"),
                  14: ({"status": "stale", "staleReason": "main ist weiter", "decided": jetzt}, "nicht mehr anwenden"),
                  15: ({"status": "approved", "outcome": "rolled-back", "because": "rot", "settled": jetzt}, "wieder zurückgenommen")}
        for n, (c, satz) in faelle.items():
            self.calls.clear()
            karten = [self.karte("t_%d" % n, n)]
            self.assertEqual(W.wecken(self.hermes(karten), self.inbox(dict(c, id=n)), self.stand), [("t_%d" % n, [n])])
            self.assertIn(satz, [c for c in self.calls if c[0] == "comment"][0][2])

    def test_what_still_waits_or_was_decided_before_the_block_does_not_wake_it(self):
        karten = [self.karte("t_1", 12, 13)]
        box = self.inbox({"id": 12, "status": "open"}, {"id": 13, "status": "approved", "outcome": "waiting"})
        self.assertEqual(W.wecken(self.hermes(karten), box, self.stand), [])
        frueh = self.inbox({"id": 12, "status": "rejected", "decided": ISO(self.blocked_at - 300)})
        self.assertEqual(W.wecken(self.hermes(karten), frueh, self.stand), [], "decided before it blocked: not what it waits for")
        self.assertFalse([c for c in self.calls if c[0] in ("comment", "unblock")])

    def test_without_a_card_that_filed_something_the_inbox_is_not_read(self):
        karten = [self.karte("t_1")]
        self.assertEqual(W.wecken(self.hermes(karten), self.inbox(), self.stand), [])
        self.assertEqual(self.inbox_reads, 0)

    def test_the_card_folder_default_is_the_boards_scratch_folder(self):
        with unittest.mock.patch.dict(os.environ, {"HERMES_KANBAN_WORKSPACES_ROOT": "/brett/ws"}):
            self.assertEqual(W.ordner({"id": "t_3"}), "/brett/ws/t_3")
        self.assertEqual(W.ordner({"id": "t_3", "workspace_path": "/x"}), "/x")


class Bild(unittest.TestCase):
    def test_the_image_has_the_pass_and_runs_it_every_minute_as_dev(self):
        cf = (HERE / "Containerfile").read_text()
        self.assertIn("COPY wecken.py /usr/local/bin/werkstatt-wecken", cf)
        self.assertTrue(os.access(HERE / "wecken.py", os.X_OK))
        ep = (HERE / "entrypoint.sh").read_text()
        block = ep[ep.index("werkstatt-wecken):"):]
        block = block[:block.index("\nfi\n")]
        self.assertIn("while sleep 60", block)
        self.assertIn('su dev -c "env -i', block, "dev's pass, in an emptied environment")
        self.assertIn("LAIB_SESSION=wecken", block)


import test_claudelane as tc   # noqa: E402 — its fake hermes and claude


class ClaudeSpur(tc.Board):
    """the Claude lane's runner: a card whose Inbox card waits is blocked with what it waits for, never completed"""

    def laib(self, *karten):
        d = self.root / "laibbin"
        d.mkdir(exist_ok=True)
        (d / "laib").write_text("#!/bin/sh\n[ \"$1 $2\" = \"inbox --all\" ] || exit 2\ncat <<'J'\n%s\nJ\n" % json.dumps(list(karten)))
        (d / "laib").chmod(0o755)
        patch = unittest.mock.patch.dict(os.environ, {"PATH": "%s:%s" % (d, os.environ["PATH"])})
        patch.start()
        self.addCleanup(patch.stop)

    def test_fertig_while_the_tap_is_missing_blocks_the_card_and_a_later_fertig_carries_the_proof(self):
        # Ablauf L-182, L-183
        ws = self.root / "workspaces" / "t_1"
        ws.mkdir(parents=True)
        F.merken(str(ws), 21)
        (ws / "pruefe.py").write_text(PRUEFE_GRUEN)
        self.laib({"id": 21, "status": "open"})
        self.card()
        self.say({"ergebnis": "fertig", "text": "Die Seite ist eingereicht."})
        self.assertEqual(tc.lane.tick(self.cfg), "frage")
        self.assertEqual(self.status(), "blocked")
        self.assertNotIn("complete", [c["argv"][0] for c in self.calls()], "never closed while the tap is missing")
        block = [c for c in self.calls() if c["argv"][0] == "block"][-1]["argv"]
        self.assertTrue(any("Wartet auf deine Freigabe: Karte #21" in a for a in block), block)
        self.assertEqual(len(self.claude_calls()), 1, "waiting is no red check: Claude is not sent on")


if __name__ == "__main__":
    unittest.main()

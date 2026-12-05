"""laib#1357: a Laib review card per release and per PR into the kernel, for the Claude lane."""
import importlib.util, json, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("pruefung", HERE / "pruefung.py")
pr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pr)


class GH:
    def __init__(self, tags, prs):
        self.tags, self.prs, self.calls = tags, prs, []

    def __call__(self, *args):
        self.calls.append(args)
        if args[:2] == ("release", "list"):
            return json.dumps([{"tagName": t} for t in reversed(self.tags)])
        if args[:2] == ("pr", "list"):
            return json.dumps(self.prs)
        return "diff --git a/cmd/laib/x.go b/cmd/laib/x.go\n+func neu() {}\n"


class Brett:
    def __init__(self):
        self.cards, self.attached = {}, {}

    def __call__(self, *args):
        if args[0] == "create":
            key = args[args.index("--idempotency-key") + 1]
            if key not in self.cards:
                self.cards[key] = {"id": "t_%d" % len(self.cards), "title": args[1], "body": args[args.index("--body") + 1],
                                   "assignee": args[args.index("--assignee") + 1]}
            return json.dumps(self.cards[key])
        if args[0] == "attachments":
            return json.dumps([{"filename": n} for n in self.attached.get(args[1], [])])
        if args[0] == "attach":
            self.attached.setdefault(args[1], []).append(Path(args[2]).name)
            self.text = Path(args[2]).read_text()
        return ""


class Pruefung(unittest.TestCase):
    def setUp(self):
        self.old = pr.STATE
        pr.STATE = Path(tempfile.mkdtemp()) / "state.json"

    def tearDown(self):
        pr.STATE = self.old

    def test_a_release_and_a_kernel_pr_each_get_one_card_for_claude(self):
        # Ablauf L-103
        prs = [{"number": 10, "title": "alt", "files": [{"path": "cmd/laib/a.go"}]}]
        gh, b = GH(["v2.46.0"], prs), Brett()
        self.assertEqual(pr.durchgang(gh, b), [], "the first pass reviewed the history")
        gh.tags.append("v2.47.0")
        gh.prs = prs + [{"number": 11, "title": "Neues Verb", "files": [{"path": "haushalt/verb.go"}]},
                        {"number": 12, "title": "Nur Doku", "files": [{"path": "docs/x.md"}]}]
        filed = pr.durchgang(gh, b)
        self.assertEqual(len(filed), 2)
        rel, p11 = b.cards["laib-pruefung:v2.47.0"], b.cards["laib-pruefung:pr11"]
        self.assertNotIn("laib-pruefung:pr12", b.cards, "a PR that does not touch the kernel got a card")
        self.assertEqual((rel["assignee"], p11["assignee"]), ("claude", "claude"))
        self.assertEqual(rel["title"], "Laib-Prüfung: Release v2.47.0")
        for must in ("does-this-belong-in-laib", "gh issue create", "schließ die Karte", "änderst keinen Code", "die Box nicht"):
            self.assertIn(must, p11["body"])
        self.assertIn(("api", "repos/mdopp/laib/compare/v2.46.0...v2.47.0", "-H", "Accept: application/vnd.github.diff"), gh.calls)
        self.assertEqual(b.attached[p11["id"]], ["laib-pr11.diff"])
        self.assertIn("+func neu()", b.text)
        self.assertEqual(pr.durchgang(gh, b), [], "filed twice")

    def test_the_hourly_pass_runs_it_with_the_board_named(self):
        entry = (HERE / "entrypoint.sh").read_text()
        self.assertIn("werkstatt-laib-pruefung", entry)
        self.assertIn("HERMES_KANBAN_HOME=BRETT", (HERE / "pruefung.py").read_text())
        self.assertIn("COPY pruefung.py /usr/local/bin/werkstatt-laib-pruefung", (HERE / "Containerfile").read_text())


if __name__ == "__main__":
    unittest.main()

"""laib#1357: at most one Laib review card a day, for every release and kernel PR since the last one, for the Claude lane."""
import importlib.util, json, tempfile, unittest
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("pruefung", HERE / "pruefung.py")
pr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pr)

KERN = lambda n, t="Neues Verb": {"number": n, "title": t, "files": [{"path": "haushalt/verb%d.go" % n}]}


def um(tag, stunde=9):
    return lambda: datetime.fromisoformat("%sT%02d:00:00" % (tag, stunde)).replace(tzinfo=pr.TZ).timestamp()


class GH:
    def __init__(self, tags, prs):
        self.tags, self.prs, self.calls, self.head, self.zu_gross = tags, prs, [], "a" * 40, False

    def __call__(self, *args):
        self.calls.append(args)
        if args[:2] == ("release", "list"):
            return json.dumps([{"tagName": t} for t in reversed(self.tags)])
        if args[:2] == ("pr", "list"):
            return json.dumps(self.prs)
        if args[0] == "api" and args[1].endswith("/commits/main"):
            return json.dumps({"sha": self.head})
        if self.zu_gross:
            raise RuntimeError("gh api: HTTP 406: Sorry, this diff is taking too long to generate.")
        return "diff --git a/cmd/laib/x.go b/cmd/laib/x.go\n+func neu() {}\n"

    def compares(self):
        return [c[1].split("/compare/")[1] for c in self.calls if c[0] == "api" and "/compare/" in c[1]]


class Brett:
    def __init__(self):
        self.cards, self.attached, self.comments = {}, {}, {}

    def __call__(self, *args):
        if args[0] == "create":
            key = args[args.index("--idempotency-key") + 1]
            if key not in self.cards:
                self.cards[key] = {"id": "t_%d" % len(self.cards), "title": args[1], "body": args[args.index("--body") + 1],
                                   "assignee": args[args.index("--assignee") + 1], "status": "ready"}
            return json.dumps(self.cards[key])
        if args[0] == "show":
            t = self.by_id(args[1])
            if t is None:
                raise RuntimeError("hermes kanban show: no such task")
            return json.dumps({"task": t})
        if args[0] == "comment":
            self.comments.setdefault(args[1], []).append(args[2])
        if args[0] == "archive":
            self.by_id(args[1])["status"] = "archived"
        if args[0] == "attachments":
            return json.dumps([{"filename": n} for n in self.attached.get(args[1], [])])
        if args[0] == "attach":
            self.attached.setdefault(args[1], []).append(Path(args[2]).name)
            self.text = Path(args[2]).read_text()
        return ""

    def by_id(self, tid):
        return next((c for c in self.cards.values() if c["id"] == tid), None)


class Pruefung(unittest.TestCase):
    def setUp(self):
        self.old = pr.STATE
        pr.STATE = Path(tempfile.mkdtemp()) / "state.json"

    def tearDown(self):
        pr.STATE = self.old

    def test_a_day_of_releases_and_kernel_prs_is_one_card_for_claude(self):
        # Ablauf L-107: „Warum jede Version?“ (owner 2026-12-07): one card a day, one range
        gh, b = GH(["v2.46.0"], [KERN(10, "alt")]), Brett()
        self.assertEqual(pr.durchgang(gh, b, um("2026-12-07", 8)), [], "the first pass reviewed the history")
        gh.tags += ["v2.47.0", "v2.48.0", "v2.49.0"]
        gh.prs += [KERN(11), KERN(12, "Noch eins"), {"number": 13, "title": "Nur Doku", "files": [{"path": "docs/x.md"}]}]
        filed = pr.durchgang(gh, b, um("2026-12-07", 9))
        self.assertEqual(len(filed), 1, "more than one card for one day")
        card = b.cards["laib-pruefung:2026-12-07"]
        self.assertEqual(card["assignee"], "claude")
        self.assertEqual(card["title"], "Laib-Prüfung: 2026-12-07 · Releases v2.47.0–v2.49.0, 2 PRs in den Kern")
        for must in ("does-this-belong-in-laib", "gh issue create", "schließ die Karte ab", "fuehre-mich", "eine Frage auf einmal",
                     "wahl", "Chefin oder ein Technikchef", "Nur wenn der Besitzer entscheiden muss", "änderst keinen Code",
                     "die Box nicht", "v2.47.0, v2.48.0, v2.49.0", "#11", "#12", "git diff v2.46.0 aaaaaaaaaaaa"):
            self.assertIn(must, card["body"])
        self.assertNotIn("Nur Doku", card["body"], "a PR that does not touch the kernel is named")
        self.assertEqual(gh.compares(), ["v2.46.0..." + "a" * 40], "not one range since the last review")
        self.assertEqual(b.attached[card["id"]], ["laib-2026-12-07.diff"])
        self.assertIn("+func neu()", b.text)
        # more releases the same day wait for tomorrow's card
        gh.tags.append("v2.50.0")
        self.assertEqual(pr.durchgang(gh, b, um("2026-12-07", 23)), [], "a second card the same day")
        gh.head = "b" * 40
        card["status"] = "done"
        self.assertEqual(len(pr.durchgang(gh, b, um("2026-12-08", 1))), 1)
        nxt = b.cards["laib-pruefung:2026-12-08"]
        self.assertEqual(nxt["title"], "Laib-Prüfung: 2026-12-08 · Release v2.50.0")
        self.assertEqual(gh.compares()[-1], "a" * 40 + "..." + "b" * 40, "the next range does not start where the last ended")
        self.assertEqual(card["status"], "done", "a finished review was touched")
        self.assertEqual(pr.durchgang(gh, b, um("2026-12-09")), [], "a card with nothing new")

    def test_a_waiting_review_is_closed_by_the_next_that_covers_it(self):
        gh, b = GH(["v2.46.0"], []), Brett()
        pr.durchgang(gh, b, um("2026-12-07"))
        gh.tags.append("v2.47.0")
        pr.durchgang(gh, b, um("2026-12-07"))
        alt = b.cards["laib-pruefung:2026-12-07"]
        alt["status"] = "blocked"   # waits for the owner
        gh.tags.append("v2.48.0")
        gh.head = "b" * 40
        [neu] = pr.durchgang(gh, b, um("2026-12-08"))
        self.assertEqual(alt["status"], "archived", "the covered review stayed")
        self.assertIn(neu, b.comments[alt["id"]][0], "the closed card does not name its successor")
        self.assertEqual(gh.compares()[-1], "v2.46.0..." + "b" * 40, "the new range does not cover the closed card's")
        self.assertIn(alt["id"], b.cards["laib-pruefung:2026-12-08"]["body"], "the new card does not take over the open questions")
        # a running review is not taken from its worker
        b.cards["laib-pruefung:2026-12-08"]["status"] = "running"
        gh.tags.append("v2.49.0")
        gh.head = "c" * 40
        pr.durchgang(gh, b, um("2026-12-09"))
        self.assertEqual(b.cards["laib-pruefung:2026-12-08"]["status"], "running")
        self.assertEqual(gh.compares()[-1], "b" * 40 + "..." + "c" * 40)

    def test_the_state_of_a_card_per_release_carries_on(self):
        # the state werkstatt-laib-pruefung wrote until 2026-12-07; the cards it filed are left as they are
        pr.STATE.write_text(json.dumps({"releases": ["v2.45.0", "v2.46.0"], "prs": [10]}))
        gh, b = GH(["v2.45.0", "v2.46.0", "v2.47.0"], [KERN(10)]), Brett()
        self.assertEqual(len(pr.durchgang(gh, b, um("2026-12-07"))), 1)
        self.assertEqual(gh.compares(), ["v2.46.0..." + "a" * 40])
        self.assertEqual(b.comments, {}, "an old card was touched")

    def test_a_diff_github_will_not_give_says_how_to_get_it(self):
        gh, b = GH(["v2.46.0"], []), Brett()
        pr.durchgang(gh, b, um("2026-12-07"))
        gh.tags.append("v2.47.0")
        gh.zu_gross = True
        self.assertEqual(len(pr.durchgang(gh, b, um("2026-12-07"))), 1)
        self.assertIn("git diff v2.46.0 " + "a" * 40, b.text)

    def test_the_hourly_pass_runs_it_with_the_board_named(self):
        entry = (HERE / "entrypoint.sh").read_text()
        self.assertIn("werkstatt-laib-pruefung", entry)
        self.assertIn("HERMES_KANBAN_HOME=BRETT", (HERE / "pruefung.py").read_text())
        self.assertIn("COPY pruefung.py /usr/local/bin/werkstatt-laib-pruefung", (HERE / "Containerfile").read_text())


if __name__ == "__main__":
    unittest.main()

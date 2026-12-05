"""The app's Aufträge reach the Auftragsbrett through the Bote's door, never through Laib
(ADR 0038 §4, owner 2026-12-04: „Laib muss sicher und stabil sein“).

laib#1350 would have given the hand `homes` a verb `auftrag` that ran
`hermes kanban` in the kernel; it was closed. This fails if that comes
back by any road: a verb `auftrag` in Laib's verb table, in the default
policy's hand `homes`, or in what the homes template says its token may
do; and it holds the road that replaced it: Homes gets the door's address
and key, the key is the Bote's own, generated and held by nobody else.
"""
import re, unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]


def text(path):
    return (REPO / path).read_text()


class KeinAuftragInLaib(unittest.TestCase):
    def test_laib_has_no_verb_auftrag(self):
        # Ablauf L-94: Laib has no verb for the board
        verbs = re.findall(r'\{Name: "([a-z_]+)"', text("cmd/laib/main.go"))
        self.assertIn("aufgabe", verbs, "the verb table moved: read cmd/laib/main.go again")
        self.assertNotIn("auftrag", verbs)
        self.assertNotIn("auftrag_kern", verbs)
        for path in ("cmd/laib", "haushalt", "internal/mcp"):
            for f in (REPO / path).glob("*.go"):
                self.assertNotIn('"laib_auftrag', f.read_text(), f)

    def test_the_hand_homes_may_not_call_it(self):
        policy = re.search(r"\\n  homes: \{([^}]*)\}", text("internal/state/types.go"))   # a Go string: its line breaks are \\n
        self.assertIsNotNone(policy, "the default policy's hand homes moved: read internal/state/types.go again")
        verbs = re.search(r"verbs: \[([^\]]*)\]", policy.group(1)).group(1).split(", ")
        self.assertIn("aufgabe", verbs)
        self.assertNotIn("auftrag", verbs)
        token = next(line for line in text("templates/homes/laib.yml").splitlines() if "name: HOMES_LAIB_TOKEN" in line)
        self.assertNotRegex(token, r"\bauftrag\b")

    def test_homes_gets_the_door_of_the_bote(self):
        container = text("templates/homes/homes.container")
        self.assertIn("Environment=HOMES_BRETT_URL=${BRETT_URL}", container)
        self.assertIn("Environment=HOMES_BRETT_KEY=${BRETT_KEY}", container)
        values = text("templates/homes/values.example.yml")
        self.assertRegex(values, r"(?m)^BRETT_URL: http://host\.containers\.internal:8647 ")
        self.assertRegex(values, r"(?m)^BRETT_KEY: !secret BOTE_BRETT_KEY ")
        self.assertNotIn("5900", re.search(r"(?m)^BRETT_URL: .*$", values).group(0), "the door is the Bote's, not Laib's MCP")
        # the key is the Bote's, generated on its add (no external, no mint), and Homes only borrows it
        bote = text("templates/bote/laib.yml")
        entry = re.search(r"(?m)^  - name: BOTE_BRETT_KEY .*\n((?:    .*\n)*)", bote)
        self.assertIsNotNone(entry)
        self.assertNotIn("external", entry.group(1))
        self.assertNotIn("mint", entry.group(1))
        homes = re.search(r"(?m)^  - name: BOTE_BRETT_KEY .*\n((?:    .*\n)*)", text("templates/homes/laib.yml"))
        self.assertIn("external: true", homes.group(1))
        self.assertIn("optional: true", homes.group(1))
        for tpl in (REPO / "templates").iterdir():
            if tpl.name in ("bote", "homes") or not (tpl / "laib.yml").exists():
                continue
            self.assertNotIn("BOTE_BRETT_KEY", (tpl / "laib.yml").read_text(), tpl.name + " holds the door's key")


if __name__ == "__main__":
    unittest.main()

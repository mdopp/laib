"""#1478: workers write for people (owner 2026-12-07: „Ich sterbe vor Langeweile und genervtheit wenn ich
so etwas sehe.“). The guide's skill schreib-fuer-menschen holds the rules and its before/after pairs;
modelltest/lesbar.py checks what a machine can. The probe must be able to fail: every „Before“ of the
skill breaks a rule, every „After“ keeps all, and the lanes' standing instructions name the skill."""
import re, sys, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "modelltest"))
import lesbar  # noqa: E402

SKILL = HERE / "guide" / "skills" / "schreib-fuer-menschen" / "SKILL.md"
BAD = ("Die Prüfung von v2.58.0 ist fertig: Ich habe zwei Befunde gemeldet, neue Verben, Hände, Programme oder "
       "Verbindungen im Kern gibt es nicht. Die Karte bleibt angehalten, bis Sie über die zwei Issues entschieden "
       "haben: #1442 und #1443. Soll ich die Issues so lassen oder haben Sie eine andere Gewichtung?")


def beispiele():
    """the skill's text blocks as (before or after, text, is it a question)"""
    s = SKILL.read_text()
    out = []
    for m in re.finditer(r"```text\n(.*?)\n```", s, re.S):
        vorher = s[:m.start()]
        art = "Before" if vorher.rfind("\nBefore") > vorher.rfind("\nAfter") else "After"
        text = m.group(1)
        out.append((art, text, "wahl:" in text or "?" in text))
    return out


class Schreiben(unittest.TestCase):
    def test_the_owners_example_breaks_the_rules_a_machine_sees(self):
        b = lesbar.befunde("BLOCKED: " + BAD, frage=True)
        for regel in ("du, nicht Sie", "keine Fachwörter, Pfade, Befehle oder Nummern", "kein „Ich habe …“",
                      "kein roher Vorsatz, kein Emoji", "zwei bis drei Antworten (wahl)", "sagt, was ohne ihn passiert"):
            self.assertFalse(b[regel], regel)
        self.assertLess(lesbar.punkte(BAD, frage=True), 0.5)

    def test_every_before_of_the_skill_fails_and_every_after_passes(self):
        bsp = beispiele()
        self.assertGreaterEqual(sum(a == "Before" for a, _, _ in bsp), 5, "the skill lost its pairs")
        self.assertGreaterEqual(sum(a == "After" for a, _, _ in bsp), 4)
        for art, text, frage in bsp:
            b = lesbar.befunde(text, frage=frage)
            if art == "Before":
                self.assertFalse(all(b.values()), "a bad example the check lets through:\n" + text)
            else:
                self.assertEqual([k for k, v in b.items() if not v], [], text)

    def test_each_rule_alone(self):
        gut = "Dein Drucker druckt wieder.\nDu musst nichts tun."
        self.assertEqual(lesbar.punkte(gut), 1.0)
        self.assertFalse(lesbar.befunde("Der Drucker druckt wieder, können Sie das prüfen")["du, nicht Sie"])
        self.assertFalse(lesbar.befunde("Der Drucker hat Ihre Seite gedruckt.")["du, nicht Sie"])
        self.assertTrue(lesbar.befunde("Die Kinder sind da. Sie spielen im Garten.")["du, nicht Sie"], "„sie“ at a sentence's start")
        self.assertFalse(lesbar.befunde("\n".join(["Eine Zeile."] * 6))["höchstens 5 Zeilen und 90 Wörter"])
        self.assertFalse(lesbar.befunde(" ".join(["Wort"] * 91))["höchstens 5 Zeilen und 90 Wörter"])
        self.assertFalse(lesbar.befunde("Die Pflicht lief.")["keine Fachwörter, Pfade, Befehle oder Nummern"], "the cold reader")
        self.assertFalse(lesbar.befunde("Der State ist kaputt.")["keine Fachwörter, Pfade, Befehle oder Nummern"])
        self.assertTrue(lesbar.befunde("Der State (was die Box sich merkt) ist kaputt.")["keine Fachwörter, Pfade, Befehle oder Nummern"])
        self.assertFalse(lesbar.befunde("Lies /var/opt/laib/laib.")["keine Fachwörter, Pfade, Befehle oder Nummern"])
        self.assertTrue(lesbar.befunde("Hier: https://admin.example/inbox#1442")["keine Fachwörter, Pfade, Befehle oder Nummern"])
        self.assertFalse(lesbar.befunde("Ich habe die Logs gelesen.")["kein „Ich habe …“"])
        self.assertFalse(lesbar.befunde("Alles grün \U0001F389")["kein roher Vorsatz, kein Emoji"])
        frage = "Der Drucker ist leer.\nWenn du nichts tust: druckt er morgen nicht.\n"
        self.assertFalse(lesbar.befunde(frage, frage=True)["zwei bis drei Antworten (wahl)"])
        self.assertTrue(lesbar.befunde(frage + 'wahl: ["Bestellen", "Später"]', frage=True)["zwei bis drei Antworten (wahl)"])
        self.assertTrue(lesbar.befunde(frage, frage=True, wahl=["Bestellen", "Später"])["zwei bis drei Antworten (wahl)"],
                        "a lane's choices outside the text count")
        self.assertFalse(lesbar.befunde('Der Drucker ist leer.\nwahl: ["Bestellen", "Später"]', frage=True)["sagt, was ohne ihn passiert"])

    def test_the_workers_are_told(self):
        for f in ("brett.py", "claudelane.py", "guide/AGENTS.md"):
            self.assertIn("schreib-fuer-menschen", (HERE / f).read_text(), f)
        for f in ("fuehre-mich", "when-to-ask-and-how-to-put-a-decision-to-the-operator"):
            self.assertIn("schreib-fuer-menschen", (HERE / "guide" / "skills" / f / "SKILL.md").read_text(), f)


if __name__ == "__main__":
    unittest.main()

"""A stranger's change reaches the owner once, when nothing is missing, and as a card no worker takes (Ablauf L-232)."""
import importlib.util, json, tempfile, unittest
from pathlib import Path

ORDNER = Path(__file__).resolve().parent.parent / "routinen" / "eingebaut" / "fremde-aenderungen"
spec = importlib.util.spec_from_file_location("fremde", ORDNER / "run.py")
fa = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fa)
GUT = {"projekt": "mdopp/homes", "nummer": 7, "wort": "erfuellt", "titel": "Wetter", "stand": "a1", "satz": "Die Startseite zeigt das Wetter."}


class Fremde(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        fa.STATE, self.karten = Path(d.name) / "s" / "f.json", []

    def gang(self, *alle):
        def befehl(*a, **kw):
            self.karten.append(a)
            return '{"id": "t_1"}'
        return fa.durchgang(lambda _: [dict(x) for x in alle], befehl)

    # Ablauf L-232
    def test_one_card_per_state_and_it_waits_for_him(self):
        self.assertEqual(self.gang(GUT), {"karte": "t_1", "neu": 1, "angesehen": 1})
        k = self.karten[0]
        self.assertEqual(k[k.index("--initial-status") + 1], "blocked")
        self.assertNotIn("--assignee", k)
        text = k[k.index("--body") + 1]
        for s in ("Die Startseite zeigt das Wetter.", "https://github.com/mdopp/homes/pull/7/files", "Tust du nichts, bleibt alles, wie es ist.", "(fremder Text): Wetter"):
            self.assertIn(s, text)
        self.assertEqual(self.gang(GUT)["neu"], 0)
        self.assertEqual(self.gang({**GUT, "stand": "b2"})["neu"], 1)

    def test_what_misses_a_rule_or_still_waits_is_no_card(self):
        self.assertEqual(self.gang({"projekt": "mdopp/homes", "nummer": 8, "wort": "auflagen"}, {"projekt": "mdopp/laib", "nummer": 9, "wort": "waits for the checks"})["neu"], 0)
        self.assertEqual(self.karten, [])

    def test_not_reviewed_is_said_and_holds_nobody_else_up(self):
        offen = {"projekt": "mdopp/laib", "nummer": 9, "wort": "not reviewed", "grund": "zu lang"}
        self.assertEqual(self.gang(offen, GUT)["neu"], 1)
        self.assertEqual(self.karten[0], ("laib", "note", "--kind", "watch", "Fremde Änderung mdopp/laib#9: nicht geprüft, zu lang"))
        self.gang(offen, GUT)
        self.assertEqual(len(self.karten), 2, "every hour the same note")


if __name__ == "__main__":
    unittest.main()

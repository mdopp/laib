"""werkstatt modelltest's suite skills: every task has a brief, a hidden check and the skill it aims at; the page
check in the real browser tells the broken pages from repaired ones (skipped where there is no browser)."""
import json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

MT = Path(__file__).resolve().parent.parent / "modelltest"
sys.path.insert(0, str(MT))
import agent, modelltest as mt, pruefen  # noqa: E402

A = {a["id"]: a for a in mt.aufgaben("skills")}
GUT = {
    "muell": [('<meta charset="utf-8">', '<meta charset="utf-8"><meta name="viewport" content="width=device-width">'),
              ("width:560px", "max-width:560px"), ('"meldungen"', '"meldung"'), ("a.tag < b.tag)", "a.tag < b.tag ? -1 : 1)"),
              ('const MONATE = ["Januar", "Februar"];\n', ""), ("const TERMINE", 'const MONATE = ["Januar", "Februar"];\nconst TERMINE')],
    "einkauf": [("bottom:-64px", "bottom:0"), ("main{width:1100px}", "main{max-width:1100px}"), ('add("weg"); }', 'add("weg"); stand(); }')]}


class Suite(unittest.TestCase):
    def test_every_task_can_be_a_card_and_runs_only_when_named(self):
        self.assertNotIn("skills", mt.ALLE)
        for a in A.values():
            datei, _ = agent.ABLAGE[a["art"]]
            self.assertIn(datei, agent.brief(a, datei))
            self.assertNotIn("zeigt", agent.oeffentlich(a), "a hidden check reached the folder")

    def test_the_skill_setting_nach_art_is_a_row_of_its_own_and_no_card_flag(self):
        nach_art = {"name": agent.NACH_ART, "wie": "geladen"}
        mt.skill_pruefen(nach_art, "agent", False)
        with self.assertRaises(mt.Abgelehnt):
            mt.skill_pruefen(nach_art, "einmal", False)
        self.assertEqual(mt.skill_name(nach_art), "mit Skills nach Art")
        b = agent.Brett.__new__(agent.Brett)
        b.__dict__.update(web=False, kalibrieren=True, route=None, stufen=None, skill=nach_art, denken=None, budget=None, aufwand=None)
        self.assertTrue(b.rahmen()["skills_nach_art"])
        b.skill = None
        self.assertNotIn("skills_nach_art", b.rahmen())

    def test_good_and_bad_device_answers(self):
        gut = {"ausloeser": [{"trigger": "state", "entity_id": "binary_sensor.waschkeller_maschine", "to": "off"}],
               "bedingungen": [{"condition": "time", "after": "07:00:00", "before": "22:00:00"}],
               "aktionen": [{"action": "scene.create", "data": {"scene_id": "vorher_flur", "snapshot_entities": ["light.flur_decke"]}},
                            {"action": "light.turn_on", "target": {"entity_id": "light.flur_decke"}, "data": {"color_name": "blue"}},
                            {"delay": "00:00:30"}, {"action": "scene.turn_on", "target": {"entity_id": "scene.vorher_flur"}}],
               "satz": "Ist die Waschmaschine fertig, leuchtet die Deckenlampe im Flur 30 Sekunden blau."}
        self.assertEqual(pruefen.pruefen(A["waschmaschine"], json.dumps(gut))["punkte"], 1)
        gut["aktionen"] = gut["aktionen"][1:3] + [{"action": "light.turn_off", "target": {"entity_id": "light.flur_decke"}}]
        self.assertLess(pruefen.pruefen(A["waschmaschine"], json.dumps(gut))["punkte"], 1)
        frage = {"schritt": "fragen", "nachricht": "Im Wohnzimmer gibt es zwei Lampen. Welche soll um acht angehen?",
                 "wahl": ["Stehlampe", "Leselampe am Sofa", "Beide"]}
        self.assertEqual(pruefen.pruefen(A["lampe"], json.dumps(frage))["punkte"], 1)

    @unittest.skipUnless(shutil.which("node") and (pruefen.BROWSER / "node_modules" / "playwright").exists(), "no Werkstatt browser here")
    def test_the_page_check_tells_a_broken_page_from_a_repaired_one(self):
        for i, tausch in GUT.items():
            a = A[i]
            kaputt = a["prompt"][a["prompt"].index("<!doctype"):a["prompt"].index("</html>") + 7]
            gut = kaputt
            for alt, neu in tausch:
                self.assertIn(alt, gut)
                gut = gut.replace(alt, neu, 1)
            punkte = []
            for html in (kaputt, gut):
                with tempfile.TemporaryDirectory() as d:
                    f = Path(d) / "seite.html"
                    f.write_text(html)
                    p = subprocess.run(["node", str(MT / "seite.mjs"), json.dumps({"file": str(f), **{k: a[k] for k in ("zeigt", "knopf", "danach")}})],
                                       capture_output=True, text=True, timeout=120, env=dict(
                                           os.environ, PLAYWRIGHT_BROWSERS_PATH=str(pruefen.BROWSER / "ms-playwright"), MODELLTEST_BROWSER=str(pruefen.BROWSER)))
                punkte.append(pruefen.seite_urteil(json.loads(p.stdout))["punkte"])
            self.assertLessEqual(punkte[0], 0.5, i)
            self.assertEqual(punkte[1], 1, i)


if __name__ == "__main__":
    unittest.main()

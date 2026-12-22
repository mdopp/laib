"""Each order gets the guide's skills that fit it, and says which (owner 2026-12-22, Ablauf L-219).

brett_skills.py's table, the guide's skills it reads, both lanes: the lane qwen's arbeiter, its SOUL and its plugin;
the Claude lane's prompt and stream, against test_claudelane.py's fake hermes and claude."""
import importlib.util, json, os, re, sqlite3, sys, tempfile, unittest, unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
GUIDE = HERE / "guide"
os.environ["BRETT_GUIDE"] = str(GUIDE)   # before brett_skills loads: it reads the guide's folder from here


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, HERE / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


S, R = load("brett_skills", "brett_skills.py"), load("brett_route", "brett_route.py")
arbeiter, kontext, brett = load("brett_arbeiter", "brett_arbeiter.py"), load("brett_kontext", "brett_kontext.py"), load("brett", "brett.py")
from test_claudelane import Board, lane  # noqa: E402

SEITE = "Bau eine Seite für die Müllabfuhr.\nFertig, wenn: sie lädt."
LICHT = "Wenn das Licht im Flur angeht, soll das Nachtlicht aus."


class Leitfaden(unittest.TestCase):
    """what the table and a small model need from each SKILL.md"""

    def test_every_skill_has_a_title_a_short_form_and_a_first_sentence_hermes_shows_whole(self):
        for n in S.alle(GUIDE):
            text = (GUIDE / "skills" / n / "SKILL.md").read_text()
            self.assertIn(f"\nname: {n}\n", text)
            self.assertNotEqual(S.titel(n, GUIDE), n, f"{n}: no `titel` for a person")
            self.assertTrue(200 <= len(S.kurz(n, GUIDE)) <= S.KURZ_MAX, f"{n}: „## Kurz“ has {len(S.kurz(n, GUIDE))} characters")
            satz = re.match(r'[^.?!]+[.?!]', re.search(r'(?m)^description: "?(.+)$', text).group(1)).group(0)
            self.assertLessEqual(len(satz), 57, f"{n}: Hermes cuts a description after 57 characters: {satz}")

    def test_every_skill_the_table_or_a_skill_names_exists(self):
        da = set(S.alle(GUIDE))
        self.assertEqual({S.IMMER, *(n for n, _ in S.WOERTER), *(n for v in S.JE_ART.values() for n in v)} - da, set())
        self.assertEqual(set(S.JE_ART), set(R.KINDS))
        for n in da:
            text = (GUIDE / "skills" / n / "SKILL.md").read_text()
            for alt in ("am-i-right", "a-page-is-not", "a-measurement-carries", "when-to-ask-and"):
                self.assertNotIn("`" + alt, text, n)


class Tabelle(unittest.TestCase):
    def wahl(self, text):
        return S.waehlen(text, R.einordnen(text)[0], GUIDE)

    def test_the_words_and_the_kind_choose(self):
        # Ablauf L-219
        for text, soll in ((SEITE, ["these-log-auswertung", "fertig-pruefen"]),
                           (LICHT, ["geraete-im-haus"]),
                           ("Ist das neue Modell besser? Mach einen Modelltest.", ["modell-pruefen"]),
                           ("Lies die alte Platte ein: Fotos und Musik.", ["alte-platte-einlesen"]),
                           ("Räum das Wissen auf, nach dem Skill fuehre-mich.", ["fuehre-mich"])):
            self.assertEqual(self.wahl(text)[:len(soll)], soll, text)

    def test_a_voxel_house_a_duty_and_an_example_are_no_devices_and_no_game(self):
        # field: an order for a voxel house opened geraete-im-haus; „veröffentlicht“, „Pflicht“ hold „licht“
        self.assertNotIn("geraete-im-haus", self.wahl("Bau ein Haus aus Voxeln als Seite im Browser."))
        self.assertNotIn("geraete-im-haus", self.wahl("Die Pflicht wurde veröffentlicht, das ist schlicht falsch."))
        self.assertNotIn("these-log-auswertung", self.wahl("Zum Beispiel die Notiz von gestern."))

    def test_never_more_than_two_and_the_writing_rules_never_twice(self):
        alles = " ".join(S.alle(GUIDE)) + " Modelltest Licht Spiel"
        got = S.waehlen(alles, "code", GUIDE)
        self.assertEqual(len(got), S.MAX)
        self.assertNotIn(S.IMMER, got)
        self.assertEqual(S.waehlen("Danke!", "plaudern", GUIDE), [])

    def test_what_it_costs_stays_small(self):
        # llama's own count for this text is about 0.26 tokens a character: 1,000 tokens at the very most
        teuer = sorted(S.alle(GUIDE), key=lambda n: -len(S.kurz(n, GUIDE)))[:S.MAX]
        self.assertLess(len(S.vorgabe(teuer, "skill_view", GUIDE)), 2600)

    def test_what_opens_a_skill(self):
        for tool, args, soll in (
                ("skill_view", {"name": "geraete-im-haus"}, "geraete-im-haus"),
                ("skill_view", {"name": "laib:geraete-im-haus"}, "geraete-im-haus"),
                ("Skill", {"skill": "fertig-pruefen"}, "fertig-pruefen"),
                ("Read", {"file_path": "/opt/werkstatt/guide/skills/fuehre-mich/SKILL.md"}, "fuehre-mich"),
                ("read_file", {"path": "/x/skills/laib/fuehre-mich/SKILL.md"}, "fuehre-mich"),
                ("Bash", {"command": "cat /opt/werkstatt/guide/skills/pruefung-bauen/SKILL.md"}, "pruefung-bauen"),
                ("skill_view", {"name": "werkstatt-fertig"}, None),   # field: asked for, never existed
                ("skill_view", {"name": "../../etc/passwd"}, None), ("Bash", {"command": "ls"}, None), ("Skill", None, None)):
            self.assertEqual(S.geoeffnet(tool, args, GUIDE), soll, (tool, args))


class Karte:
    def __init__(self, text):
        self.text = text

    def auftrag(self):
        return self.text


class SpurQwen(unittest.TestCase):
    def test_an_order_gets_its_skills_through_the_frame_into_the_soul(self):
        # Ablauf L-219
        frame, stand = arbeiter.skills_geben(S, R, Karte(LICHT), "", None, False)
        self.assertEqual(json.loads(frame)["skills"], ["geraete-im-haus"])
        self.assertEqual(stand, {"gegeben": [{"name": "schreib-fuer-menschen", "titel": "Schreiben für Menschen"},
                                             {"name": "geraete-im-haus", "titel": "Geräte im Haus finden"}], "geoeffnet": []})
        self.assertEqual(brett.rahmen_lesen(frame)["skills"], ["geraete-im-haus"])
        self.assertNotIn("skills", brett.rahmen_lesen(json.dumps({"skills": ["../x", 3, "A b"]})))

    def test_the_routings_kind_is_used_when_it_has_one(self):
        self.assertEqual(json.loads(arbeiter.skills_geben(S, R, Karte("Mach das bitte."), "", "recherche", False)[0])["skills"], ["fertig-pruefen"])
        self.assertEqual(arbeiter.skills_geben(S, R, Karte("Danke!"), "", "plaudern", False)[0], "")

    def test_a_model_tests_card_gets_them_only_when_its_frame_says_so(self):
        k = Karte("Ein Auftrag des Modelltests")
        self.assertEqual(arbeiter.skills_geben(S, R, k, '{"web": true}', "code", True)[0], '{"web": true}')
        frame, _ = arbeiter.skills_geben(S, R, k, json.dumps({"skills_nach_art": True, "auftrag": LICHT}), None, True)
        self.assertEqual(json.loads(frame)["skills"], ["geraete-im-haus"])

    def test_what_the_worker_opens_is_noted_once_in_the_run(self):
        with tempfile.TemporaryDirectory() as d:
            db, datei = os.path.join(d, "kanban.db"), os.path.join(d, "skills.json")
            con = sqlite3.connect(db)
            con.execute("CREATE TABLE task_runs (id INTEGER PRIMARY KEY, metadata TEXT, ended_at INTEGER)")
            con.execute("INSERT INTO task_runs VALUES (7, ?, NULL)", (json.dumps({"web": True}),))
            con.commit()
            _, stand = arbeiter.skills_geben(S, R, Karte(LICHT), "", None, False)
            Path(datei).write_text(json.dumps(stand))
            env = {"BRETT_SKILLS_DATEI": datei, "HERMES_KANBAN_DB": db, "HERMES_KANBAN_RUN_ID": "7"}
            for _ in range(2):
                kontext.skills_merken("skill_view", {"name": "laib:fuehre-mich"}, env)
            kontext.skills_merken("skill_view", {"name": "gibt-es-nicht"}, env)
            meta = json.loads(con.execute("SELECT metadata FROM task_runs").fetchone()[0])
            con.close()
            self.assertEqual(meta["skills"]["geoeffnet"], [{"name": "fuehre-mich", "titel": "Eine Frage nach der anderen"}])
            self.assertEqual((meta["web"], len(meta["skills"]["gegeben"])), (True, 2))
            self.assertEqual(S.lesen(datei), meta["skills"], "finish() writes it again over Hermes' complete")
            kontext.skills_merken("skill_view", {"name": "fuehre-mich"}, {})   # outside a worker: nothing


class SpurClaude(Board):
    def test_the_prompt_holds_them_the_run_says_them_and_a_resume_does_not_repeat_them(self):
        # Ablauf L-219
        self.card(body=LICHT)
        self.say({"ergebnis": "frage", "text": "Welches?", "tools": [["Skill", {"skill": "fuehre-mich"}], ["Bash", {"command": "ls"}]]},
                 {"ergebnis": "fertig", "text": "Fertig."})
        lane.tick(self.cfg)
        erster = self.claude_calls()[0]["prompt"]
        self.assertIn("### Geräte im Haus finden (geraete-im-haus)", erster)
        meta = self.runs()[0]["metadata"]["skills"]
        self.assertEqual([x["name"] for x in meta["gegeben"]],
                         ["schreib-fuer-menschen", "geraete-im-haus", "these-log-auswertung"])   # the card's title is „Weltraumspiel“
        self.assertEqual([x["titel"] for x in meta["geoeffnet"]], ["Eine Frage nach der anderen"])
        self.comment("t_1", "du", "Das linke")
        lane.tick(self.cfg)
        self.assertNotIn("### Geräte im Haus finden", self.claude_calls()[1]["prompt"])
        zwei = self.runs()[1]["metadata"]["skills"]
        self.assertEqual((zwei["gegeben"], zwei["geoeffnet"]), (meta["gegeben"], []))

    def test_a_model_test_card_runs_as_before(self):
        ws = self.dir / "modelltest" / "karten" / "a"
        ws.mkdir(parents=True)
        Path(str(ws) + ".rahmen.json").write_text('{"web": false}')
        self.card(body=LICHT, kind="dir", path=str(ws))
        lane.tick(self.cfg)
        self.assertNotIn("### Geräte im Haus finden", self.claude_calls()[0]["prompt"])
        self.assertEqual([x["name"] for x in self.runs()[0]["metadata"]["skills"]["gegeben"]], ["schreib-fuer-menschen"])


if __name__ == "__main__":
    unittest.main()

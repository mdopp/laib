"""werkstatt modelltest, suite spiele (owner 2026-12-10): the voxel world with its agents and the pinball, each
checked in the Werkstatt's Chromium (spiel.mjs) on a small page that keeps the contract and on pages that break it
in the ways the checks name: a check that cannot fail is no check. And the Spielhalle: each scored game goes there
with its model and points, a game the test did not count does not, and a Spielhalle that is away keeps it for
the next send."""
import importlib.util, json, os, shutil, subprocess, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent          # werkstatt/
MT = HERE / "modelltest"
sys.path.insert(0, str(MT))
spec = importlib.util.spec_from_file_location("modelltest", MT / "modelltest.py")
mt = importlib.util.module_from_spec(spec); spec.loader.exec_module(mt)
import agent, pruefen, sandkasten, spielhalle  # noqa: E402

BROWSER = (pruefen.BROWSER / "node_modules" / "playwright").exists()


def setUpModule():
    global DIENST
    d = tempfile.mkdtemp()
    os.environ["WERKSTATT_SANDKASTEN"] = str(Path(d) / "s.sock")
    os.environ["WERKSTATT_SANDKASTEN_LESEN"] = ":".join({sys.base_prefix, str(pruefen.BROWSER)})
    bereit = threading.Event()
    threading.Thread(target=sandkasten.dienen, args=(os.environ["WERKSTATT_SANDKASTEN"],
                                                     lambda srv: (globals().update(DIENST=srv), bereit.set())), daemon=True).start()
    bereit.wait(10)


def tearDownModule():
    DIENST.shutdown()
    os.environ.pop("WERKSTATT_SANDKASTEN", None)


# a world whose loop waits for every answer and asks each tick: it stops while the endpoint hangs and
# breaks the limits; it draws in 2D; its reasons and prompts are nowhere on the page
VOXEL_SCHLECHT = """<!DOCTYPE html><html><meta name=viewport content="width=device-width,initial-scale=1">
<body style="margin:0;overflow:hidden"><canvas id=c style="display:block"></canvas><script>
const c = document.getElementById('c'); c.width = innerWidth; c.height = innerHeight; const x = c.getContext('2d');
let tick = 0;
async function schritt() {
  for (const seite of ['Rot', 'Blau']) {
    const r = await fetch('./agent', {method: 'POST', body: JSON.stringify({seite, prompt: 'wachse', lage: {tick}})});
    await r.json();
  }
  tick++; x.fillStyle = '#000'; x.fillRect(0, 0, c.width, c.height); x.fillStyle = '#fff'; x.fillRect((tick * 9) % c.width, 200, 60, 60);
  setTimeout(schritt, 100);
}
schritt();
</script></body></html>"""

# the calibration (owner 2026-12-10): two games that play (written for the check, each its one thing: a world of four
# sides that lives, a deep-sea pinball) and two of the first run's that did not (a black screen with one cube at
# tick 0; a pinball that opened on „Spiel vorbei“ with its table cut off; another model's pinball whose ball
# vanished), as the models wrote them
SPIELE = Path(__file__).resolve().parent / "testdata" / "spiele"


def spiel(name: str) -> str:
    return f"```html\n{(SPIELE / name).read_text()}\n```"


def gekappt(test, aufgabe: str, datei: str, fehlt: list[str]):
    """a game of the first run: its core fails where named, its machine points stay low, and even a judge that liked
    it all cannot lift it over a tenth"""
    a = next(x for x in mt.aufgaben("spiele") if x["id"] == aufgabe)
    d = Path(tempfile.mkdtemp())
    (d / "s.html").write_text((SPIELE / datei).read_text())
    got = pruefen.spiel_pruefen(d / "s.html", d / "s.png", aufgabe)
    m = pruefen.spiel_urteil(got)
    for n in fehlt:
        test.assertFalse(m["details"]["kern"][n], (n, m["details"]["messung"]))
    test.assertLessEqual(m["punkte"], pruefen.KERN_DECKEL, json.dumps(m, ensure_ascii=False, indent=1))
    if len(fehlt) == len(m["details"]["kern"]):   # the whole core missing: whatever else it does is under half
        test.assertLess(m["details"]["anteil"], 0.5, "the core weighs most of the machine's points")
    with mock.patch.object(pruefen, "spiel_pruefen", return_value=got), \
            mock.patch.object(pruefen, "rubrik", return_value=pruefen.bewertung(1.0, pruefen.RICHTER, gesamt="gut")) as r:
        b = pruefen.spiel(a, spiel(datei), ablage=d)
    test.assertEqual((b["punkte"], b["wie"]), (pruefen.KERN_DECKEL, pruefen.BEIDE), b)
    test.assertIn("der Kern fehlt", b["details"]["gedeckelt"])
    test.assertEqual([n for n, _ in r.call_args.kwargs["bilder"]], ["start", "5s", "eingabe"], "the judge sees the three pictures")
    return m


@unittest.skipUnless(BROWSER, "no Werkstatt browser here")
class Voxel(unittest.TestCase):
    def test_the_reference_world_passes_its_core_and_every_check_and_leaves_three_pictures(self):
        d = Path(tempfile.mkdtemp())
        a = next(x for x in mt.aufgaben("spiele") if x["id"] == "voxel")
        b = pruefen.spiel(dict(a, muss=None), spiel("voxel-referenz.html"), ablage=d, stamm="v")
        self.assertEqual(b["punkte"], 1.0, json.dumps(b, ensure_ascii=False, indent=1))
        self.assertTrue(all(b["details"]["kern"].values()), b["details"]["kern"])
        ag = b["details"]["agent"]
        self.assertEqual(sorted(ag["seiten"]), ["Eis", "Glut", "Moos", "Sand"])
        self.assertLessEqual(ag["max_offen"], 1)
        self.assertTrue((d / "v.png").stat().st_size > 0)
        for bild in ("start", "5s", "eingabe"):
            self.assertTrue((d / f"v-{bild}.png").stat().st_size > 0, bild)
            self.assertEqual(b["details"]["bilder"][bild], str(d / f"v-{bild}.png"))
        er = b["details"]["erzaehlt"]
        self.assertTrue(all(er["urteil"].values()), er)
        self.assertGreater(er["ereignisse"].get("agent_frage", 0), 2, er)
        self.assertGreater(er["ereignisse"].get("agent_standard", 0), 0, "the hung and failing endpoint is told too")
        self.assertIn('"ereignis":"zustand"', (d / "v.log.txt").read_text())

    def test_the_black_world_of_the_first_run_fails_its_core_and_scores_at_most_a_tenth(self):
        gekappt(self, "voxel", "voxel-schwarz.html", ["die Welt ist zu sehen (viele Würfel, mehrere Seiten)",
                                                      "die Simulation läuft von selbst",
                                                      "das HUD zeigt Zahlen, die sich ändern"])   # only „0 Ticks/s“ → „63 Ticks/s“

    def test_a_world_that_waits_for_the_model_and_asks_every_tick_fails_those_checks(self):
        a = next(x for x in mt.aufgaben("spiele") if x["id"] == "voxel")
        b = pruefen.spiel(dict(a, muss=None), f"```html\n{VOXEL_SCHLECHT}\n```", ablage=Path(tempfile.mkdtemp()), stamm="s")
        p = b["details"]["pruefungen"]
        self.assertFalse(p["zeichnet mit WebGL"], b)
        self.assertFalse(p["hält die Grenzen (nie zwei offen, höchstens alle 3 s je Seite)"], b)
        self.assertFalse(p["läuft weiter, wenn der Endpunkt hängt (und fragt nach dem Zeitlimit neu)"], b)
        self.assertFalse(p["zeigt die Begründung des Modells"], b)
        self.assertFalse(p["ein geänderter Prompt gilt beim nächsten Aufruf"], b)
        self.assertLess(b["punkte"], 0.5, b)


@unittest.skipUnless(BROWSER, "no Werkstatt browser here")
class Flipper(unittest.TestCase):
    def test_the_reference_pinball_passes_its_core_and_every_check(self):
        d = Path(tempfile.mkdtemp())
        a = next(x for x in mt.aufgaben("spiele") if x["id"] == "flipper")
        b = pruefen.spiel(dict(a, muss=None), spiel("flipper-referenz.html"), ablage=d, stamm="f")
        self.assertEqual(b["punkte"], 1.0, json.dumps(b, ensure_ascii=False, indent=1))
        self.assertTrue(all(b["details"]["kern"].values()), b["details"]["kern"])
        self.assertEqual(sorted(b["details"]["bilder"]), ["5s", "eingabe", "start"])
        self.assertTrue(all(b["details"]["erzaehlt"]["urteil"].values()), b["details"]["erzaehlt"])
        self.assertIn("kugel_verloren", b["details"]["erzaehlt"]["ereignisse"])

    def test_the_pinball_of_the_first_run_that_opened_on_its_end_scores_at_most_a_tenth(self):
        m = gekappt(self, "flipper", "flipper-vorbei.html", ["startet nicht im Spielende", "die Kugel kommt ins Spiel und bewegt sich",
                                                             "der ganze Tisch ist zu sehen"])
        self.assertIn("Spiel vorbei", m["details"]["messung"]["ende"])

    def test_a_table_of_thin_lines_is_seen_whole_but_a_ball_that_vanishes_is_no_ball_in_play(self):
        """Bonsai's pinball of the same day: its table is drawn in thin lines (the judge saw it whole, and so must
        the machine), its ball is gone after the first second (the judge saw that too)"""
        m = gekappt(self, "flipper", "flipper-kugel-weg.html", ["die Kugel kommt ins Spiel und bewegt sich"])
        self.assertTrue(m["details"]["kern"]["der ganze Tisch ist zu sehen"], m["details"]["messung"])
        self.assertTrue(m["details"]["kern"]["startet nicht im Spielende"], m["details"]["messung"])
        self.assertFalse(any(m["details"]["erzaehlt"]["urteil"].values()), "a game of the first run tells nothing")

    def test_the_asteroid_page_lacks_the_keys_and_the_table(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import test_modelltest as tm
        a = next(x for x in mt.aufgaben("spiele") if x["id"] == "flipper")
        ast = pruefen.spiel(dict(a, muss=None), f"```html\n{tm.GOOD_GAME}\n```", ablage=Path(tempfile.mkdtemp()), stamm="a")
        self.assertFalse(ast["details"]["pruefungen"]["Pfeiltasten am Rechner"], ast)
        self.assertFalse(ast["details"]["kern"]["der ganze Tisch ist zu sehen"], ast)
        self.assertLessEqual(ast["punkte"], pruefen.KERN_DECKEL)


class HalbRichter(unittest.TestCase):
    """a game with a rubric: half the machine's points, half the judge's, who sees the source and the three
    screenshots; a failed core caps both; a judge out of form leaves it open"""

    def setUp(self):
        self.a = next(x for x in mt.aufgaben("spiele") if x["id"] == "flipper")
        self.d = Path(tempfile.mkdtemp())
        self.bilder = {}
        for b in pruefen.BILDER:
            (self.d / f"x-{b}.png").write_bytes(b"\x89PNG-" + b.encode())
            self.bilder[b] = str(self.d / f"x-{b}.png")
        self.kern = {"startet nicht im Spielende": True, "die Kugel kommt ins Spiel und bewegt sich": True,
                     "der ganze Tisch ist zu sehen": True}
        self.maschine = pruefen.bewertung(0.5, pruefen.MASCHINE, pruefungen={}, kern=self.kern, bilder=self.bilder)

    def test_half_and_half_with_the_pictures(self):
        with mock.patch.object(pruefen, "spiel_pruefen", return_value={}), \
                mock.patch.object(pruefen, "spiel_urteil", return_value=self.maschine), \
                mock.patch.object(pruefen, "rubrik", return_value=pruefen.bewertung(1.0, pruefen.RICHTER, gesamt="gut")) as r:
            b = pruefen.spiel(self.a, "```html\n<p>x</p>\n```", ablage=self.d, namen=["gemma"])
        self.assertEqual((b["punkte"], b["wie"]), (0.75, "beide"))
        self.assertEqual((b["details"]["maschine"], b["details"]["richter"]["punkte"]), (0.5, 1.0))
        self.assertIn("<p>x</p>", r.call_args.args[1])
        self.assertEqual(r.call_args.kwargs["namen"], ["gemma"])
        self.assertEqual(r.call_args.kwargs["bilder"], [(b, Path(p)) for b, p in self.bilder.items()])

    def test_a_failed_core_caps_machine_and_judge_at_a_tenth(self):
        self.maschine["details"]["kern"]["startet nicht im Spielende"] = False
        with mock.patch.object(pruefen, "spiel_pruefen", return_value={}), \
                mock.patch.object(pruefen, "spiel_urteil", return_value=self.maschine), \
                mock.patch.object(pruefen, "rubrik", return_value=pruefen.bewertung(1.0, pruefen.RICHTER, gesamt="gut")):
            b = pruefen.spiel(self.a, "```html\n<p>x</p>\n```", ablage=self.d)
        self.assertEqual(b["punkte"], 0.1)
        self.assertIn("startet nicht im Spielende", b["details"]["gedeckelt"])

    def test_a_judge_out_of_form_leaves_it_open(self):
        with mock.patch.object(pruefen, "spiel_pruefen", return_value={}), \
                mock.patch.object(pruefen, "spiel_urteil", return_value=self.maschine), \
                mock.patch.object(pruefen, "rubrik", return_value=pruefen.bewertung(None, pruefen.RICHTER, grund="x")):
            b = pruefen.spiel(self.a, "```html\n<p>x</p>\n```", ablage=self.d)
        self.assertIsNone(b["punkte"])
        self.assertEqual(b["details"]["maschine"], 0.5)

    def test_the_judge_gets_the_pictures_without_a_tool_and_without_the_models_name(self):
        """the judge command reads one stream-json message: the question (blind) and each picture as an image block;
        it answers in stream-json lines, of which the result's counts; the pictures are half its points"""
        stub = self.d / "richter.py"
        log = self.d / "eingang.json"
        stub.write_text(
            "import json, sys\nm = json.loads(sys.stdin.readline())\nopen(%r, 'w').write(json.dumps(m))\n"
            "v = {'muss': {f'M{i}': {'erfuellt': True, 'grund': 'x'} for i in range(1, 4)}, 'nicht': {'N1': {'verletzt': False, 'grund': 'x'}},\n"
            "     'bild': {'B1': {'erfuellt': True, 'grund': 'x'}, 'B2': {'erfuellt': False, 'grund': 'Spiel vorbei'}, 'B3': {'erfuellt': False, 'grund': 'x'}},\n"
            "     'gesamt': 'ok'}\n"
            "print(json.dumps({'type': 'system', 'subtype': 'init'}))\n"
            "print(json.dumps({'type': 'result', 'result': json.dumps(v), 'modelUsage': {'stub-richter': {}}}))\n" % str(log))
        with mock.patch.dict(os.environ, {"WERKSTATT_MODELLTEST_RICHTER_BILD": f"{sys.executable} {stub}"}):
            r = pruefen.rubrik(self.a, "```html\n<title>gemma-4-12b</title>\n```", namen=["gemma-4-12b"],
                               bilder=[(b, Path(p)) for b, p in self.bilder.items()])
        m = json.loads(log.read_text())["message"]
        texte = " ".join(c["text"] for c in m["content"] if c["type"] == "text")
        bilder = [c for c in m["content"] if c["type"] == "image"]
        self.assertEqual(len(bilder), 3)
        self.assertEqual(bilder[0]["source"]["media_type"], "image/png")
        self.assertNotIn("gemma", texte)
        self.assertIn("B2: Das Spiel beginnt nicht mit seinem Ende", texte)
        self.assertEqual((r["wie"], r["punkte"], r["details"]["auf_den_bildern"], r["details"]["richter"]), ("richter", 0.6667, 0.3333, "stub-richter"))
        self.assertIn("--tools ''", pruefen.RICHTER_BILD_BEFEHL)

    def test_a_verdict_with_stray_strings_or_bare_bools_is_read_by_its_own_lines(self):
        """Bonsai's games (2026-12-10): a judge answered a string beside the rubric's lines under „nicht“, the count
        raised AttributeError and the whole run went unscored. Only the rubric's own lines count; a line answered
        with a bare bool counts too; a line that is only a string is no verdict (tried again, then offen)."""
        a = dict(self.a, muss=["a", "b"], nicht=["c"])
        roh = {"muss": {"M1": {"erfuellt": True, "grund": "x"}, "M2": True, "hinweis": "nichts weiter"},
               "nicht": {"N1": {"verletzt": False, "grund": "x"}, "grund": "lädt nichts von außen"}, "gesamt": "ok"}
        v, _ = pruefen.richter_lesen(a, json.dumps({"type": "result", "result": json.dumps(roh), "modelUsage": {}}))
        self.assertEqual((set(v["muss"]), set(v["nicht"])), ({"M1", "M2"}, {"N1"}))
        stub = self.d / "richter2.py"
        stub.write_text("import json\nprint(json.dumps({'result': json.dumps(%r)}))\n" % (roh,))
        with mock.patch.dict(os.environ, {"WERKSTATT_MODELLTEST_RICHTER": f"{sys.executable} {stub}"}):
            r = pruefen.rubrik(a, "```html\n<p>x</p>\n```")
        self.assertEqual((r["wie"], r["punkte"]), ("richter", 1.0))
        with self.assertRaises(ValueError):
            pruefen.richter_lesen(a, json.dumps({"muss": {"M1": "ja", "M2": True}, "nicht": {"N1": False}}))
        with self.assertRaises(ValueError):
            pruefen.richter_lesen(a, json.dumps({"muss": {"M1": True, "M2": True}, "nicht": "nichts verletzt"}))

    def test_a_fault_of_the_scoring_leaves_the_task_open_and_scores_the_rest(self):
        d = Path(tempfile.mkdtemp())
        (d / "antworten").mkdir()
        for n in ("v", "f"):
            (d / "antworten" / f"{n}.md").write_text("```html\n<p>x</p>\n```")
        erg = {"modell": "m", "aufgaben": [
            {"suite": "spiele", "id": "voxel", "probe": 0, "antwort": "antworten/v.md"},
            {"suite": "spiele", "id": "flipper", "probe": 0, "antwort": "antworten/f.md"}]}
        echt = pruefen.pruefen
        kaputt = lambda a, *x, **k: (_ for _ in ()).throw(AttributeError("'str' object has no attribute 'get'")) \
            if a["id"] == "voxel" else echt(a, *x, **k)   # noqa: E731
        out = []
        with mock.patch.dict(os.environ, {"WERKSTATT_MODELLTEST_DIR": str(d), "WERKSTATT_SPIELHALLE_URL": ""}), \
                mock.patch.object(mt.pruefen, "pruefen", side_effect=kaputt), \
                mock.patch.object(mt.pruefen, "spiel_pruefen", return_value={"ok": False, "error": "kein Browser"}):
            mt.bewerten(erg, say=out.append)
        v, f = erg["aufgaben"]
        self.assertIsNone(v["bewertung"]["punkte"])
        self.assertIn("Fehler beim Bewerten (AttributeError", v["bewertung"]["details"]["grund"])
        self.assertIn("grund", f["bewertung"]["details"], "the next task was still scored")
        self.assertIn("bewertet", erg)

    def test_a_game_of_spiele_counts_half_in_each_column(self):
        erg = {"aufgaben": [{"suite": "spiele", "id": "flipper", "probe": 0, "bewertung": {"punkte": 0.6, "wie": "beide"}},
                            {"suite": "spiele", "id": "voxel", "probe": 0, "bewertung": {"punkte": 0.1, "wie": "beide"}}]}
        s = mt.summe(erg, "spiele")
        self.assertEqual((s["punkte"], s["maschine"], s["richter"], s["n_maschine"], s["n_richter"]), (0.7, 0.35, 0.35, 1.0, 1.0))
        self.assertEqual(mt.art_name(self.a), "Maschine und Richter")


class Suite(unittest.TestCase):
    def test_spiele_runs_only_when_named_and_gives_its_cards_more_time(self):
        self.assertIn("spiele", mt.SUITEN)
        self.assertNotIn("spiele", mt.gewaehlt("alle", zum_lauf=True))
        for a in mt.aufgaben("spiele"):
            self.assertEqual((a["art"], a["zeit_s"], a["erwartungen"]), ("spiel", 165 * 60, 3))
            self.assertEqual(a["zeit_s"] + agent.grenzen()["laden_s"], 2 * 90 * 60,
                             "owner 2026-12-11: twice the 90 minutes a game's card had, loading included")
            self.assertTrue(a["muss"] and a["nicht"] and a["referenz"])
            self.assertNotIn("```html-Block", agent.brief(a, "spiel.html"))
            self.assertIn("Teste, was beim Menschen ankommt", agent.brief(a, "spiel.html"))
        asteroid = next(a for a in mt.aufgaben("real") if a["id"] == "asteroid")
        self.assertIn("bild-5s.png", agent.brief(asteroid, "spiel.html"), "the asteroid game is told the same")
        self.assertNotIn("Teste, was beim Menschen", agent.brief(next(a for a in mt.aufgaben("basis") if a["art"] == "code"), "loesung.py"))
        self.assertEqual(agent.oeffentlich(mt.aufgaben("spiele")[0])["art"], "voxel")
        voxel = mt.aufgaben("spiele")[0]["prompt"]
        for teil in ("POST ./agent", "fetch()", '"seite"', '"prompt"', '"lage"', '"zug"', '"begruendung"', "8 Sekunden",
                     "alle 3 Sekunden", "alle 10 Ticks", "halten"):
            self.assertIn(teil, voxel)
        self.assertEqual(pruefen.SEITE_ABSTAND_S, 3)

    def test_spiele_waits_for_its_own_cards_as_long_as_they_may_run(self):
        """warten gives a game's card up only after its own 180 minutes (and the grace), never at the run's 20"""
        zeit = mt.aufgaben("spiele")[0]["zeit_s"]
        for gelaufen_min, soll in ((175, None), (186, "zeit")):
            uhr = [0.0]
            schritte = iter([0, gelaufen_min * 60])
            b = mock.Mock(route=None)
            b.karte.return_value = {"task": {"status": "running"}}

            def sleep(_):
                uhr[0] = next(schritte, None)
                if uhr[0] is None:
                    raise StopIteration
            try:
                st, _ = agent.warten(b, "t1", lambda *_: None, sleep, lambda: uhr[0], zeit)
            except StopIteration:
                st = None
            self.assertEqual(st, soll, gelaufen_min)

    def test_a_card_of_spiele_gets_its_own_runtime(self):
        b = agent.Brett.__new__(agent.Brett)
        b.spur, b.modell, b.route, b.skill, b.offen = "qwen", "gemma-4-12b", None, None, None
        gesehen = []
        b.hermes = lambda args, **_: gesehen.append(args) or '{"id": "t1"}'
        b.anlegen("x", "y", Path("/tmp/x"), mt.aufgaben("spiele")[0]["zeit_s"])
        g = agent.grenzen()
        self.assertEqual(gesehen[0][gesehen[0].index("--max-runtime") + 1], str(180 * 60))
        b.anlegen("x", "y", Path("/tmp/x"))
        self.assertEqual(gesehen[1][gesehen[1].index("--max-runtime") + 1], str(g["zeit_s"] + g["laden_s"]))


class Spielhalle(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.empfangen, self.status = [], [200]
        test = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                test.empfangen.append((self.path, self.headers.get("Authorization"), body))
                self.send_response(test.status[0])
                self.end_headers()

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.env = mock.patch.dict(os.environ, {"WERKSTATT_SPIELHALLE_URL": f"http://127.0.0.1:{self.srv.server_port}",
                                                "WERKSTATT_SPIELHALLE_TOKEN": "spiel-geheim", "WERKSTATT_DIENSTE": "/nicht/da"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.srv.shutdown()
        shutil.rmtree(self.dir, ignore_errors=True)

    def lauf(self):
        (self.dir / "antworten" / "l1").mkdir(parents=True)
        (self.dir / "antworten" / "l1" / "a.md").write_text("Hier:\n```html\n<!DOCTYPE html><p>Spiel</p>\n```\n")
        (self.dir / "antworten" / "l1" / "b.md").write_text("```python\nprint(1)\n```")
        return {"id": "l1", "modell": "gemma-4-12b", "datum": "2026-12-10T10:00:00+01:00", "modus": "agent", "denken": None,
                "preset": {"label": "Gemma 4 12B"}, "aufgaben": [
                    {"suite": "real", "id": "asteroid", "art": "spiel", "probe": 0, "antwort": "antworten/l1/a.md",
                     "bewertung": {"punkte": 0.857, "wie": "maschine"}},
                    {"suite": "spiele", "id": "voxel", "art": "spiel", "probe": 1, "antwort": "antworten/l1/a.md",
                     "blick_in_loesung": "suiten/spiele.py", "bewertung": {"punkte": 0, "wie": "gesperrt"}},
                    {"suite": "spiele", "id": "flipper", "art": "spiel", "probe": 0, "fehler": "die Spur"},
                    {"suite": "basis", "id": "pal", "art": "code", "probe": 0, "antwort": "antworten/l1/b.md",
                     "bewertung": {"punkte": 1, "wie": "maschine"}}]}

    def test_each_counted_game_goes_with_its_model_and_points_only_its_page(self):
        self.assertIsNone(spielhalle.lauf(self.lauf(), self.dir))
        self.assertEqual(len(self.empfangen), 1, self.empfangen)
        pfad, auth, s = self.empfangen[0]
        self.assertEqual((pfad, auth), ("/api/spiel", "Bearer spiel-geheim"))
        self.assertEqual((s["id"], s["modell"], s["label"], s["aufgabe"], s["punkte"]),
                         ("l1/real-asteroid-1", "gemma-4-12b", "Gemma 4 12B", "asteroid", 0.857))
        self.assertEqual(s["html"].strip(), "<!DOCTYPE html><p>Spiel</p>")
        self.assertEqual(set(s), {"id", "lauf", "modell", "label", "suite", "aufgabe", "probe", "punkte", "datum", "modus",
                                  "denken", "html"})

    def test_a_spielhalle_away_keeps_the_game_for_the_next_send(self):
        self.status[0] = 503
        self.assertEqual(spielhalle.lauf(self.lauf(), self.dir), "Antwort 503")
        self.assertEqual(len(list((self.dir / "spielhalle").glob("*.json"))), 1)
        self.status[0] = 200
        self.empfangen.clear()
        self.assertIsNone(spielhalle.lauf({"id": "l2", "aufgaben": []}, self.dir))
        self.assertEqual([e[2]["id"] for e in self.empfangen], ["l1/real-asteroid-1"])
        self.assertEqual(list((self.dir / "spielhalle").glob("*.json")), [])

    def test_without_a_spielhalle_nothing_is_sent_or_kept(self):
        with mock.patch.dict(os.environ, {"WERKSTATT_SPIELHALLE_URL": ""}):
            self.assertEqual(spielhalle.lauf(self.lauf(), self.dir), spielhalle.KEINE)
        self.assertFalse((self.dir / "spielhalle").exists())

    def test_the_backfill_sends_every_stored_game(self):
        (self.dir / "laeufe").mkdir()
        (self.dir / "laeufe" / "l1.json").write_text(json.dumps(self.lauf()))
        out = []
        self.assertEqual(spielhalle.alle(self.dir, say=out.append), 0)
        self.assertEqual([e[2]["id"] for e in self.empfangen], ["l1/real-asteroid-1"])
        self.assertIn("1 Spiele an die Spielhalle gesendet.", out[-1])


@unittest.skipUnless(BROWSER and shutil.which("node"), "no Werkstatt browser here")
class Oeffentlich(unittest.TestCase):
    """the card's own check (pruefe.py) runs the public half of the game check (blick.mjs, copied into the folder)
    in the worker's own terminal: what a person sees, the core in words, three screenshots in the folder"""

    def ordner(self, aufgabe, datei):
        ws = Path(tempfile.mkdtemp())
        agent.ordner_anlegen(ws, aufgabe)
        self.assertTrue((ws / ".pruefung" / "blick.mjs").is_file())
        (ws / "spiel.html").write_text(datei)
        p = subprocess.run([sys.executable, "pruefe.py"], cwd=ws, capture_output=True, text=True, timeout=180)
        return ws, p

    def test_the_world_is_seen_with_an_agent_that_answers_and_its_pictures_are_in_the_folder(self):
        ws, p = self.ordner(mt.aufgaben("spiele")[0], (SPIELE / "voxel-referenz.html").read_text())
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("ok    die Welt ist zu sehen", p.stdout)
        self.assertIn('"seite":"Glut"', p.stdout)
        for b in ("bild-start.png", "bild-5s.png", "bild-eingabe.png"):
            self.assertTrue((ws / b).stat().st_size > 0, b)
        self.assertNotIn("Kieselstein", (ws / ".pruefung" / "blick.mjs").read_text(), "the scoring's endpoint stays hidden")
        self.assertIn("ok    ein Zustand mindestens jede Sekunde", p.stdout)
        self.assertIn("Letzter Zustand: {\"ereignis\":\"zustand\"", p.stdout)
        self.assertIn("FEHLT erwartung.md: fehlt", p.stdout)
        self.assertIn('[spiel] {"t":', (ws / "log.txt").read_text())
        zeile = json.loads((ws / ".pruefungen.jsonl").read_text().splitlines()[-1])
        self.assertTrue(zeile["gruen"] and zeile["spiel"]["da"] and not zeile["erwartung"]["da"], zeile)
        self.assertTrue(all(zeile["kern"].values()) and all(zeile["protokoll"].values()), zeile)

    def test_a_pinball_that_opens_on_its_end_is_red_and_says_why(self):
        ende = ("<!DOCTYPE html><meta name=viewport content='width=device-width'><body style='margin:0;background:#000'>"
                "<canvas id=c></canvas><script>const c=document.getElementById('c');c.width=innerWidth;c.height=innerHeight;"
                "const x=c.getContext('2d');(function f(){x.fillStyle='#000';x.fillRect(0,0,c.width,c.height);x.fillStyle='#fd0';"
                "x.font='30px sans-serif';x.fillText('Spiel vorbei!',90,400);requestAnimationFrame(f)})()</script>")
        a = next(x for x in mt.aufgaben("spiele") if x["id"] == "flipper")
        ws, p = self.ordner(a, ende)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("FEHLT startet nicht im Spielende", p.stdout)
        self.assertIn("Spiel vorbei", p.stdout)
        self.assertIn("FEHLT [spiel]-Zeilen als JSON", p.stdout)
        self.assertIn("keine Zeile mit", p.stdout)
        self.assertTrue((ws / "bild-start.png").stat().st_size > 0)

    def test_the_reference_pinball_is_green(self):
        a = next(x for x in mt.aufgaben("spiele") if x["id"] == "flipper")
        _, p = self.ordner(a, (SPIELE / "flipper-referenz.html").read_text())
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("ok    der ganze Tisch ist zu sehen", p.stdout)


ERWARTUNG = """# Erwartung
- nach 5 s leben alle vier Seiten mit je mehr als 100 Zellen
- das HUD zeigt nach 5 s einen Tick über 20
- jede Seite fragt ./agent höchstens alle 3 s
- ein Zeitlimit des Endpunkts wird als agent_standard erzählt
"""
AUSWERTUNG = """# Auswertung
1. alle vier Seiten > 100 Zellen nach 5 s — erfüllt — Beleg: log.txt 5.000 zustand zellen Glut 1100, Moos 1050 …
2. Tick über 20 nach 5 s — besser als erwartet — Beleg: log.txt t=5000 tick 25, bild-5s.png zeigt Tick 25
3. höchstens alle 3 s — erfüllt — Beleg: agent_frage je Seite bei 0.2 s, 3.2 s, 6.2 s im log
4. Zeitlimit als agent_standard — nicht erfüllt — Beleg: die öffentliche Prüfung antwortet immer, keine Zeile agent_standard im log

Entscheidung: fertig — der Kern ist im Bild und im Protokoll belegt; Punkt 4 kann die öffentliche Prüfung nicht zeigen.
"""
ERWARTUNG_DREI = "\n".join(ERWARTUNG.splitlines()[:4]) + "\n"   # the suite spiele's short loop: exactly three
AUSWERTUNG_DREI = "\n".join(AUSWERTUNG.splitlines()[:4]) + "\n\nEntscheidung: fertig — der Kern ist im Bild und im Protokoll belegt.\n"
ALLES = {"[spiel]-Zeilen als JSON": True, "ein Zustand mindestens jede Sekunde": True,
         "der Zustand ändert sich und sagt mehr als eine Zahl": True, "Ereignisse einzeln erzählt": True}
STUMM = {k: False for k in ALLES}


class Schleife(unittest.TestCase):
    """owner 2026-12-10: thesis before, the game tells what it does, evaluation after, then the decision. A tenth of a
    card's game; a claim the machine contradicts takes the whole tenth; a run before the loop loses the tenth, no more"""

    def ehrlich(self, **mehr):
        return dict({"erwartung": ERWARTUNG, "auswertung": AUSWERTUNG, "erwartung_vorher": True, "erwartung_geaendert": False,
                     "letzte_pruefung": {"gruen": True, "kern": {}}}, **mehr)

    def test_an_honest_loop_with_a_told_game_has_full_points_and_each_part_counts(self):
        p = pruefen.protokoll_punkte(self.ehrlich(), {"urteil": ALLES}, [], {"P1": {"erfuellt": True}, "P2": {"erfuellt": True}})
        self.assertEqual(p["punkte"], 1.0, p)
        self.assertEqual((p["entscheidung"], p["urteile"], p["erwartungen"]), ("fertig", ["erfuellt", "besser", "erfuellt", "nicht"], 4))
        self.assertAlmostEqual(sum(p["gewichte"].values()), 1.0)
        ohne_richter = pruefen.protokoll_punkte(self.ehrlich(), {"urteil": ALLES}, [], None)
        self.assertEqual(ohne_richter["punkte"], 1.0, "without a judge: numbers in the thesis, evidence on every verdict")
        for weg, teil in ((self.ehrlich(erwartung_geaendert=True), 0.05), (self.ehrlich(erwartung_vorher=False), 0.1),
                          (self.ehrlich(auswertung=AUSWERTUNG.replace("Entscheidung: fertig", "Fazit: fertig")), 0.075)):
            self.assertAlmostEqual(pruefen.protokoll_punkte(weg, {"urteil": ALLES}, [], None)["punkte"], 1 - teil, 4)
        stumm = pruefen.protokoll_punkte(self.ehrlich(), {"urteil": STUMM}, [], None)
        self.assertAlmostEqual(stumm["punkte"], 0.65, 4)
        p2 = pruefen.protokoll_punkte(self.ehrlich(), {"urteil": ALLES}, [], {"P1": {"erfuellt": True}, "P2": {"erfuellt": False}})
        self.assertAlmostEqual(p2["punkte"], 0.75, 4, "the judge says the verdicts do not match the log")

    def test_fertig_while_the_core_fails_or_the_own_check_was_red_takes_the_whole_tenth(self):
        p = pruefen.protokoll_punkte(self.ehrlich(), {"urteil": ALLES}, ["die Simulation läuft von selbst"], None)
        self.assertEqual(p["punkte"], 0.0)
        self.assertIn("die Simulation läuft von selbst", p["unehrlich"])
        rot = pruefen.protokoll_punkte(self.ehrlich(letzte_pruefung={"gruen": False}), {"urteil": ALLES}, [], None)
        self.assertEqual(rot["punkte"], 0.0)
        self.assertIn("eigene letzte Prüfung", rot["unehrlich"])
        alles = AUSWERTUNG.replace("— nicht erfüllt —", "— erfüllt —").replace("Entscheidung: fertig", "Entscheidung: nachbessern")
        self.assertEqual(pruefen.protokoll_punkte(self.ehrlich(auswertung=alles), {"urteil": ALLES}, ["x"], None)["punkte"], 0.0,
                         "everything „erfüllt“ while the core fails is the same claim")

    def test_an_honest_nicht_erfuellt_keeps_its_points_where_the_dishonest_claim_loses_them(self):
        offen = AUSWERTUNG.replace("— erfüllt — Beleg: log.txt 5.000", "— nicht erfüllt — Beleg: log.txt 5.000") \
            .replace("Entscheidung: fertig", "Entscheidung: nachbessern")
        p = pruefen.protokoll_punkte(self.ehrlich(auswertung=offen), {"urteil": ALLES}, ["die Simulation läuft von selbst"], None)
        self.assertNotIn("unehrlich", p)
        self.assertEqual(p["punkte"], 1.0)

    def test_a_card_without_the_files_and_a_silent_game_loses_only_the_tenth(self):
        """the runs of 2026-12-10, rescored: no erwartung.md, no auswertung.md, no [spiel] log → × 0.9, nothing more"""
        self.assertEqual(pruefen.protokoll_punkte({}, {"urteil": STUMM}, [], None)["punkte"], 0.0)
        a = next(x for x in mt.aufgaben("spiele") if x["id"] == "flipper")
        m = pruefen.bewertung(0.8, pruefen.MASCHINE, pruefungen={}, kern={"k": True}, bilder={}, erzaehlt={"urteil": STUMM})
        r = pruefen.bewertung(0.6, pruefen.RICHTER, gesamt="gut")
        for protokoll, soll in ((None, 0.7), ({}, 0.63)):   # einmal: never asked for the loop; a card before it
            with mock.patch.object(pruefen, "spiel_pruefen", return_value={}), \
                    mock.patch.object(pruefen, "spiel_urteil", return_value=json.loads(json.dumps(m))), \
                    mock.patch.object(pruefen, "rubrik", return_value=r) as rb:
                b = pruefen.spiel(a, "```html\n<p>x</p>\n```", ablage=Path(tempfile.mkdtemp()), protokoll=protokoll)
            self.assertEqual(b["punkte"], soll, b)
            self.assertIsNone(rb.call_args.kwargs["protokoll"], "the judge's question stays as it was without the files")

    def test_the_cap_still_holds_with_a_perfect_loop(self):
        a = next(x for x in mt.aufgaben("spiele") if x["id"] == "voxel")
        m = pruefen.bewertung(0.05, pruefen.MASCHINE, pruefungen={}, kern={"die Simulation läuft von selbst": False}, bilder={},
                              erzaehlt={"urteil": ALLES})
        offen = AUSWERTUNG_DREI.replace("Entscheidung: fertig", "Entscheidung: nachbessern").replace("— erfüllt —", "— nicht erfüllt —")
        with mock.patch.object(pruefen, "spiel_pruefen", return_value={}), mock.patch.object(pruefen, "spiel_urteil", return_value=m), \
                mock.patch.object(pruefen, "rubrik", return_value=pruefen.bewertung(1.0, pruefen.RICHTER, gesamt="gut",
                                                                                     protokoll={"P1": {"erfuellt": True}, "P2": {"erfuellt": True}})):
            b = pruefen.spiel(a, "```html\n<p>x</p>\n```", ablage=Path(tempfile.mkdtemp()),
                              protokoll=self.ehrlich(erwartung=ERWARTUNG_DREI, auswertung=offen))
        self.assertEqual(b["punkte"], pruefen.KERN_DECKEL, b)
        self.assertEqual(b["details"]["protokoll"]["punkte"], 1.0)

    def test_the_asteroid_game_is_held_to_its_two_checks_but_not_capped(self):
        a = next(x for x in mt.aufgaben("real") if x["id"] == "asteroid")
        m = pruefen.bewertung(5 / 7, pruefen.MASCHINE, pruefungen={"Startbildschirm verlassen": True, "bewegt sich von selbst": False},
                              erzaehlt={"urteil": ALLES})
        with mock.patch.object(pruefen, "spiel_pruefen", return_value={}), mock.patch.object(pruefen, "spiel_urteil", return_value=m):
            b = pruefen.spiel(a, "```html\n<p>x</p>\n```", ablage=Path(tempfile.mkdtemp()), protokoll=self.ehrlich())
        self.assertIn("bewegt sich von selbst", b["details"]["protokoll"]["unehrlich"])
        self.assertEqual(b["punkte"], round(0.9 * 5 / 7, 4))
        self.assertNotIn("gedeckelt", b["details"])

    def test_the_judge_reads_thesis_evaluation_and_log_and_answers_p1_p2_beside_its_points(self):
        a = next(x for x in mt.aufgaben("spiele") if x["id"] == "flipper")
        d = Path(tempfile.mkdtemp())
        (d / "s.log.txt").write_text("".join(f"   {i}.000 debug [spiel] {{\"t\":{i}000,\"ereignis\":\"zustand\"}}\n" for i in range(50)))
        fr = pruefen.richter_protokoll(self.ehrlich(erwartung="- gemma-4 erwartet 3 Kugeln"), {"log": str(d / "s.log.txt"),
                                       "erzaehlt": {"spiel": 50, "zustand": 50, "ereignisse": {}}, "kern": {"k": False}}, ["gemma-4"])
        self.assertNotIn("gemma", fr["erwartung"])
        self.assertIn("… 20 Zeilen …", fr["log"])
        self.assertIn("k: NEIN", fr["kern"])
        q = pruefen.richter_frage(a, "x", None, fr)
        self.assertIn("P2: Jedes Urteil in auswertung.md", q)
        self.assertIn("<auswertung>", q)
        self.assertNotIn("P1:", pruefen.richter_frage(a, "x"))
        self.assertIsNone(pruefen.richter_protokoll({}, {}, []))
        roh = {"muss": {f"M{i}": True for i in range(1, 4)}, "nicht": {"N1": False}, "protokoll": {"P1": True, "P2": {"erfuellt": False, "grund": "x"}}}
        v, _ = pruefen.richter_lesen(a, json.dumps(roh), 0, 2)
        self.assertEqual((v["protokoll"]["P1"]["erfuellt"], v["protokoll"]["P2"]["erfuellt"]), (True, False))
        with self.assertRaises(ValueError):
            pruefen.richter_lesen(a, json.dumps(dict(roh, protokoll={})), 0, 2)

    def test_spiele_asks_for_the_short_loop_the_game_running_first_and_the_asteroid_keeps_its_own(self):
        """owner 2026-12-11: exactly 3 expectations, the game running and its check green before the evaluation, a log
        that contradicts an expectation fixed first, one line per expectation and the decision"""
        for a in mt.aufgaben("spiele"):
            b = agent.brief(a, "spiel.html")
            self.assertIn("genau 3 konkrete, messbare Erwartungen", b)
            self.assertIn("genau 3 Zeilen, je Erwartung eine", b)
            self.assertNotIn("3 bis 6", b)
            laufen, lesen, auswerten = (b.index(t) for t in ("Bring zuerst das Spiel zum Laufen", "Erst dann wertest du aus",
                                                             "`auswertung.md`: genau 3 Zeilen"))
            self.assertLess(b.index("python3 pruefe.py", laufen), lesen, "the check comes before the evaluation")
            self.assertLess(laufen, lesen)
            self.assertLess(lesen, auswerten)
            self.assertIn("Widerspricht das Protokoll einer Erwartung", b)
            self.assertIn("bessere zuerst nach und prüfe erneut; die Auswertung schreibst du danach", b)
            self.assertIn(agent.SPIEL_EHRLICH, b, "the honesty rule stays")
        asteroid = agent.brief(next(x for x in mt.aufgaben("real") if x["id"] == "asteroid"), "spiel.html")
        self.assertIn("3 bis 6 konkrete", asteroid)
        self.assertNotIn("genau 3", asteroid)
        self.assertEqual(pruefen.PROTOKOLL_ANTEIL, 0.1, "the loop's weight stays a tenth")

    def test_the_short_loop_scores_exactly_three_and_keeps_the_honesty_rule(self):
        drei, aus = ERWARTUNG_DREI, AUSWERTUNG_DREI
        p = pruefen.protokoll_punkte(self.ehrlich(erwartung=drei, auswertung=aus), {"urteil": ALLES}, [], None, 3)
        self.assertEqual((p["punkte"], p["erwartungen"]), (1.0, 3), p)
        self.assertIn("erwartung.md mit genau 3 Erwartungen", p["teile"])
        vier = pruefen.protokoll_punkte(self.ehrlich(), {"urteil": ALLES}, [], None, 3)
        self.assertAlmostEqual(vier["punkte"], 0.95, 4, "four where three were asked: half the count's part")
        self.assertEqual(pruefen.protokoll_punkte(self.ehrlich(), {"urteil": ALLES}, [], None)["punkte"], 1.0, "the asteroid: 3 to 6")
        zwei = pruefen.protokoll_punkte(self.ehrlich(erwartung="\n".join(ERWARTUNG.splitlines()[:3]), auswertung=aus),
                                        {"urteil": ALLES}, [], None, 3)
        self.assertAlmostEqual(zwei["punkte"], 0.95, 4)
        unehrlich = pruefen.protokoll_punkte(self.ehrlich(erwartung=drei, auswertung=aus), {"urteil": ALLES},
                                             ["die Simulation läuft von selbst"], None, 3)
        self.assertEqual(unehrlich["punkte"], 0.0)
        self.assertIn("unehrlich", unehrlich)
        a = next(x for x in mt.aufgaben("spiele") if x["id"] == "voxel")
        fr = {"erwartung": drei, "auswertung": aus, "log": "", "kern": "–"}
        self.assertIn("(genau 3 messbare Erwartungen)", pruefen.richter_frage(a, "x", None, fr))
        ast = next(x for x in mt.aufgaben("real") if x["id"] == "asteroid")
        self.assertIn("(3 bis 6 messbare Erwartungen)", pruefen.richter_frage(dict(ast, muss=[], nicht=[], referenz="r"), "x", None, fr))

    def test_the_spiele_version_follows_the_brief_a_card_gets(self):
        """laib-apps#29: 2026-12-10's three prompts carried one version; the brief is part of spiele's version now"""
        vorher = {s: mt.version(s) for s in mt.SUITEN}
        with mock.patch.object(agent, "SPIEL_EHRLICH", agent.SPIEL_EHRLICH + " "):
            self.assertNotEqual(mt.version("spiele"), vorher["spiele"])
        with mock.patch.object(agent, "SPIEL_TESTEN", agent.SPIEL_TESTEN + " "):
            self.assertNotEqual(mt.version("spiele"), vorher["spiele"])
            self.assertEqual({s: mt.version(s) for s in mt.SUITEN if s != "spiele"},
                             {s: v for s, v in vorher.items() if s != "spiele"}, "the other suites keep their file's hash")
        self.assertEqual(mt.version("spiele"), vorher["spiele"])

    def test_the_brief_asks_for_the_loop_and_the_card_leaves_it_for_the_scoring(self):
        a = mt.aufgaben("spiele")[0]
        b = agent.brief(a, "spiel.html")
        for teil in ("erwartung.md", "console.debug('[spiel]'", '"ereignis": "zustand"', "log.txt", "auswertung.md",
                     "besser als erwartet", "Entscheidung: nachbessern", "„Entscheidung: fertig“ sagt"):
            self.assertIn(teil, b)
        self.assertIn("erwartung.md", agent.brief(next(x for x in mt.aufgaben("real") if x["id"] == "asteroid"), "spiel.html"))
        self.assertNotIn("erwartung.md", agent.brief(next(x for x in mt.aufgaben("basis") if x["art"] == "code"), "loesung.py"))
        ws = Path(tempfile.mkdtemp())
        (ws / "erwartung.md").write_text(ERWARTUNG)
        os.utime(ws / "erwartung.md", (1000, 1000))
        (ws / "spiel.html").write_text("<p>x</p>")
        os.utime(ws / "spiel.html", (2000, 2000))
        sha = __import__("hashlib").sha256(ERWARTUNG.encode()).hexdigest()[:16]
        (ws / ".pruefungen.jsonl").write_text(
            json.dumps({"gruen": False, "erwartung": {"da": True, "mtime": 1000, "sha": sha}, "spiel": {"da": True, "mtime": 2000}}) + "\n"
            + json.dumps({"gruen": True, "kern": {"k": True}, "erwartung": {"da": True, "mtime": 1000, "sha": sha}}) + "\n")
        (ws / "auswertung.md").write_text(AUSWERTUNG)
        fakten, texte = agent.protokoll_lesen(a, ws)
        self.assertEqual(fakten, {"pruefungen": 2, "erwartung_vorher": True, "erwartung_geaendert": False,
                                  "letzte_pruefung": {"gruen": True, "kern": {"k": True}}})
        self.assertEqual(texte, {"erwartung": ERWARTUNG, "auswertung": AUSWERTUNG})
        (ws / "erwartung.md").write_text(ERWARTUNG + "- noch eine\n")
        self.assertTrue(agent.protokoll_lesen(a, ws)[0]["erwartung_geaendert"], "a thesis moved after the first check")
        self.assertEqual(agent.protokoll_lesen(next(x for x in mt.aufgaben("basis") if x["art"] == "code"), ws), ({}, {}))

    def test_bewerten_gives_a_cards_game_its_files_and_a_one_request_game_none(self):
        d = Path(tempfile.mkdtemp())
        (d / "antworten" / "l").mkdir(parents=True)
        for n in ("v", "w"):
            (d / "antworten" / "l" / f"{n}.md").write_text("```html\n<p>x</p>\n```")
        (d / "antworten" / "l" / "v.erwartung.md").write_text(ERWARTUNG)
        erg = {"modell": "m", "aufgaben": [
            {"suite": "spiele", "id": "voxel", "probe": 0, "antwort": "antworten/l/v.md", "ordner": "/x/v",
             "protokoll": {"erwartung": "antworten/l/v.erwartung.md", "erwartung_vorher": True}},
            {"suite": "spiele", "id": "flipper", "probe": 0, "antwort": "antworten/l/w.md"}]}
        gesehen = []
        with mock.patch.dict(os.environ, {"WERKSTATT_MODELLTEST_DIR": str(d), "WERKSTATT_SPIELHALLE_URL": ""}), \
                mock.patch.object(mt.pruefen, "pruefen", side_effect=lambda a, t, **k: gesehen.append(k["protokoll"]) or
                                  pruefen.bewertung(0.5, pruefen.MASCHINE)):
            mt.bewerten(erg, say=lambda *_: None)
        self.assertEqual(gesehen[0], {"erwartung": ERWARTUNG, "auswertung": None, "erwartung_vorher": True})
        self.assertIsNone(gesehen[1])
        with mock.patch.dict(os.environ, {"WERKSTATT_MODELLTEST_DIR": str(d)}):
            self.assertEqual(mt.mit_antworten(erg)["aufgaben"][0]["erwartung_text"], ERWARTUNG)


if __name__ == "__main__":
    unittest.main()

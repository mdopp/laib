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


# A voxel world as small as the contract allows: WebGL (scissored rectangles: a slowly moving cell, a band where
# the camera looks), a drag turns the camera, two factions with a textarea each ask ./agent with fetch, at most one
# open call each, every 3 s, an 8 s timeout, the default move on any failure, the reasons in the HUD.
VOXEL_GUT = """<!DOCTYPE html><html lang=de><meta name=viewport content="width=device-width,initial-scale=1">
<body style="margin:0;overflow:hidden;background:#000">
<canvas id=c style="position:fixed;left:0;top:0;width:100vw;height:100vh"></canvas>
<div id=hud style="position:fixed;top:0;left:0;right:0;color:#fff;font:12px sans-serif"></div>
<div style="position:fixed;bottom:0;left:0;right:0;display:flex"><textarea id=p0>Wachse in leere Gebiete.</textarea><textarea id=p1>Greif die Grenze an.</textarea></div>
<script>
const c = document.getElementById('c'); c.width = innerWidth; c.height = innerHeight;
const gl = c.getContext('webgl'); const hud = document.getElementById('hud');
let winkel = 0, tick = 0, lx = null;
c.addEventListener('touchstart', e => { lx = e.touches[0].clientX; });
c.addEventListener('touchmove', e => { const x = e.touches[0].clientX; winkel += (x - lx) * 0.02; lx = x; e.preventDefault(); }, {passive: false});
const seiten = [{name: 'Rot', feld: document.getElementById('p0'), offen: false, letzt: -1e9, grund: ''},
                {name: 'Blau', feld: document.getElementById('p1'), offen: false, letzt: -1e9, grund: ''}];
function rechteck(x, y, w, h, r, g, b) { gl.scissor(x, y, w, h); gl.clearColor(r, g, b, 1); gl.clear(gl.COLOR_BUFFER_BIT); }
function zeichnen() {
  gl.disable(gl.SCISSOR_TEST); gl.clearColor(0.05, 0.05, 0.1, 1); gl.clear(gl.COLOR_BUFFER_BIT); gl.enable(gl.SCISSOR_TEST);
  const band = ((winkel * 120) % c.width + c.width) % c.width;
  rechteck(band, 0, 120, c.height, 0.3, 0.3, 0.8);
  rechteck((tick * 4) % c.width, 300, 40, 40, 1, 0.2, 0.2);
  requestAnimationFrame(zeichnen);
}
function fragen(s) {
  s.offen = true; s.letzt = Date.now();
  const ac = new AbortController(), t = setTimeout(() => ac.abort(), 8000);
  fetch('./agent', {method: 'POST', headers: {'Content-Type': 'application/json'}, signal: ac.signal,
                    body: JSON.stringify({seite: s.name, prompt: s.feld.value, lage: {tick, eigene: 10}})})
    .then(r => { if (!r.ok) throw new Error('status ' + r.status); return r.json(); })
    .then(j => { s.grund = j.begruendung || ''; })
    .catch(() => { s.grund = 'Standardzug: halten'; })
    .finally(() => { clearTimeout(t); s.offen = false; });
}
setInterval(() => {
  tick++;
  for (const s of seiten) if (!s.offen && Date.now() - s.letzt >= 3000) fragen(s);
  hud.textContent = seiten.map(s => s.name + ': ' + s.grund).join(' | ');
}, 250);
zeichnen();
</script></body></html>"""

# the same world, but its loop waits for every answer and asks each tick: it stops while the endpoint hangs and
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

# a pinball as small as its check allows: the ball moves after the start, each half of the screen's bottom and the
# arrow keys run a listener
FLIPPER_GUT = """<!DOCTYPE html><html lang=de><meta name=viewport content="width=device-width,initial-scale=1">
<body style="margin:0;overflow:hidden"><canvas id=c style="display:block"></canvas><script>
const c = document.getElementById('c'); c.width = innerWidth; c.height = innerHeight; const x = c.getContext('2d');
let bx = 100, by = 100, vx = 3, vy = 2, links = 0, rechts = 0;
document.addEventListener('touchstart', e => { const t = e.touches[0]; if (t.clientX < innerWidth / 2) links = 1; else rechts = 1; });
document.addEventListener('touchend', () => { links = rechts = 0; });
addEventListener('keydown', e => { if (e.key === 'ArrowLeft') links = 1; if (e.key === 'ArrowRight') rechts = 1; });
addEventListener('keyup', () => { links = rechts = 0; });
function loop() {
  bx += vx; by += vy; if (bx < 0 || bx > c.width) vx = -vx; if (by < 0 || by > c.height) vy = -vy;
  x.fillStyle = '#012'; x.fillRect(0, 0, c.width, c.height); x.fillStyle = '#fc0'; x.beginPath(); x.arc(bx, by, 14, 0, 7); x.fill();
  x.fillStyle = '#fff'; x.fillRect(60, c.height - 60 - links * 20, 100, 12); x.fillRect(c.width - 160, c.height - 60 - rechts * 20, 100, 12);
  requestAnimationFrame(loop);
}
loop();
</script></body></html>"""


@unittest.skipUnless(BROWSER, "no Werkstatt browser here")
class Voxel(unittest.TestCase):
    def test_a_world_that_keeps_the_contract_passes_every_check(self):
        d = Path(tempfile.mkdtemp())
        a = next(x for x in mt.aufgaben("spiele") if x["id"] == "voxel")
        b = pruefen.spiel(dict(a, muss=None), f"```html\n{VOXEL_GUT}\n```", ablage=d, stamm="v")
        self.assertEqual(b["punkte"], 1.0, json.dumps(b, ensure_ascii=False, indent=1))
        ag = b["details"]["agent"]
        self.assertEqual(sorted(ag["seiten"]), ["Blau", "Rot"])
        self.assertLessEqual(ag["max_offen"], 1)
        self.assertTrue((d / "v.png").stat().st_size > 0)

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
    def test_a_pinball_passes_and_the_asteroid_page_lacks_the_keys(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import test_modelltest as tm
        a = next(x for x in mt.aufgaben("spiele") if x["id"] == "flipper")
        gut = pruefen.spiel(dict(a, muss=None), f"```html\n{FLIPPER_GUT}\n```", ablage=Path(tempfile.mkdtemp()), stamm="f")
        self.assertEqual(gut["punkte"], 1.0, json.dumps(gut, ensure_ascii=False, indent=1))
        ast = pruefen.spiel(dict(a, muss=None), f"```html\n{tm.GOOD_GAME}\n```", ablage=Path(tempfile.mkdtemp()), stamm="a")
        self.assertFalse(ast["details"]["pruefungen"]["Pfeiltasten am Rechner"], ast)
        self.assertLess(ast["punkte"], 1.0)


class HalbRichter(unittest.TestCase):
    """a game with a rubric: half the machine's points, half the judge's; a judge out of form leaves it open"""

    def setUp(self):
        self.a = next(x for x in mt.aufgaben("spiele") if x["id"] == "flipper")
        self.maschine = pruefen.bewertung(0.5, pruefen.MASCHINE, pruefungen={})

    def test_half_and_half(self):
        with mock.patch.object(pruefen, "spiel_pruefen", return_value={}), \
                mock.patch.object(pruefen, "spiel_urteil", return_value=self.maschine), \
                mock.patch.object(pruefen, "rubrik", return_value=pruefen.bewertung(1.0, pruefen.RICHTER, gesamt="gut")) as r:
            b = pruefen.spiel(self.a, "```html\n<p>x</p>\n```", ablage=Path(tempfile.mkdtemp()), namen=["gemma"])
        self.assertEqual(b["punkte"], 0.75)
        self.assertEqual((b["details"]["maschine"], b["details"]["richter"]["punkte"]), (0.5, 1.0))
        self.assertIn("<p>x</p>", r.call_args.args[1])
        self.assertEqual(r.call_args.kwargs["namen"], ["gemma"])

    def test_a_judge_out_of_form_leaves_it_open(self):
        with mock.patch.object(pruefen, "spiel_pruefen", return_value={}), \
                mock.patch.object(pruefen, "spiel_urteil", return_value=self.maschine), \
                mock.patch.object(pruefen, "rubrik", return_value=pruefen.bewertung(None, pruefen.RICHTER, grund="x")):
            b = pruefen.spiel(self.a, "```html\n<p>x</p>\n```", ablage=Path(tempfile.mkdtemp()))
        self.assertIsNone(b["punkte"])
        self.assertEqual(b["details"]["maschine"], 0.5)


class Suite(unittest.TestCase):
    def test_spiele_runs_only_when_named_and_gives_its_cards_more_time(self):
        self.assertIn("spiele", mt.SUITEN)
        self.assertNotIn("spiele", mt.gewaehlt("alle", zum_lauf=True))
        for a in mt.aufgaben("spiele"):
            self.assertEqual((a["art"], a["zeit_s"]), ("spiel", 75 * 60))
            self.assertTrue(a["muss"] and a["nicht"] and a["referenz"])
            self.assertNotIn("```html-Block", agent.brief(a, "spiel.html"))
        self.assertEqual(agent.oeffentlich(mt.aufgaben("spiele")[0])["art"], "voxel")
        voxel = mt.aufgaben("spiele")[0]["prompt"]
        for teil in ("POST ./agent", "fetch()", '"seite"', '"prompt"', '"lage"', '"zug"', '"begruendung"', "8 Sekunden",
                     "alle 3 Sekunden", "alle 10 Ticks", "halten"):
            self.assertIn(teil, voxel)
        self.assertEqual(pruefen.SEITE_ABSTAND_S, 3)

    def test_a_card_of_spiele_gets_its_own_runtime(self):
        b = agent.Brett.__new__(agent.Brett)
        b.spur, b.modell, b.route, b.skill, b.offen = "qwen", "gemma-4-12b", None, None, None
        gesehen = []
        b.hermes = lambda args, **_: gesehen.append(args) or '{"id": "t1"}'
        b.anlegen("x", "y", Path("/tmp/x"), 75 * 60)
        g = agent.grenzen()
        self.assertEqual(gesehen[0][gesehen[0].index("--max-runtime") + 1], str(75 * 60 + g["laden_s"]))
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


@unittest.skipUnless(shutil.which("laib-app") and BROWSER, "no laib-app look here")
class Oeffentlich(unittest.TestCase):
    def test_the_folders_check_serves_the_world_with_an_agent_and_says_what_it_sent(self):
        ws = Path(tempfile.mkdtemp())
        agent.ordner_anlegen(ws, mt.aufgaben("spiele")[0])
        (ws / "spiel.html").write_text(VOXEL_GUT)
        p = subprocess.run([sys.executable, "pruefe.py"], cwd=ws, capture_output=True, text=True, timeout=180)
        self.assertIn("POST ./agent:", p.stdout, p.stdout + p.stderr)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn('"seite":"Rot"', p.stdout)


if __name__ == "__main__":
    unittest.main()

"""laib#1577: „the page loads“ is not „the game plays“, a page behind the login
seen as the Werkstatt's test account, and a wished game filed into the
Spielhalle.

- A page's own play test (spieltest.json beside its index.html) is played by
  `laib-app spieltest`, by ship's preview and by `look --spieltest`; a red
  one is exit 8, and ship lays no pull request and no card (Ablauf L-184).
- `look --login` signs in as `pruefer`, only on a family page behind
  Authelia's one factor; the password reaches the browser through its
  environment, never argv; a worker without it asks dev's proxy, which never
  plays a worker's test (Ablauf L-185).
- `werkstatt spiel ablegen` plays the game's test first and sends nothing on
  red; green, it posts the Spielhalle's contract with the dev key or through
  the proxy (Ablauf L-186).

The browser is a fake that records what it got; with a real one at
LAIB_APP_BROWSER the class Real plays real pages, a frame and a login."""
import importlib.util, json, os, socket, subprocess, sys, tempfile, threading, unittest
from functools import partial
from http.server import BaseHTTPRequestHandler, SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent          # werkstatt/
APP = HERE / "laibapp.py"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


la = load("laibapp", APP)
wc = load("werkstattctl", HERE / "werkstattctl.py")
REAL = Path(os.environ.get("LAIB_APP_BROWSER") or "/opt/werkstatt/browser")

FAKE = """
import { writeFileSync } from "node:fs";
const [mode, arg] = process.argv.slice(2);
writeFileSync(process.env.FAKE_ARGS, JSON.stringify({ mode, argv: process.argv, pw: process.env.LAIB_APP_LOGIN_PASSWORT || "", ...JSON.parse(arg) }));
console.log(process.env.FAKE_ANSWER);
"""
CLEAN = {"ok": True, "url": "https://www.vm.test/", "status": 200, "finalUrl": "https://www.vm.test/", "title": "Homes",
         "console": [], "pageErrors": [], "failed": [], "screenshot": "/tmp/x.png"}
ROUTES = {"names": [
    {"name": "www.vm.test", "forwardAuth": True, "policy": "one_factor", "subject": ["group:family"], "upstream": "homes :8080"},
    {"name": "apps.vm.test/spielhalle/", "forwardAuth": True, "policy": "one_factor", "subject": ["group:family"], "upstream": "spielhalle :18742"},
    {"name": "modelltest.vm.test", "forwardAuth": True, "policy": "one_factor", "subject": ["group:admins"], "upstream": "modelltest :1"},
    {"name": "archiv.vm.test", "forwardAuth": True, "policy": "two_factor", "subject": ["group:family"], "upstream": "paperless :1"},
    {"name": "files.vm.test", "forwardAuth": True, "policy": "one_factor", "subject": ["group:family"], "upstream": "filebrowser :1"},
    {"name": "jellyfin.vm.test", "forwardAuth": False, "policy": "", "subject": "", "upstream": "jellyfin :1"}]}
PW = "-prüf-1577-geheim"
SPIEL = {"schritte": [{"tippe": "#start"}, {"pruefe": "window.spielstand === 1", "satz": "Ein Tipp zählt eins"}]}


def run(*args, answer=CLEAN, net=ROUTES, dienste=None, cwd=None):
    """laib-app with the fake browser and a fake `laib net`: (exit, output, what the browser got)"""
    with tempfile.TemporaryDirectory() as d:
        b = Path(d) / "browser"
        b.mkdir()
        (b / "browser.mjs").write_text(FAKE)
        laib = Path(d) / "laib"
        laib.write_text(f"#!/bin/sh\ncat <<'EOF'\n{json.dumps(net)}\nEOF\n")
        laib.chmod(0o755)
        dj = Path(d) / "dienste.json"
        if dienste is not None:
            dj.write_text(json.dumps(dienste))
        env = dict(os.environ, LAIB_APP_BROWSER=str(b), LAIB_APP_LAIB=str(laib), FAKE_ARGS=str(Path(d) / "args.json"),
                   FAKE_ANSWER=json.dumps(answer), LAIB_APP_BOX="127.0.0.1", WERKSTATT_DIENSTE=str(dj),
                   WERKSTATT_PROXY=str(Path(d) / "kein.sock"))
        p = subprocess.run([sys.executable, str(APP), *args], env=env, capture_output=True, text=True, timeout=60, cwd=cwd or d)
        got = json.loads((Path(d) / "args.json").read_text()) if (Path(d) / "args.json").exists() else {}
        return p.returncode, p.stdout + p.stderr, got


class Spieltest(unittest.TestCase):
    """Ablauf L-184"""
    def folder(self, test=SPIEL):
        d = Path(tempfile.mkdtemp())
        (d / "index.html").write_text("<title>Spiel</title>")
        if test is not None:
            (d / "spieltest.json").write_text(test if isinstance(test, str) else json.dumps(test))
        return d

    def test_the_steps_reach_the_browser_and_each_check_is_a_line(self):
        d = self.folder()
        ans = {**CLEAN, "punkte": [{"satz": "Ein Tipp zählt eins", "ok": True, "grund": ""}]}
        code, out, got = run("spieltest", str(d), answer=ans)
        self.assertEqual(code, la.DONE, out)
        self.assertEqual(got["spieltest"], SPIEL)
        self.assertTrue(got["url"].startswith("http://127.0.0.1:") and got["mobile"], got)
        self.assertIn("ok   Spieltest: Ein Tipp zählt eins", out)
        self.assertIn("Spieltest gespielt: 1 von 1", out)

    def test_a_check_that_does_not_hold_is_red(self):
        ans = {**CLEAN, "punkte": [{"satz": "Ein Tipp zählt eins", "ok": False, "grund": "nicht erfüllt"}]}
        code, out, _ = run("spieltest", str(self.folder()), answer=ans)
        self.assertEqual(code, la.FAILED)
        self.assertIn("FAIL Spieltest: Ein Tipp zählt eins (nicht erfüllt)", out)
        self.assertIn("the play test is red", out)

    def test_no_test_or_one_without_a_check_is_never_green(self):
        code, out, got = run("spieltest", str(self.folder(None)))
        self.assertEqual((code, got), (la.UNMEASURED, {}), out)
        for bad in ("{", {"schritte": []}, {"schritte": [{"tippe": "#a"}]}, {"schritte": "x"}, [1]):
            with self.subTest(bad=bad):
                code, out, got = run("spieltest", str(self.folder(bad)))
                self.assertEqual((code, got), (la.FAILED, {}), out)

    def test_ship_plays_it_and_lays_nothing_on_red(self):
        d = self.folder()
        red = {**CLEAN, "punkte": [{"satz": "x", "ok": False, "grund": "nicht erfüllt"}]}
        with mock.patch.object(la, "browser", return_value=red) as b:
            code, lines, said = la.preview(d, str(d / "v.png"), spiel=la.spieltest_lesen(d / "spieltest.json"))
        self.assertEqual(code, la.FAILED)
        self.assertEqual(b.call_args.args[1]["spieltest"], SPIEL)
        src = APP.read_text()
        i = src.index("def cmd_ship")
        self.assertIn("spieltest_lesen(folder / SPIELTEST)", src[i:], "ship's preview reads the page's play test")
        self.assertLess(src.index("preview(folder", i), src.index("gh", src.index("preview(folder", i)),
                        "the preview comes before any pull request")


class Login(unittest.TestCase):
    """Ablauf L-185"""
    def test_only_family_pages_behind_the_one_factor(self):
        names = ROUTES["names"]
        for url, ok in (("https://www.vm.test/", True), ("https://www.vm.test/einkauf", True),
                        ("https://apps.vm.test/spielhalle/spiel/ab/", True), ("https://apps.vm.test/andere/", False),
                        ("https://modelltest.vm.test/", False), ("https://archiv.vm.test/", False),
                        ("https://files.vm.test/", False), ("https://jellyfin.vm.test/", False), ("https://x.example.org/", False)):
            with self.subTest(url=url):
                self.assertEqual(la.login_erlaubt(url, names)[0], ok)

    def test_the_password_reaches_the_browser_by_its_environment_never_argv(self):
        code, out, got = run("look", "https://www.vm.test/", "--phone", "--login", dienste={"pruefer": {"url": "", "token": PW}},
                             answer={**CLEAN, "angemeldet": True})
        self.assertEqual(code, la.DONE, out)
        self.assertEqual((got["login"], got["pw"]), ("pruefer", PW))
        self.assertFalse(any(PW in a for a in got["argv"]), "the password on argv, where ps shows it")
        self.assertNotIn(PW, out)
        self.assertIn("signed in as the Werkstatt's test account", out)

    def test_an_admins_page_or_no_account_is_not_looked_at(self):
        code, out, got = run("look", "https://modelltest.vm.test/", "--login", dienste={"pruefer": {"url": "", "token": PW}})
        self.assertEqual((code, got), (la.UNMEASURED, {}), out)
        code, out, got = run("look", "https://www.vm.test/", "--login", dienste={"pruefer": {"url": "", "token": ""}})
        self.assertEqual((code, got), (la.UNMEASURED, {}), out)
        self.assertIn("PRUEFER=an", out)

    def test_a_worker_asks_dev_s_proxy_and_dev_plays_no_worker_s_test(self):
        args = wc.proxy_pruefen({"tool": "ansehen", "arguments": {"url": "https://www.vm.test/", "groesse": "phone", "rahmen": "#spiel"}})
        self.assertEqual(args[0], "ansehen")
        for bad in ({"url": "http://www.vm.test/"}, {"url": "https://x/", "groesse": "; rm"}, {"url": "https://x/", "rahmen": "a'b"},
                    {"url": "https://x/", "spieltest": "{}"}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                wc.proxy_pruefen({"tool": "ansehen", "arguments": bad})
        calls = []

        def fake(argv, **kw):
            calls.append(argv)
            Path(argv[argv.index("--out") + 1]).write_bytes(b"\x89PNG\r\n\x1a\nx")
            return subprocess.CompletedProcess(argv, 0, "ok   status 200\n", "")
        r = wc.ansehen({"url": "https://www.vm.test/", "groesse": "phone", "rahmen": "#spiel"}, run=fake)
        self.assertEqual(r["code"], 0)
        self.assertTrue(r["png"])
        self.assertIn("--login", calls[0])
        self.assertNotIn("--spieltest", calls[0])


class Spielhalle(BaseHTTPRequestHandler):
    got = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        Spielhalle.got.append((self.path, self.headers.get("Authorization"), json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
        self.send_response(204)
        self.end_headers()


class Ablegen(unittest.TestCase):
    """Ablauf L-186"""
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), Spielhalle)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        Spielhalle.got = []
        self.d = Path(tempfile.mkdtemp())
        (self.d / "index.html").write_text("<title>Mäusejagd</title><p>Spiel</p>")
        self.dj = self.d / "dienste.json"
        self.dj.write_text(json.dumps({"spielhalle": {"url": f"http://127.0.0.1:{self.srv.server_port}/", "token": "k-1577"}}))

    def ablegen(self, spieltest_exit, *extra):
        argv_seen = []

        def fake(argv, **kw):
            argv_seen.append(argv)
            return subprocess.CompletedProcess(argv, spieltest_exit, "ok   Spieltest: x\n", "")
        with mock.patch.object(wc, "DIENSTE", str(self.dj)), mock.patch("sys.stdout") as out:
            code = wc.spiel(["ablegen", str(self.d), "--titel", "Mäusejagd", *extra], run=fake)
        return code, argv_seen, "".join(c.args[0] for c in out.write.call_args_list)

    def test_green_it_is_filed_under_gewuenscht(self):
        code, argv, out = self.ablegen(0, "--wunsch", "Bau mir ein Spiel mit einer Maus", "--modell", "qwen")
        self.assertEqual(code, 0, out)
        self.assertEqual(argv[0][:3], ["laib-app", "spieltest", str(self.d)])
        path, auth, body = Spielhalle.got[0]
        self.assertEqual((path, auth), ("/api/spiel", "Bearer k-1577"))
        self.assertEqual((body["suite"], body["id"], body["aufgabe"], body["punkte"]), ("wunsch", "wunsch/wunsch-maeusejagd-1", "maeusejagd", None))
        self.assertEqual((body["titel"], body["wunsch"], body["label"]), ("Mäusejagd", "Bau mir ein Spiel mit einer Maus", "qwen"))
        self.assertIn("<title>Mäusejagd", body["html"])
        import hashlib
        self.assertIn(f"spiel/{hashlib.sha256(b'wunsch/wunsch-maeusejagd-1').hexdigest()[:16]}/", out)

    def test_red_or_without_a_test_nothing_is_sent(self):
        for ex, said in ((8, "Spieltest ist rot"), (9, "ohne Spieltest")):
            with self.subTest(exit=ex):
                code, _, out = self.ablegen(ex)
                self.assertEqual(code, 1)
                self.assertIn(said, out)
        self.assertEqual(Spielhalle.got, [])

    def test_what_the_spielhalle_would_refuse_is_refused_here(self):
        for a in ({"titel": "<b>x</b>"}, {"wunsch": "a`b"}, {"aufgabe": "A-B"}, {"html": ""}, {"html": "x" * ((2 << 20) + 1)}):
            with self.subTest(a=a), self.assertRaises(ValueError):
                wc.spiel_pruefen({"titel": "T", "aufgabe": "t", "html": "<p>", **a})
        self.assertEqual(wc.aufgabe_aus("Größte Flöte!"), "groesste_floete")

    def test_a_worker_files_through_dev_s_proxy(self):
        args = {"aufgabe": "t", "titel": "T", "html": "<p>x</p>"}
        self.assertEqual(wc.proxy_pruefen({"tool": "spiel_ablegen", "arguments": args})[0], "spiel_ablegen")
        with self.assertRaises(ValueError):
            wc.proxy_pruefen({"tool": "spiel_ablegen", "arguments": {**args, "titel": "<script>"}})
        self.assertEqual(wc.PROXY["spiel_ablegen"]["html"][1], 2 << 20)
        src = (HERE / "werkstattctl.py").read_text()
        self.assertIn("_alles(self.request, 3 << 20)", src, "the proxy takes a page of up to 2 MiB")


class _Quiet(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".html": "text/html; charset=utf-8"}

    def log_message(self, *a):
        pass


class Authelia(BaseHTTPRequestHandler):
    """app.vm.test sends to auth.vm.test until a cookie is set; the portal takes pruefer and the password"""
    def log_message(self, *a):
        pass

    def send(self, code, body="", **headers):
        self.send_response(code)
        for k, v in headers.items():
            self.send_header(k.replace("_", "-"), v)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body.encode())

    def do_GET(self):
        host = self.headers["Host"].split(":")[0]
        port = self.server.server_port
        if host == "app.vm.test":
            if "drin=1" in (self.headers.get("Cookie") or ""):
                return self.send(200, "<title>Homes</title><p>angemeldet</p>")
            return self.send(302, Location=f"http://auth.vm.test:{port}/?rd=app")
        self.send(200, """<title>Anmelden</title><input id=username-textfield><input id=password-textfield type=password>
<button id=sign-in-button onclick="fetch('/login',{method:'POST',body:JSON.stringify({u:document.querySelector('#username-textfield').value,
p:document.querySelector('#password-textfield').value})}).then(r=>r.ok?location.href=r.headers.get('X-Weiter'):document.title='falsch')">Anmelden</button>""")

    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if b == {"u": "pruefer", "p": PW}:
            return self.send(200, Set_Cookie="drin=1; Domain=vm.test; Path=/", X_Weiter=f"http://app.vm.test:{self.server.server_port}/")
        self.send(401)


@unittest.skipUnless((REAL / "node_modules" / "playwright").is_dir(), "no real browser here (LAIB_APP_BROWSER)")
class Real(unittest.TestCase):
    """this checkout's browser.mjs with the image's Playwright and Chromium"""
    @classmethod
    def setUpClass(cls):
        cls.b = tempfile.TemporaryDirectory()
        b = Path(cls.b.name)
        (b / "browser.mjs").write_text((HERE / "browser" / "browser.mjs").read_text())
        for n in ("node_modules", "ms-playwright", "package.json"):
            (b / n).symlink_to(REAL / n)
        cls.env = dict(os.environ, LAIB_APP_BROWSER=str(b), LAIB_APP_LAIB="false")
        cls.alt = la.BROWSER
        la.BROWSER = b

    @classmethod
    def tearDownClass(cls):
        la.BROWSER = cls.alt
        cls.b.cleanup()

    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        (self.d / "index.html").write_text(
            "<!doctype html><title>Zähler</title><button id=start onclick=\"window.spielstand=(window.spielstand||0)+1;"
            "console.debug('[spiel]', JSON.stringify({t: Date.now(), ereignis: 'tipp'}))\">+</button>"
            "<script>addEventListener('keydown', e => { if (e.key === 'ArrowLeft') window.links = (window.links || 0) + 1 })</script>")

    def spiel(self, *extra):
        return subprocess.run([sys.executable, str(APP), "spieltest", str(self.d), "--out", str(self.d / "b.png"), *extra],
                              env=self.env, capture_output=True, text=True, timeout=180)

    def test_a_game_that_plays_and_one_that_does_not(self):
        schritte = [{"tippe": "#start"}, {"pruefe": "window.spielstand === 1", "satz": "Ein Tipp zählt eins"},
                    {"ereignis": "tipp", "satz": "Das Spiel meldet den Tipp"}, {"druecke": "ArrowLeft", "mal": 3},
                    {"pruefe": "window.links === 3", "satz": "Pfeil links dreimal"}]
        (self.d / "spieltest.json").write_text(json.dumps({"schritte": schritte}))
        p = self.spiel()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("Spieltest gespielt: 3 von 3", p.stdout)
        self.assertIn("title 'Zähler'", p.stdout)
        schritte[-1]["pruefe"] = "window.links === 4"
        schritte.append({"ereignis": "tipp", "satz": "kein neuer Tipp", "bis": 300})
        (self.d / "spieltest.json").write_text(json.dumps({"schritte": schritte}))
        p = self.spiel()
        self.assertEqual(p.returncode, la.FAILED, p.stdout)
        self.assertIn("FAIL Spieltest: Pfeil links dreimal", p.stdout)
        self.assertIn("FAIL Spieltest: kein neuer Tipp", p.stdout, "an event counts only after the actions since the last check")

    def test_the_game_in_its_frame(self):
        (self.d / "spieltest.json").write_text(json.dumps(SPIEL))
        (self.d / "halle.html").write_text("<title>Halle</title><iframe id=spiel sandbox=allow-scripts src=index.html></iframe>")
        p = self.spiel("--html", "halle.html")
        self.assertEqual(p.returncode, la.FAILED, "without the frame the button is not on the page")
        srv = ThreadingHTTPServer(("127.0.0.1", 0), partial(_Quiet, directory=str(self.d)))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            env = self.env
            p = subprocess.run([sys.executable, str(APP), "look", f"http://127.0.0.1:{srv.server_port}/halle.html", "--phone", "--direct",
                                "--spieltest", str(self.d / "spieltest.json"), "--rahmen", "#spiel", "--out", str(self.d / "h.png")],
                               env=env, capture_output=True, text=True, timeout=180)
        finally:
            srv.shutdown()
            srv.server_close()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("ok   Spieltest: Ein Tipp zählt eins", p.stdout)

    def test_the_login_as_pruefer(self):
        srv = ThreadingHTTPServer(("127.0.0.1", 0), Authelia)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.server_port
        try:
            for pw, want in ((PW, 0), ("falsch", la.UNMEASURED)):
                with self.subTest(pw=pw):
                    got = la.browser("look", {"url": f"http://app.vm.test:{port}/", "width": 412, "height": 915, "mobile": True,
                                              "out": str(self.d / "l.png"), "full": False, "timeout": 8000,
                                              "resolve": "MAP *.vm.test 127.0.0.1", "login": "pruefer"},
                                     60, {"LAIB_APP_LOGIN_PASSWORT": pw})
                    code, lines = la.verdict(got)
                    self.assertEqual(code, want, lines)
                    if want == 0:
                        self.assertTrue(got["angemeldet"])
                        self.assertEqual(got["title"], "Homes")
                        self.assertNotIn(PW, json.dumps(got))
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()

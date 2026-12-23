"""#1334: the Werkstatt looks at a page itself. `laib-app look` loads it in
the image's headless Chromium (browser/browser.mjs) and says what a person
would have seen: the screenshot, the status, the console. Here the browser
is a fake that answers what a page would have; that the real one starts in
the image, as dev, is scripts/boot-werkstatt.sh. With a real browser at
LAIB_APP_BROWSER (node_modules/playwright, ms-playwright/) the last class
looks at real pages too."""
import importlib.util, json, os, subprocess, sys, tempfile, threading, unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent          # werkstatt/
APP = HERE / "laibapp.py"
spec = importlib.util.spec_from_file_location("laibapp", APP)
la = importlib.util.module_from_spec(spec); spec.loader.exec_module(la)

FAKE = """
import { writeFileSync } from "node:fs";
const [mode, arg] = process.argv.slice(2);
const o = JSON.parse(arg);
writeFileSync(process.env.FAKE_ARGS, JSON.stringify({ mode, ...o }));
console.log("noise before the answer");
console.log(process.env.FAKE_ANSWER);
"""


def run(*args, answer: dict, net: dict | None = None):
    """laib-app with the fake browser and a fake `laib net`: (exit, stdout, what the browser got)"""
    with tempfile.TemporaryDirectory() as d:
        b = Path(d) / "browser"
        b.mkdir()
        (b / "browser.mjs").write_text(FAKE)
        laib = Path(d) / "laib"
        laib.write_text("#!/bin/sh\n" + (f"cat <<'EOF'\n{json.dumps(net)}\nEOF\n" if net is not None else "exit 1\n"))
        laib.chmod(0o755)
        env = dict(os.environ, LAIB_APP_BROWSER=str(b), LAIB_APP_LAIB=str(laib), FAKE_ARGS=str(Path(d) / "args.json"),
                   FAKE_ANSWER=json.dumps(answer), LAIB_APP_BOX="127.0.0.1")
        p = subprocess.run([sys.executable, str(APP), *args], env=env, capture_output=True, text=True, timeout=60, cwd=d)
        got = json.loads((Path(d) / "args.json").read_text()) if (Path(d) / "args.json").exists() else {}
        return p.returncode, p.stdout + p.stderr, got


CLEAN = {"ok": True, "url": "https://www.example.home/", "status": 200, "finalUrl": "https://www.example.home/",
         "title": "Homes", "console": [], "pageErrors": [], "failed": [], "screenshot": "/tmp/x.png"}


class Verdict(unittest.TestCase):
    def test_a_clean_page_is_done_and_says_to_open_the_screenshot(self):
        code, lines = la.verdict(CLEAN)
        self.assertEqual(code, la.DONE)
        self.assertIn("console errors 0", "\n".join(lines))
        self.assertIn("open the screenshot", lines[-1])

    def test_a_console_error_a_script_error_or_a_non_2xx_answer_fails(self):
        for change in ({"console": ["boom"]}, {"pageErrors": ["SyntaxError: x"]}, {"status": 404}, {"status": 500}, {"status": 0}):
            code, lines = la.verdict({**CLEAN, **change})
            self.assertEqual(code, la.FAILED, change)
            self.assertEqual(lines[-1], "page has errors", change)

    def test_a_failed_request_is_listed_and_alone_does_not_fail(self):
        # a failed subresource that matters writes its own console error in Chromium
        code, lines = la.verdict({**CLEAN, "failed": ["net::ERR_ABORTED https://www.example.home/ping"]})
        self.assertEqual(code, la.DONE)
        self.assertIn("ERR_ABORTED", "\n".join(lines))

    def test_a_page_that_could_not_be_looked_at_is_unmeasured_never_done(self):
        code, lines = la.verdict({"ok": False, "url": "https://x.example.home/", "error": "net::ERR_NAME_NOT_RESOLVED"})
        self.assertEqual(code, la.UNMEASURED)
        self.assertIn("ERR_NAME_NOT_RESOLVED", lines[0])
        self.assertIn("do not call it done", lines[-1])

    def test_a_login_redirect_is_named_as_the_login(self):
        _, lines = la.verdict({**CLEAN, "finalUrl": "https://auth.example.home/?rd=x", "title": "Login - Authelia"})
        self.assertIn("Authelia, not the app", "\n".join(lines))


class Look(unittest.TestCase):
    def test_the_viewports(self):
        for flags, want in ((["--phone"], (412, 915, True)), (["--fold"], (884, 1104, True)), ([], (1280, 800, False)),
                            (["--size", "390x844"], (390, 844, False))):
            code, out, got = run("look", "http://127.0.0.1:9/", *flags, answer=CLEAN)
            self.assertEqual(code, 0, out)
            self.assertEqual((got["mode"], got["width"], got["height"], got["mobile"]), ("look", *want), flags)
            self.assertTrue(got["out"].endswith(f"-{want[0]}x{want[1]}.png") and os.path.isabs(got["out"]), got["out"])

    def test_one_viewport_at_a_time_and_a_size_is_wxh(self):
        self.assertNotEqual(run("look", "x", "--phone", "--fold", answer=CLEAN)[0], 0)
        code, out, got = run("look", "x", "--size", "big", answer=CLEAN)
        self.assertEqual((code, got), (1, {}), out)

    def test_a_page_that_is_still_a_file_is_looked_at_by_its_path(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "seite.html"
            f.write_text("<p>Hallo</p>")
            code, out, got = run("look", str(f), "--fold", answer=CLEAN)
            self.assertEqual((code, got["url"]), (0, f.resolve().as_uri()), out)
            self.assertTrue(got["out"].endswith("look-seite-884x1104.png"), got["out"])
        code, out, got = run("look", "fehlt.html", answer=CLEAN)
        self.assertEqual((code, got), (la.UNMEASURED, {}), "a missing file is not an address: " + out)
        self.assertEqual(run("look", "a.example.home/seite.html", answer=CLEAN)[2]["url"], "https://a.example.home/seite.html")

    def test_a_page_wider_than_the_screen_is_said_and_does_not_fail(self):
        code, lines = la.verdict({**CLEAN, "sicht": 884, "breite": 1116})
        self.assertEqual(code, la.DONE)
        self.assertIn("needs 1116 px of 884", "\n".join(lines))
        ohne = "\n".join(la.verdict({**CLEAN, "sicht": 412, "breite": 980, "viewport": False})[1])
        self.assertIn('no <meta name="viewport"', ohne)
        self.assertNotIn("sticks out", ohne)
        for passt in ({"sicht": 884, "breite": 884}, {"sicht": 884, "breite": 885}, {}):
            self.assertNotIn("wider", "\n".join(la.verdict({**CLEAN, **passt})[1]))

    def test_the_exit_follows_the_verdict(self):
        self.assertEqual(run("look", "https://a.example.home/", answer={**CLEAN, "console": ["boom"]})[0], la.FAILED)
        self.assertEqual(run("look", "https://a.example.home/", answer={"ok": False, "error": "timeout"})[0], la.UNMEASURED)

    def test_a_browser_that_does_not_start_is_unmeasured(self):
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, LAIB_APP_BROWSER=d, LAIB_APP_LAIB="false")
            p = subprocess.run([sys.executable, str(APP), "look", "http://127.0.0.1:9/"], env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(p.returncode, la.UNMEASURED, p.stdout + p.stderr)
            self.assertIn("did not start", p.stdout)

    def test_the_boxs_names_go_through_its_caddy_others_do_not(self):
        net = {"names": [{"name": "www.example.home"}, {"name": "auth.example.home"}]}
        code, out, got = run("look", "https://www.example.home/", "--phone", answer=CLEAN, net=net)
        self.assertEqual(code, 0, out)
        self.assertEqual(got["resolve"], "MAP www.example.home 127.0.0.1, MAP auth.example.home 127.0.0.1",
                         "the login's auth.<domain> must be reached the same way")
        self.assertIn("through the box's Caddy", out)
        self.assertEqual(run("look", "https://github.com/", answer=CLEAN, net=net)[2]["resolve"], "")
        self.assertEqual(run("look", "https://www.example.home/", "--direct", answer=CLEAN, net=net)[2]["resolve"], "")
        self.assertEqual(run("look", "https://www.example.home/", answer=CLEAN, net=None)[2]["resolve"], "", "no `laib net`: as DNS says")
        # a page on a path (laib net names it apps.<domain>/spielhalle/): its host goes through Caddy too, once (box 2026-12-16:
        # the Spielhalle refused the Werkstatt, ERR_CONNECTION_REFUSED)
        pfad = {"names": [{"name": "apps.example.home/spielhalle/"}, {"name": "apps.example.home/modelltest/"}, {"name": "auth.example.home"}]}
        self.assertEqual(run("look", "https://apps.example.home/spielhalle/", answer=CLEAN, net=pfad)[2]["resolve"],
                         "MAP apps.example.home 127.0.0.1, MAP auth.example.home 127.0.0.1")


class Mermaid(unittest.TestCase):
    def test_a_diagram_goes_to_the_browser_and_its_error_is_said(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "d.mmd"
            src.write_text("flowchart LR\n  A --> B\n")
            code, out, got = run("mermaid", str(src), "d.svg", answer={"ok": True, "out": "d.svg", "bytes": 1234})
            self.assertEqual(code, 0, out)
            self.assertEqual((got["mode"], got["src"]), ("mermaid", "flowchart LR\n  A --> B\n"))
            code, out, _ = run("mermaid", str(src), "d.svg", answer={"ok": False, "error": "Parse error on line 2"})
            self.assertEqual(code, 1)
            self.assertIn("Parse error on line 2", out)


class TheImage(unittest.TestCase):
    def test_it_carries_the_browser_pinned(self):
        cf = (HERE / "Containerfile").read_text()
        self.assertIn("playwright install --with-deps --only-shell chromium", cf, "the libraries Chromium needs (#1334: libglib was missing)")
        self.assertIn("npm ci", cf, "the lock file is what is installed")
        self.assertRegex(cf, r"MERMAID_SHA256=[0-9a-f]{64}")
        self.assertIn('echo "${MERMAID_SHA256}  /tmp/mermaid.tgz" | sha256sum -c -', cf)
        self.assertIn("COPY browser/browser.mjs /opt/werkstatt/browser/browser.mjs", cf)
        pkg = json.loads((HERE / "browser" / "package.json").read_text())
        for name, version in pkg["dependencies"].items():
            self.assertRegex(version, r"^\d+\.\d+\.\d+$", f"{name} is not pinned")
        lock = json.loads((HERE / "browser" / "package-lock.json").read_text())
        self.assertEqual(lock["packages"]["node_modules/playwright"]["version"], pkg["dependencies"]["playwright"])


REAL = Path(os.environ.get("LAIB_APP_BROWSER") or "/opt/werkstatt/browser")


@unittest.skipUnless((REAL / "node_modules" / "playwright").is_dir() and (REAL / "ms-playwright").is_dir(), "no real browser here")
class Real(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        d = Path(cls.dir.name)
        (d / "ok.html").write_text("<title>ok</title><p>Hallo</p>")
        (d / "bad.html").write_text('<title>bad</title><script>console.error("boom 1334")</script>')
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), partial(_Quiet, directory=str(d)))
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.dir.cleanup()

    def look(self, *args):
        env = dict(os.environ, LAIB_APP_BROWSER=str(REAL), LAIB_APP_LAIB="false")
        return subprocess.run([sys.executable, str(APP), "look", *args], env=env, capture_output=True, text=True, timeout=120, cwd=self.dir.name)

    def test_a_clean_page_a_broken_one_and_a_missing_one(self):
        p = self.look(f"{self.base}/ok.html", "--phone", "--out", "ok.png")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual((Path(self.dir.name) / "ok.png").read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
        p = self.look(f"{self.base}/bad.html", "--out", "bad.png")
        self.assertEqual(p.returncode, la.FAILED, p.stdout)
        self.assertIn("boom 1334", p.stdout)
        self.assertEqual(self.look(f"{self.base}/gone.html", "--out", "gone.png").returncode, la.FAILED)

    def test_a_diagram(self):
        src = Path(self.dir.name) / "d.mmd"
        src.write_text("flowchart LR\n  A[Werkstatt] --> B[Box]\n")
        env = dict(os.environ, LAIB_APP_BROWSER=str(REAL))
        p = subprocess.run([sys.executable, str(APP), "mermaid", str(src), str(src.with_suffix(".svg"))], env=env,
                           capture_output=True, text=True, timeout=120)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        svg = src.with_suffix(".svg").read_text()
        self.assertTrue(svg.startswith("<svg"))
        self.assertIn("Werkstatt", svg)
        self.assertNotIn("foreignObject", svg, "labels as SVG text: the file is shown outside a browser too")


class _Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


if __name__ == "__main__":
    unittest.main()

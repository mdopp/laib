"""#262: a small app from the Werkstatt to <name>.<domain> — the scaffold
builds, tests and lints, the registry proposal is a box.yml patch the
kernel applies, `laib-app check` tells DNS, certificate and login apart,
and the guide reaches both agents and names only commands that exist. The
whole path on a real Caddy and Authelia is scripts/werkstatt-app.sh."""
import importlib.util, json, os, re, shutil, ssl, subprocess, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent          # werkstatt/
ROOT = HERE.parent
APP = HERE / "laibapp.py"


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


def laib_app(*args, env=None, **kw):
    e = dict(os.environ, LAIB_APP_SCAFFOLD=str(HERE / "scaffold"), **(env or {}))
    return subprocess.run([sys.executable, str(APP), *args], env=e, capture_output=True, text=True, timeout=120, **kw)


def kernel() -> str:
    """The laib binary: the one CI built, or one built here."""
    built = ROOT / "laib"
    if built.exists():
        return str(built)
    out = Path(tempfile.mkdtemp()) / "laib"
    subprocess.run(["go", "build", "-o", str(out), "./cmd/laib"], cwd=ROOT, check=True, env=dict(os.environ, CGO_ENABLED="0"))
    return str(out)


class Scaffold(unittest.TestCase):
    def test_a_new_app_tests_green_and_its_template_lints(self):
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d) / "laib-apps"
            p = laib_app("new", "hallo", "--repo", str(repo), "--owner", "mdopp")
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            for f in ("apps/hallo/main.go", "apps/hallo/main_test.go", "apps/hallo/Containerfile", "templates/hallo/laib.yml",
                      "templates/hallo/hallo.container", "templates/hallo/values.example.yml", ".github/workflows/apps.yml", "AGENTS.md", "CLAUDE.md"):
                self.assertTrue((repo / f).is_file(), f)
            for f in repo.rglob("*"):
                if f.is_file() and ".git" not in f.parts:
                    self.assertNotRegex(f.read_text(), r"__[A-Z][A-Za-z]*__", f"placeholder left in {f}")
            self.assertIn("X-Hallo-Proxy", (repo / "apps/hallo/main.go").read_text(), "the header laib renders for proxySecret")
            if shutil.which("go"):
                t = subprocess.run(["go", "test", "./..."], cwd=repo / "apps/hallo", capture_output=True, text=True, timeout=300)
                self.assertEqual(t.returncode, 0, t.stdout + t.stderr)
                lint = subprocess.run([kernel(), "template", "lint", str(repo / "templates/hallo")], capture_output=True, text=True, timeout=60)
                self.assertEqual(lint.returncode, 0, lint.stdout + lint.stderr)
            contract = (repo / "templates/hallo/laib.yml").read_text()
            for want in ("exposure: internal", "auth: one_factor", "group: family", "proxySecret: HALLO_PROXY_SECRET", "lan: false"):
                self.assertIn(want, contract)
            self.assertIn("!secret HALLO_PROXY_SECRET", (repo / "templates/hallo/values.example.yml").read_text())
            self.assertNotIn("BASE_PATH", (repo / "templates/hallo/hallo.container").read_text(), "a name of its own needs no BASE_PATH")

    # Ablauf L-89 (#1333): a page is files under the sites host, linted, no container
    def test_a_new_site_is_files_and_a_template_that_lints(self):
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d) / "laib-apps"
            p = laib_app("new", "einladung", "--site", "--exposure", "public", "--auth", "none", "--repo", str(repo), "--owner", "mdopp")
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            site = repo / "sites/einladung"
            self.assertEqual(sorted(f.name for f in site.iterdir()), ["index.html", "laib.yml", "news"])
            self.assertFalse((repo / "apps/einladung").exists() or (repo / "templates/einladung").exists(), "a site has no app and no image")
            contract = site.joinpath("laib.yml").read_text()
            for want in ("kind: site", "- path: einladung", "exposure: public", "auth: none", "registry: laib-apps"):
                self.assertIn(want, contract)
            self.assertNotIn("port:", contract)
            page = site.joinpath("index.html").read_text()
            self.assertNotRegex(page, r"__[A-Z][A-Za-z]*__")
            self.assertNotRegex(page, r"<(script|link)[^>]+(src|href)=\"?(https?:)?//", "nothing from elsewhere: no CDN")
            self.assertNotRegex(page, r":\s*#[0-9a-fA-F]{3,8}\b|rgb\(|hsl\(", "the look is gestaltung's tokens, no colour of its own")
            self.assertIn("var(--bg)", page)
            self.assertIn("gestaltung.css", page, "where the look comes from (#1340 dropped: it is copied)")
            self.assertIn('name="viewport"', page)
            self.assertIn("läuft …", page, "a touch answers at once")
            self.assertIn("sites/*/", (repo / ".github/workflows/apps.yml").read_text(), "CI lints the sites too")
            if shutil.which("go"):
                lint = subprocess.run([kernel(), "template", "lint", str(site)], capture_output=True, text=True, timeout=60)
                self.assertEqual(lint.returncode, 0, lint.stdout + lint.stderr)
                self.assertIn("1 site files", lint.stdout)
            self.assertNotEqual(laib_app("new", "spiel", "--site", "--port", "18000", "--repo", str(repo)).returncode, 0, "a site has no port")
            self.assertNotEqual(laib_app("new", "einladung", "--site", "--repo", str(repo)).returncode, 0, "it exists")

    # #1330: an app on the sites host's path builds its links from BASE_PATH
    def test_an_app_on_a_path(self):
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d) / "laib-apps"
            p = laib_app("new", "spiel", "--path", "--repo", str(repo), "--owner", "mdopp")
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            contract = (repo / "templates/spiel/laib.yml").read_text()
            self.assertIn("  - path: spiel\n", contract)
            self.assertNotIn("host:", contract)
            self.assertIn("Environment=BASE_PATH=${BASE_PATH}", (repo / "templates/spiel/spiel.container").read_text())
            self.assertIn('os.Getenv("BASE_PATH")', (repo / "apps/spiel/main.go").read_text())
            if shutil.which("go"):
                t = subprocess.run(["go", "test", "-run", "BasePath", "-v", "./..."], cwd=repo / "apps/spiel", capture_output=True, text=True, timeout=300)
                self.assertEqual(t.returncode, 0, t.stdout + t.stderr)
                self.assertIn("TestLinksStartWithTheBasePath", t.stdout)
                lint = subprocess.run([kernel(), "template", "lint", str(repo / "templates/spiel")], capture_output=True, text=True, timeout=60)
                self.assertEqual(lint.returncode, 0, lint.stdout + lint.stderr)

    def test_the_ci_publishes_only_after_the_tests(self):
        import yaml
        wf = yaml.safe_load((HERE / "scaffold/repo/.github/workflows/apps.yml").read_text())
        image = wf["jobs"]["image"]
        self.assertIn("test", image["needs"])
        # main publishes; a pull request of this repo (never a fork's) builds the image its card names (#1332)
        self.assertIn("github.event_name == 'push'", image["if"])
        self.assertIn("github.event.pull_request.head.repo.full_name == github.repository", image["if"])
        build = next(s for s in image["steps"] if s.get("id") == "build")
        self.assertIn("github.event.pull_request.head.sha", build["with"]["tags"])
        # laib#1520: main's image is signed by this workflow, a pull request's is not
        sign = image["steps"][-1]
        self.assertIn("cosign sign", sign["run"])
        self.assertIn("steps.build.outputs.digest", sign["run"])
        self.assertEqual(sign["if"], "github.event_name == 'push'")
        # the image job alone may publish and sign: nothing a test installs can
        self.assertEqual(wf["permissions"], {"contents": "read"})
        self.assertEqual(image["permissions"], {"contents": "read", "packages": "write", "id-token": "write"})
        self.assertEqual([n for n, j in wf["jobs"].items() if "permissions" in j], ["image"])
        self.assertIn("templates", wf["jobs"])

    def test_a_new_repo_pins_its_actions_and_base_images(self):
        # #1165: what builds an image is pinned as what runs it (ADR 0034);
        # the new repo carries the same check as laib and runs it in CI
        self.assertEqual((HERE / "scaffold/repo/scripts/pins.sh").read_text(), (ROOT / "scripts/pins.sh").read_text(),
                         "the scaffold's scripts/pins.sh is a copy of laib's")
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d) / "laib-apps"
            self.assertEqual(laib_app("new", "hallo", "--repo", str(repo), "--owner", "mdopp").returncode, 0)
            p = subprocess.run(["bash", "scripts/pins.sh"], cwd=repo, capture_output=True, text=True, timeout=60)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertIn("bash scripts/pins.sh", (repo / ".github/workflows/apps.yml").read_text())
            # and the check can go red: a tag where a commit belongs
            wf = repo / ".github/workflows/apps.yml"
            wf.write_text(re.sub(r"actions/checkout@[0-9a-f]{40}", "actions/checkout@v4", wf.read_text(), count=1))
            cf = repo / "apps/hallo/Containerfile"
            cf.write_text(re.sub(r"@sha256:[0-9a-f]{64}", "", cf.read_text(), count=1))
            p = subprocess.run(["bash", "scripts/pins.sh"], cwd=repo, capture_output=True, text=True, timeout=60)
            self.assertNotEqual(p.returncode, 0)
            self.assertIn("pins: 2 ", p.stdout)

    def test_a_new_repo_carries_the_gates_from_one_source(self):
        # #1170: ratchet.py and its test are laib's own, copied; copies.sh fails
        # on a copy that differs, loc.sh holds the one cap of scripts/loc.txt
        for f in ("ratchet.py", "test_ratchet.py", "ablaeufe.py", "test_ablaeufe.py", "copies.sh"):
            self.assertEqual((HERE / "scaffold/repo/scripts" / f).read_text(), (ROOT / "scripts" / f).read_text(),
                             f"the scaffold's scripts/{f} is a copy of laib's")
        self.assertEqual(subprocess.run(["bash", "scripts/copies.sh"], cwd=ROOT, capture_output=True, text=True).returncode, 0)
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d) / "laib-apps"
            self.assertEqual(laib_app("new", "hallo", "--repo", str(repo), "--owner", "mdopp").returncode, 0)
            wf = (repo / ".github/workflows/apps.yml").read_text()
            for step in ("bash scripts/copies.sh", "sh scripts/loc.sh", "python3 scripts/ratchet.py", "python3 scripts/ablaeufe.py"):
                self.assertIn(step, wf)
            # the Abläufe start empty: the format, no scenario, nothing baselined
            self.assertTrue((repo / "docs/ABLAEUFE.md").is_file() and (repo / "scripts/ablaeufe-baseline.txt").is_file())
            src = dict(os.environ, COPIES_FROM=str(HERE / "scaffold/repo/scripts"))
            copies = lambda: subprocess.run(["bash", "scripts/copies.sh"], cwd=repo, env=src, capture_output=True, text=True, timeout=60)
            p = copies()
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            loc = lambda: subprocess.run(["sh", "scripts/loc.sh"], cwd=repo, capture_output=True, text=True, timeout=60)
            p = loc()
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertRegex(p.stdout, r"production: [1-9]\d* +tests: [1-9]\d* +\(cap 2000: apps\)")
            # and both can go red: a copy edited here, an app over its cap
            r = repo / "scripts/ratchet.py"
            r.write_text(r.read_text().replace("COGNIT_OVER = 30", "COGNIT_OVER = 60"))
            p = copies()
            self.assertNotEqual(p.returncode, 0)
            self.assertIn("scripts/ratchet.py differs", p.stdout)
            (repo / "scripts/loc.txt").write_text("10 apps\n")
            self.assertNotEqual(loc().returncode, 0)

    def test_names_and_existing_apps_are_refused(self):
        with tempfile.TemporaryDirectory() as d:
            for bad in ("Hallo", "h", "hallo-welt", "1x"):
                self.assertNotEqual(laib_app("new", bad, "--repo", d).returncode, 0, bad)
            self.assertEqual(laib_app("new", "hallo", "--repo", d).returncode, 0)
            p = laib_app("new", "hallo", "--repo", d)
            self.assertNotEqual(p.returncode, 0)
            self.assertIn("exists", p.stderr)


class Register(unittest.TestCase):
    """#1240: register reads box.yml, adds one entry named after the repo
    under the one `registries:` key, checks the result and proposes it as
    an ordinary patch the kernel applies."""

    def register(self, d, box_yml, url="https://github.com/mdopp/abstimmung"):
        import yaml
        reply = json.dumps({"path": "box.yml", "content": box_yml, "data": yaml.safe_load(box_yml)})
        (Path(d) / "state.json").write_text(reply)
        fake = Path(d) / "laib"
        fake.write_text(f'#!/bin/sh\nif [ "$1" = state ]; then cat {d}/state.json; exit 0; fi\n'
                        f'printf "%s\\n" "$@" > {d}/argv\ncat > {d}/stdin\necho "Vorschlag #3"\n')
        fake.chmod(0o755)
        return laib_app("register", url, env={"PATH": f"{d}:{os.environ['PATH']}"})

    def applied(self, d, box_yml):
        box = Path(d) / "box"
        box.mkdir()
        (box / "box.yml").write_text(box_yml)
        subprocess.run(["git", "init", "-q"], cwd=box, check=True)
        subprocess.run(["git", "add", "box.yml"], cwd=box, check=True)
        a = subprocess.run(["git", "apply", "--index", "--unidiff-zero", str(Path(d) / "stdin")], cwd=box, capture_output=True, text=True)
        self.assertEqual(a.returncode, 0, a.stderr)   # internal/proposal applies a patch exactly so
        text = (box / "box.yml").read_text()
        self.assertEqual(len(re.findall(r"(?m)^registries:", text)), 1, text)
        import yaml
        return yaml.safe_load(text)

    def test_a_box_without_registries_gets_the_key(self):
        with tempfile.TemporaryDirectory() as d:
            box = "domain: example.home\nroles: {proxy: caddy}\n"
            p = self.register(d, box)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual((Path(d) / "argv").read_text().splitlines()[:2], ["propose", "--patch"])
            doc = self.applied(d, box)
            self.assertEqual(doc["registries"], [{"name": "abstimmung", "url": "https://github.com/mdopp/abstimmung", "ref": "main"}])
            self.assertEqual(doc["domain"], "example.home")

    def test_a_box_with_registries_gets_one_more_entry_not_a_second_key(self):
        with tempfile.TemporaryDirectory() as d:
            box = ("domain: example.home\nregistries:\n  - name: laib\n    url: https://github.com/mdopp/laib\n    ref: main\n"
                   "  - name: apps\n    url: https://github.com/mdopp/laib-apps\nnotify:\n  mail: a@example.home\n")
            p = self.register(d, box)
            self.assertEqual(p.returncode, 0, p.stderr)
            doc = self.applied(d, box)
            self.assertEqual([r["name"] for r in doc["registries"]], ["laib", "apps", "abstimmung"])
            self.assertEqual(doc["notify"], {"mail": "a@example.home"})

    def test_a_taken_name_or_a_known_url_proposes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            box = "registries:\n  - name: abstimmung\n    url: https://github.com/other/abstimmung\n"
            p = self.register(d, box)
            self.assertNotEqual(p.returncode, 0)
            self.assertIn("vergeben", p.stderr)
            self.assertFalse((Path(d) / "argv").exists())
        with tempfile.TemporaryDirectory() as d:
            box = "registries:\n  - name: x\n    url: https://github.com/mdopp/abstimmung\n"
            p = self.register(d, box)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn("schon", p.stdout)
            self.assertFalse((Path(d) / "argv").exists())


class _DoH(BaseHTTPRequestHandler):
    answers: dict = {}
    def log_message(self, *a): pass
    def do_GET(self):
        from urllib.parse import parse_qs, urlparse
        name = parse_qs(urlparse(self.path).query)["name"][0]
        b = json.dumps({"Status": 0, "Answer": self.answers.get(name, [])}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)


def serve(server):
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


class Check(unittest.TestCase):
    """DNS, certificate and login, each against a fake: a DoH answer, and a
    TLS server with its own CA that answers like Caddy in front of Authelia."""

    @classmethod
    def setUpClass(cls):
        cls.la = load(APP, "laibapp")
        cls.tmp = tempfile.mkdtemp()
        t = cls.tmp
        if not shutil.which("openssl"):
            raise unittest.SkipTest("no openssl")
        run = lambda *a: subprocess.run(a, cwd=t, check=True, capture_output=True)
        run("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", "ca.key", "-out", "ca.crt", "-days", "2", "-subj", "/O=Test CA/CN=test ca",
            # Python 3.13 verifies strictly (VERIFY_X509_STRICT): a CA needs its key usage
            "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign,cRLSign")
        run("openssl", "req", "-newkey", "rsa:2048", "-nodes", "-keyout", "leaf.key", "-out", "leaf.csr", "-subj", "/CN=hallo.boot.test")
        Path(t, "ext").write_text("subjectAltName=DNS:hallo.boot.test\nkeyUsage=critical,digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\nauthorityKeyIdentifier=keyid\nsubjectKeyIdentifier=hash\n")
        run("openssl", "x509", "-req", "-in", "leaf.csr", "-CA", "ca.crt", "-CAkey", "ca.key", "-CAcreateserial", "-out", "leaf.crt", "-days", "1", "-extfile", "ext")

    def setUp(self):
        self.la.LAIB = str(Path(self.tmp, "no-laib"))   # no box unless a test gives one

    def net(self, **route):
        """a fake `laib` whose `net` answers like the box's (#774)"""
        fake = Path(tempfile.mkdtemp(), "laib")
        names = [{"name": "hallo.boot.test", "reach": "LAN+Internet", **route}]
        fake.write_text(f"#!/bin/sh\n[ \"$1\" = net ] || exit 3\ncat <<'EOF'\n{json.dumps({'names': names, 'ports': []})}\nEOF\n")
        fake.chmod(0o755)
        self.la.LAIB = str(fake)

    def https(self, status, location="", paths=None):
        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_GET(self):
                self.send_response((paths or {}).get(self.path, status))
                if location:
                    self.send_header("Location", location)
                self.send_header("Content-Length", "0"); self.end_headers()
        srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(Path(self.tmp, "leaf.crt"), Path(self.tmp, "leaf.key"))
        srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
        self.addCleanup(srv.shutdown)
        return f"127.0.0.1:{serve(srv).server_address[1]}"

    def doh(self, answers):
        _DoH.answers = answers
        srv = serve(HTTPServer(("127.0.0.1", 0), _DoH))
        self.addCleanup(srv.shutdown)
        self.la.DOH = f"http://127.0.0.1:{srv.server_address[1]}/dns-query"

    HOUSE = {"boot.test": [{"type": 1, "data": "203.0.113.7"}]}
    RECORD = {"hallo.boot.test": [{"type": 5, "data": "boot.test."}, {"type": 1, "data": "203.0.113.7"}]}

    def check(self, *extra):
        import io, contextlib
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = self.la.main(["check", "hallo.boot.test", "--cafile", str(Path(self.tmp, "ca.crt")), *extra])
        return code, out.getvalue()

    def test_done_only_with_record_certificate_and_login(self):
        self.doh({**self.HOUSE, **self.RECORD})
        code, out = self.check("--box", self.https(302, "https://auth.boot.test/?rd=https%3A%2F%2Fhallo.boot.test%2F"))
        self.assertEqual(code, 0, out)
        self.assertIn("route done: https://hallo.boot.test/", out)

    def test_no_record_tells_the_owner_the_strato_entry(self):
        self.doh(self.HOUSE)
        code, out = self.check("--box", self.https(302, "https://auth.boot.test/"))
        self.assertEqual(code, 8, out)
        self.assertIn("Bei Strato unter boot.test die Subdomain „hallo“ anlegen und als CNAME-Ziel „boot.test“ eintragen.", out)

    def test_a_route_without_the_login_is_not_done(self):
        self.doh({**self.HOUSE, **self.RECORD})
        code, out = self.check("--box", self.https(200))
        self.assertEqual(code, 8, out)
        self.assertIn("not behind Authelia", out)
        self.net(forwardAuth=True, policy="one_factor")   # the box says: behind Authelia
        self.assertEqual(self.check("--box", self.https(200))[0], 8)

    # #774: hoerbuecher. is auth: none (Audiobookshelf logs in itself): the
    # check reads the route from the box and measures the app's own login
    def test_an_auth_none_route_is_done_when_the_apps_own_login_refuses(self):
        self.doh({**self.HOUSE, **self.RECORD})
        self.net(forwardAuth=False, policy="bypass", loginProbe="/api/me")
        code, out = self.check("--box", self.https(200, paths={"/api/me": 401}))
        self.assertEqual(code, 0, out)
        self.assertIn("/api/me", out)
        self.assertIn("401", out)

    def test_an_auth_none_route_whose_app_answers_without_a_session_is_not_done(self):
        self.doh({**self.HOUSE, **self.RECORD})
        self.net(forwardAuth=False, policy="bypass", loginProbe="/api/me")
        code, out = self.check("--box", self.https(200))
        self.assertEqual(code, 8, out)
        self.assertIn("own login", out)

    def test_an_auth_none_route_without_a_probe_is_not_measured(self):
        self.doh({**self.HOUSE, **self.RECORD})
        self.net(forwardAuth=False, policy="bypass")
        code, out = self.check("--box", self.https(200))
        self.assertEqual(code, 9, out)
        self.assertIn("loginProbe", out)

    def test_without_the_box_open_and_the_probe_come_from_the_flags(self):
        self.doh({**self.HOUSE, **self.RECORD})
        box = self.https(200, paths={"/api/users/me": 403})
        self.assertEqual(self.check("--box", box, "--open", "--login-probe", "/api/users/me")[0], 0)
        self.assertEqual(self.check("--box", box, "--open")[0], 9)

    def test_a_certificate_nobody_trusts_is_not_done(self):
        self.doh({**self.HOUSE, **self.RECORD})
        import io, contextlib
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = self.la.main(["check", "hallo.boot.test", "--box", self.https(302, "https://auth.boot.test/")])   # system CAs only
        self.assertEqual(code, 8, out.getvalue())
        self.assertIn("no valid certificate", out.getvalue())

    def test_what_cannot_be_measured_is_never_done(self):
        self.la.DOH = "http://127.0.0.1:9/dns-query"   # nothing listens
        code, out = self.check("--box", "127.0.0.1:9")
        self.assertEqual(code, 9, out)
        self.assertIn("do not call it done", out)

    # Ablauf L-89 (#1330): a path of the sites host. DNS and the certificate
    # are the shared name's, the login the path's: the family's page sends
    # to Authelia, the guests' answers without one; a forged Remote-User goes along
    SITES = {"hallo.boot.test": [{"type": 5, "data": "boot.test."}, {"type": 1, "data": "203.0.113.7"}]}

    def path_net(self, *routes):
        fake = Path(tempfile.mkdtemp(), "laib")
        fake.write_text(f"#!/bin/sh\n[ \"$1\" = net ] || exit 3\ncat <<'EOF'\n{json.dumps({'names': list(routes), 'ports': []})}\nEOF\n")
        fake.chmod(0o755)
        self.la.LAIB = str(fake)

    def check_path(self, path, *extra):
        import io, contextlib
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = self.la.main(["check", "hallo.boot.test/" + path, "--cafile", str(Path(self.tmp, "ca.crt")), *extra])
        return code, out.getvalue()

    def test_a_family_path_is_done_when_it_sends_to_the_login(self):
        self.doh({**self.HOUSE, **self.SITES})
        self.path_net({"name": "hallo.boot.test/rezepte/", "forwardAuth": True, "policy": "one_factor", "site": True})
        box = self.https(200, paths={"/rezepte/": 302}, location="https://auth.boot.test/?rd=x")
        code, out = self.check_path("rezepte", "--box", box)
        self.assertEqual(code, 0, out)
        self.assertIn("route done: https://hallo.boot.test/rezepte/", out)
        self.assertIn("https://hallo.boot.test/rezepte/ sends to auth.boot.test", out)
        # the same path answering without a login is not done
        self.assertEqual(self.check_path("rezepte", "--box", self.https(200))[0], 8)

    def test_a_public_page_is_done_when_it_answers_without_a_login(self):
        self.doh({**self.HOUSE, **self.SITES})
        self.path_net({"name": "hallo.boot.test/einladung/", "forwardAuth": False, "policy": "bypass", "site": True})
        code, out = self.check_path("einladung/", "--box", self.https(404, paths={"/einladung/": 200}))
        self.assertEqual(code, 0, out)
        self.assertIn("a page for everyone", out)
        code, out = self.check_path("einladung", "--box", self.https(404))
        self.assertEqual(code, 8, out)
        self.assertIn("not served", out)

    def test_a_path_the_box_does_not_route_is_not_measured(self):
        self.doh({**self.HOUSE, **self.SITES})
        self.path_net({"name": "hallo.boot.test/rezepte/", "forwardAuth": True, "policy": "one_factor"})
        code, out = self.check_path("anderes", "--box", self.https(404))
        self.assertEqual(code, 8, out)   # 404 without a login: not behind Authelia, and the box's routes say why
        self.assertIn("not among the box's routes", out)

    def test_the_sites_host_without_its_record_names_the_strato_entry(self):
        self.doh(self.HOUSE)
        code, out = self.check_path("rezepte", "--box", self.https(302, "https://auth.boot.test/"))
        self.assertEqual(code, 8, out)
        self.assertIn("Subdomain „hallo“ anlegen", out)

    def test_a_trial_box_also_needs_the_kraftwerk_proxy_host(self):
        line = self.la.strato_line("hallo.nuc.dopp.cloud", "dopp.cloud")
        self.assertIn("Subdomain „hallo.nuc“", line)
        self.assertIn("NPM", line)


class LintRunsHere(unittest.TestCase):
    def test_laibctl_runs_template_lint_with_the_local_kernel(self):
        with tempfile.TemporaryDirectory() as d:
            fake = Path(d) / "laib"
            fake.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > {d}/argv\n')
            fake.chmod(0o755)
            env = dict(os.environ, LAIB_LOCAL_BIN=str(fake), LAIB_MCP_URL="http://127.0.0.1:9/mcp")   # MCP is never asked
            p = subprocess.run([sys.executable, str(HERE / "laibctl.py"), "template", "lint", "/workspace/laib-apps/templates/hallo"],
                               env=env, capture_output=True, text=True, timeout=30)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual((Path(d) / "argv").read_text().splitlines(), ["template", "lint", "/workspace/laib-apps/templates/hallo"])


class WorkspaceIsDevs(unittest.TestCase):
    def test_the_entrypoint_hands_the_workspace_to_dev(self):
        # laib creates ${DATA_DIR}/werkstatt/workspace as core, the container's
        # root: on a fresh install dev could not write /workspace at all (the
        # first werkstatt-e2e app run: mkdir /workspace/laib-apps, permission denied)
        with tempfile.TemporaryDirectory() as root:
            r, bin_ = Path(root), Path(root) / "bin"
            bin_.mkdir()
            for name in ("su", "chpasswd", "ssh-keygen", "claude", "git"):
                (bin_ / name).write_text("#!/bin/sh\nexit 0\n"); (bin_ / name).chmod(0o755)
            (bin_ / "chown").write_text(f'#!/bin/sh\necho "$@" >> {root}/chown.log\n'); (bin_ / "chown").chmod(0o755)
            script = (HERE / "entrypoint.sh").read_text().replace("/usr/sbin/sshd", "true")
            for p in ("/home/dev", "/run/laib", "/run/arbeiter", "/home/arbeiter", "/auftragsbrett", "/var/lib/werkstatt-status", "/etc/profile.d", "/etc/ssh", "/workspace"):
                script = script.replace(p, root + p)
            (r / "etc" / "profile.d").mkdir(parents=True); (r / "workspace").mkdir()
            (r / "entrypoint.sh").write_text(script)
            env = {k: v for k, v in os.environ.items() if not k.startswith(("LAIB_", "WERKSTATT_", "CLAUDE_"))}
            env["PATH"] = f"{bin_}:{os.environ['PATH']}"
            env["WERKSTATT_SESSIONS_EVERY"] = "0"   # the sessions' timer (#383) would outlive the test
            p = subprocess.run(["bash", str(r / "entrypoint.sh")], env=env, capture_output=True, text=True, timeout=30)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            calls = (r / "chown.log").read_text().splitlines()
            self.assertIn(f"dev:dev {root}/workspace", calls, calls)   # the folder itself, never -R over the checkouts


class TheGuide(unittest.TestCase):
    def test_claude_code_reads_it(self):
        cf = (HERE / "Containerfile").read_text()
        self.assertIn("COPY guide/AGENTS.md /etc/claude-code/CLAUDE.md", cf)   # Claude Code's managed CLAUDE.md on Linux
        self.assertIn("COPY guide /opt/werkstatt/guide", cf)

    def test_the_image_carries_what_the_guide_prescribes(self):
        cf = (HERE / "Containerfile").read_text()
        for pkg in ("python3-venv", "python3-pip", "vim-tiny", "nano", "ripgrep", "dnsutils", "openssl", "xz-utils"):
            self.assertIn(pkg, cf)
        self.assertIn("go.dev/dl/go${GO_VERSION}", cf)
        self.assertIn("sha256sum -c", cf)
        self.assertNotIn("continuing without it", cf, "a tool that does not download fails the build")
        self.assertIn("COPY laibapp.py /usr/local/bin/laib-app", cf)
        self.assertIn("COPY scaffold /opt/werkstatt/scaffold", cf)

    def test_every_command_it_names_exists(self):
        verbs = set(re.findall(r'\{Name: "([a-z-]+)", Tier: "(?:read|propose|apply|destroy)"', (ROOT / "cmd/laib/main.go").read_text()))
        self.assertIn("propose", verbs)
        subs = {"new", "register", "check", "ship", "look", "mermaid", "spieltest", "live"}
        text = "\n".join(p.read_text() for p in (HERE / "guide").glob("*.md"))
        text += (HERE / "scaffold/repo/AGENTS.md").read_text()
        for verb in re.findall(r"`laib ([a-z-]+)", text):
            self.assertIn(verb, verbs, f"the guide names `laib {verb}`, which is no verb")
        for sub in re.findall(r"laib-app ([a-z]+)", text):
            self.assertIn(sub, subs, f"the guide names `laib-app {sub}`")
        for path in set(re.findall(r"/opt/werkstatt/([a-z/.-]+[a-z])", text)):
            top = path.split("/")[0]
            self.assertIn(top, {"guide", "scaffold", "extensions", "laib", "browser", "modelltest", "routinen"}, path)
            if top == "guide":
                self.assertTrue((HERE / path).exists(), path)
            if top == "routinen":   # COPY routinen/eingebaut /opt/werkstatt/routinen (laib#1433)
                self.assertTrue((HERE / "routinen/eingebaut" / path.split("/", 1)[1]).exists(), path)


if __name__ == "__main__":
    unittest.main()

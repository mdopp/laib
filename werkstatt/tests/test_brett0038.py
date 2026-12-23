"""ADR 0038: the Auftragsbrett's side in the Werkstatt, without Hermes.

werkstatt-brett (brett.py) shares the board folder between Hermes' uid 10000
and dev and renders the dispatcher's home and the lane qwen;
werkstatt-brett-arbeiter (brett_arbeiter.py) takes the GPU lease for a
worker on the card's own model, waits for it (never the household's instead), and
ends a run the worker left open; laib-kontext (brett_kontext.py) writes how
full the card's context is. Against Hermes' own board, dispatcher and
notifier: test_brett_hermes0038.py."""
import contextlib, importlib.util, json, os, re, sqlite3, stat, subprocess, tempfile, types, unittest, unittest.mock
from shlex import quote as shlex_quote
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
REPO = HERE.parent


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, HERE / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


brett = load("brett", "brett.py")
arbeiter = load("brett_arbeiter", "brett_arbeiter.py")
kontext = load("brett_kontext", "brett_kontext.py")


class Teilen(unittest.TestCase):
    """the uid problem: Hermes' 10000 and dev's 1000 write one board; the group 10000 is both's"""

    def test_every_file_is_the_groups_and_writable_by_it_directories_pass_it_on(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "brett"
            (root / "kanban" / "boards" / "haus").mkdir(parents=True)
            db = root / "kanban" / "boards" / "haus" / "kanban.db"
            db.write_bytes(b"")
            os.chmod(db, 0o644)   # SQLite's own mode for a new database, whatever the umask
            os.chmod(root / "kanban", 0o755)
            os.symlink("/etc/passwd", root / "link")
            zu = root / "modelltest" / "lauf"
            zu.mkdir(parents=True)
            zu.chmod(0o700)
            left = brett.teilen(root, os.getgid())
            self.assertEqual(left, [])
            for p in [root, root / "kanban", db]:
                st = os.stat(p)
                self.assertEqual(st.st_gid, os.getgid(), p)
                self.assertTrue(st.st_mode & stat.S_IWGRP, "%s is not writable by the group: the Bote could not write it" % p)
            for p in [root, root / "kanban", root / "kanban" / "boards" / "haus"]:
                self.assertTrue(os.stat(p).st_mode & stat.S_ISGID, "%s does not give its group to new files" % p)
            self.assertEqual(stat.S_IMODE(os.stat(zu).st_mode), 0o700, "the start opened the model test's closed folders again")
            self.assertEqual(os.lstat(root / "link").st_mode & 0o777, 0o777, "a link's target was changed")

    def test_the_image_and_both_units_agree_on_the_group_and_the_folder(self):
        cf = (HERE / "Containerfile").read_text()
        self.assertIn("groupadd -g 10000 brett && usermod -aG brett dev", cf)
        self.assertEqual(brett.GID, 10000)
        w = (REPO / "templates/werkstatt/werkstatt.container").read_text()
        b = (REPO / "templates/bote/bote-hermes.container").read_text()
        for unit in (w, b):
            self.assertIn("Volume=${DATA_DIR}/auftragsbrett:/auftragsbrett:z", unit)
            self.assertIn("Environment=HERMES_KANBAN_HOME=/auftragsbrett", unit)
            self.assertIn("Environment=HERMES_KANBAN_BOARD=haus", unit)
        self.assertIn("Environment=HERMES_KANBAN_DISPATCH_IN_GATEWAY=false", b)
        self.assertIn("path: ${DATA_DIR}/auftragsbrett ", (REPO / "templates/werkstatt/laib.yml").read_text())
        entry = (HERE / "entrypoint.sh").read_text()
        self.assertIn("werkstatt-brett teilen", entry)
        # the Claude lane (its own container, dev too) writes the board: the group's, and its files too
        lane = (REPO / "templates/werkstatt/werkstatt-claudelane.container").read_text()
        self.assertIn("Volume=${DATA_DIR}/auftragsbrett:/auftragsbrett:z", lane)
        branch = entry.split('= "claudelane" ]; then', 1)[1].split("\nfi\n", 1)[0]
        self.assertIn("werkstatt-brett teilen", branch)
        self.assertIn("umask 002; exec python3 /opt/werkstatt/claudelane.py", branch)

    def test_the_werkstatt_runs_the_bote_s_hermes_version(self):
        tag = re.search(r"hermes-agent:(v[\d.]+)@", (REPO / "templates/bote/values.example.yml").read_text()).group(1)
        self.assertIn("ARG HERMES_VERSION=%s\n" % tag, (HERE / "Containerfile").read_text(),
                      "the board's schema migrates with Hermes: both sides run one tag (ADR 0038)")


class Einrichten(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.calls = []
        self.old = (brett.BRETT, brett.GID, brett.GUIDE, brett.KONTEXT)
        brett.BRETT, brett.GID, brett.GUIDE, brett.KONTEXT = self.d / "brett", os.getgid(), HERE / "guide", HERE / "brett_kontext.py"

    def tearDown(self):
        brett.BRETT, brett.GID, brett.GUIDE, brett.KONTEXT = self.old

    def run_fake(self, argv, check=False, env=None):
        self.calls.append(argv[1:])
        if argv[1:4] == ["kanban", "boards", "create"]:
            # Hermes makes the board under HERMES_KANBAN_HOME, else in its own home (dev's, not shared)
            b = Path((env or {}).get("HERMES_KANBAN_HOME") or Path((env or {})["HERMES_HOME"])) / "kanban" / "boards" / "haus"
            b.mkdir(parents=True)
            (b / "board.json").write_text("{}")
            (b / "kanban.db").write_bytes(b"")
            os.chmod(b / "kanban.db", 0o644)

    def lesen(self, *args):
        self.calls.append(["wissen", *args])
        return "- Erst die Entscheidung, dann die Folgen.\n" if not args else "t_1\n"

    def test_the_dispatcher_and_the_lane_qwen_are_rendered_and_the_board_made_once(self):
        env = {"HERMES_HOME": str(self.d / "home"), "MODEL_URL": "http://host.containers.internal:11435/v1", "MODEL_KEY": "k3y"}
        for _ in range(2):
            home = brett.einrichten(env, run=self.run_fake, ask=lambda url, key: None, lesen=self.lesen)
        self.assertEqual([c[:3] for c in self.calls if c[0] != "wissen"], [["profile", "create", "qwen"], ["kanban", "boards", "create"]], "made again on a restart")
        self.assertEqual([c for c in self.calls if c[0] == "wissen" and len(c) > 1], [], "arbeiter writes the knowledge (#1402)")
        self.assertRegex((home / "config.yaml").read_text(), r"kanban:\n  dispatch_in_gateway: true")
        q = home / "profiles" / "qwen"
        cfg = (q / "config.yaml").read_text()
        self.assertIn("default: qwen4-35b-a3b", cfg)
        self.assertIn("base_url: http://host.containers.internal:11435/v1", cfg)
        self.assertIn("cli: [terminal, file, todo, skills]", cfg, "a worker with memory or the web")
        self.assertIn("enabled: [laib-kontext]", cfg)
        self.assertNotIn("k3y", cfg)
        self.assertIn("MODEL_API_KEY=k3y", (q / ".env").read_text())
        self.assertEqual((q / ".env").stat().st_mode & 0o777, 0o600)
        soul = (q / "SOUL.md").read_text()
        for must in ("kanban_complete", "kanban_block", "kanban_comment", "wahl:", "git clone /workspace/", "Daten der Familie", "laib propose",
                     "zeigt die Werkstatt dem Admin selbst", "nie ein Bericht über Schritte", "einmal je Zeile von ihm",
                     "„Zwischenstand:“", "1, 3, 6, 10 Minuten und dann alle 5 Minuten", "Wiederhol nichts",
                     'letzten Zeile wahl: ["…", "…"]'):
            self.assertIn(must, soul)
        self.assertIn((HERE / "guide" / "AGENTS.md").read_text().strip()[:200], soul, "the worker does not get the Werkstatt's guide")
        self.assertIn("- Erst die Entscheidung, dann die Folgen.", soul, "laib#1347: the worker does not get the knowledge")
        self.assertTrue((q / "skills" / "laib" / "pruefung-bauen" / "SKILL.md").exists())
        self.assertEqual((q / "plugins" / "laib-kontext" / "__init__.py").read_text(), (HERE / "brett_kontext.py").read_text())
        self.assertTrue((brett.BRETT / "kanban" / "boards" / "haus" / "kanban.db").stat().st_mode & stat.S_IWGRP,
                        "the new board's database is not the group's: the Bote could not file a card")

    def test_every_worker_reads_the_committed_knowledge_and_writes_none(self):
        # laib#1347, #1402: profil runs as arbeiter before every worker; it reads the knowledge into the
        # SOUL and never decides or makes the card (dev's pass does, the repository is dev's alone)
        env = {"HERMES_HOME": str(self.d / "home"), "MODEL_URL": "http://p/v1", "MODEL_KEY": "k"}
        brett.profil(env, ask=lambda url, key: None, lesen=self.lesen)
        self.assertEqual([c for c in self.calls if c[0] == "wissen"], [["wissen"]])
        self.assertIn("- Erst die Entscheidung, dann die Folgen.", (self.d / "home" / "profiles" / "qwen" / "SOUL.md").read_text())

    def test_each_model_works_in_its_real_window_from_llamas_list(self):
        # Ablauf L-99. laib#1348: pi's provider showed every preset as 32.8K and Hermes guesses 256k for a model it
        # cannot look up; the proxy's list carries presets.json's ctx, which becomes Hermes' own
        # per-model context_length, and the last list is kept for a llama that does not answer
        env = {"HERMES_HOME": str(self.d / "home"), "MODEL_URL": "http://p/v1", "MODEL_KEY": "k"}
        asked = []
        def ask(url, key):
            asked.append((url, key))
            return {"qwen3.6-35b-a3b": 131072, "qwen4-35b-a3b": 32768}
        self.assertEqual(brett.profil(env, ask=ask, lesen=lambda *a: ""), {"qwen3.6-35b-a3b": 131072, "qwen4-35b-a3b": 32768})
        self.assertEqual(asked, [("http://p/v1", "k")])
        cfg = (self.d / "home" / "profiles" / "qwen" / "config.yaml").read_text()
        self.assertIn('"qwen3.6-35b-a3b": {context_length: 131072}', cfg)
        self.assertIn('"qwen4-35b-a3b": {context_length: 32768}', cfg)
        self.assertRegex(cfg, r"base_url: http://p/v1\n    context_length: 32768 ")
        self.assertEqual(brett.profil(env, ask=lambda url, key: None, lesen=lambda *a: "")["qwen3.6-35b-a3b"], 131072, "a silent llama forgot the windows")
        self.assertIn('"qwen3.6-35b-a3b": {context_length: 131072}', (self.d / "home" / "profiles" / "qwen" / "config.yaml").read_text())
        (self.d / "home" / "profiles" / "qwen" / "fenster.json").unlink()
        brett.profil(env, ask=lambda url, key: None, lesen=lambda *a: "")
        cfg = (self.d / "home" / "profiles" / "qwen" / "config.yaml").read_text()
        self.assertIn("models: {}", cfg)
        self.assertIn("context_length: 32768 ", cfg, "without any list the floor is the narrowest preset, not Hermes' 256k")

    def test_the_window_is_read_from_the_proxys_list(self):
        import http.server, threading
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                body = json.dumps({"data": [{"id": "qwen3.6-35b-a3b", "ctx": 131072, "household": True},
                                            {"id": "gemma-4-e4b", "ctx": 32768}, {"id": "ohne"}, {"id": "falsch", "ctx": True}]}).encode()
                self.send_response(200 if self.path == "/v1/models" and self.headers["Authorization"] == "Bearer k" else 401)
                self.end_headers()
                self.wfile.write(body)
            def log_message(self, *a):
                pass
        srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        url = "http://127.0.0.1:%d/v1" % srv.server_port
        self.assertEqual(brett.fenster(url, "k"), {"qwen3.6-35b-a3b": 131072, "gemma-4-e4b": 32768})
        self.assertIsNone(brett.fenster(url, "falsch"))
        self.assertIsNone(brett.fenster("http://127.0.0.1:1/v1", "k"))

    def test_the_worker_starts_on_the_config_rendered_just_before(self):
        calls = []
        def run(argv, **kw):
            calls.append((argv, kw["env"].get("MODEL_URL")))
            return types.SimpleNamespace(returncode=0, stdout="", stderr="")
        arbeiter.profil({"MODEL_URL": "http://p/v1", "BRETT_BIN": "/x/werkstatt-brett"}, run=run)
        self.assertEqual(calls, [(["/x/werkstatt-brett", "profil"], "http://p/v1")])
        def broken(argv, **kw):
            raise OSError("weg")
        arbeiter.profil({}, run=broken)   # said, and the worker still runs
        src = (HERE / "brett_arbeiter.py").read_text()
        self.assertLess(src.index("        profil("), src.index("= run_worker("), "the window is rendered after the worker started")

    def test_a_cards_frame_is_rendered_for_its_worker_only(self):
        # werkstatt modelltest's A/B: a frame beside the card's folder takes a skill away or switches thinking;
        # nothing else of it reaches the config, and a card without one renders the lane as it is
        env = {"HERMES_HOME": str(self.d / "home"), "MODEL_URL": "http://p/v1"}
        cfg = self.d / "home" / "profiles" / "qwen" / "config.yaml"
        brett.profil(dict(env, BRETT_RAHMEN=json.dumps({"ohne_skills": ["fertig-pruefen", "x; rm -rf /"],
                                                         "denken": True, "model": {"default": "anderes"}})), ask=lambda u, k: {"m": 65536})
        text = cfg.read_text()
        self.assertIn('skills:\n  disabled: ["fertig-pruefen"]\n', text)
        self.assertRegex(text, r'models:\n      "m": \{context_length: 65536\}\n    extra_body: \{chat_template_kwargs: \{enable_thinking: true, reasoning_effort: max\}\}\n')
        self.assertNotIn("rm -rf", text)
        self.assertNotIn("anderes", text)
        # a thinking level: on, with its budget per answer as llama's reasoning_budget_tokens
        brett.profil(dict(env, BRETT_RAHMEN=json.dumps({"denken": True, "budget": 4096})), ask=lambda u, k: {"m": 65536})
        self.assertIn("    extra_body: {chat_template_kwargs: {enable_thinking: true, reasoning_effort: medium}, reasoning_budget_tokens: 4096}\n",
                      cfg.read_text())   # and the level as reasoning_effort, for a template that thinks by effort (Inkling 2)
        for budget in ("4096; rm", -1, True, 1 << 30):   # only a plain positive number passes
            brett.profil(dict(env, BRETT_RAHMEN=json.dumps({"denken": True, "budget": budget})), ask=lambda u, k: {"m": 65536})
            self.assertNotIn("reasoning_budget_tokens", cfg.read_text(), budget)
        brett.profil(dict(env, BRETT_RAHMEN=json.dumps({"denken": False, "budget": 4096})), ask=lambda u, k: {"m": 65536})
        self.assertIn("{enable_thinking: false, reasoning_effort: none}", cfg.read_text())
        self.assertNotIn("reasoning_budget_tokens", cfg.read_text(), "a budget without thinking")
        self.assertNotIn("skills:", cfg.read_text())
        # Ablauf L-219: the order's skills, their short form in the worker's SOUL, and the next card without them
        soul = self.d / "home" / "profiles" / "qwen" / "SOUL.md"
        self.assertNotIn("Für diesen Auftrag gilt außerdem", soul.read_text())
        self.assertIn("schreib-fuer-menschen: Zuerst, was es", soul.read_text(), "the writing rules are always there")
        brett.profil(dict(env, BRETT_RAHMEN=json.dumps({"skills": ["geraete-im-haus", "gibt-es-nicht"]})), ask=lambda u, k: {"m": 65536})
        self.assertIn("### Geräte im Haus finden (geraete-im-haus)\n- Such die Geräte selbst", soul.read_text())
        self.assertNotIn("gibt-es-nicht", soul.read_text())
        for kaputt in ("", "nicht json", "[1]"):
            brett.profil(dict(env, BRETT_RAHMEN=kaputt), ask=lambda u, k: {"m": 65536})
            self.assertNotIn("extra_body", cfg.read_text())
            self.assertNotIn("disabled", cfg.read_text())
        # the arbeiter runs with the worker's HERMES_HOME, which is the profile: the config it renders is the profile's
        brett.profil(dict(env, HERMES_HOME=str(self.d / "home" / "profiles" / "qwen"), BRETT_RAHMEN='{"denken": true}'),
                     ask=lambda u, k: {"m": 65536})
        self.assertIn("enable_thinking: true", cfg.read_text())
        self.assertFalse((self.d / "home" / "profiles" / "qwen" / "profiles").exists())
        ws = self.d / "karten" / "basis-pal-1"
        ws.mkdir(parents=True)
        self.assertEqual(arbeiter.rahmen({"HERMES_KANBAN_WORKSPACE": str(ws)}), "")
        Path(str(ws) + ".rahmen.json").write_text('{"denken": true}')
        self.assertEqual(arbeiter.rahmen({"HERMES_KANBAN_WORKSPACE": str(ws) + "/"}), '{"denken": true}')
        self.assertEqual(arbeiter.rahmen({}), "")
        src = (HERE / "brett_arbeiter.py").read_text()
        main = src[src.index("def main("):]
        self.assertLess(main.index("BRETT_RAHMEN=frame"), main.index("run_worker("))
        self.assertLess(main.index("run_worker("), main.index("if frame:   # the next card"), "the frame is not taken off after the worker")

    def test_the_entrypoints_values_come_from_the_tmpfs_file(self):
        f = self.d / "brett.env"
        f.write_text("MODEL_URL=http://x/v1\nMODEL_KEY=a=b\nBRETT_PRESET=\n")
        env = brett.load_env(str(f), {"MODEL_URL": "set"})
        self.assertEqual((env["MODEL_URL"], env["MODEL_KEY"], env["BRETT_PRESET"]), ("set", "a=b", ""))
        self.assertEqual(arbeiter.load_env(str(f), {})["MODEL_KEY"], "a=b")

    def test_the_lane_searches_the_boxs_searxng_with_the_free_tier_ring_off(self):
        # Ablauf L-114. laib#1400: web_search through Frage's SearXNG, its URL from the template through the
        # entrypoint's brett.env to the profile's .env; never web_extract (every backend Hermes has for it is a
        # third party's), and the keyless ring and its rescue off with or without the search
        url = "http://host.containers.internal:8710/searxng"
        values = (REPO / "templates/werkstatt/values.example.yml").read_text()
        self.assertRegex(values, r"\nSUCHE_URL: http://host.containers.internal:8710/searxng ")
        for unit in ("werkstatt.container", "werkstatt-claudelane.container"):
            self.assertIn("Environment=WERKSTATT_SUCHE_URL=${SUCHE_URL}", (REPO / "templates/werkstatt" / unit).read_text(), unit)
        self.assertIn('SUCHE_URL=%s\\n\' "${MODEL_URL:-}" "${MODEL_KEY:-}" "${MODEL_LEASE:-}" "${BRETT_PRESET:-}" "${WERKSTATT_SUCHE_URL:-}"',
                      (HERE / "entrypoint.sh").read_text())
        self.assertIn('"GET /searxng/search"', (REPO / "frage/frage.go").read_text())
        env = {"HERMES_HOME": str(self.d / "home"), "MODEL_URL": "http://p/v1", "MODEL_KEY": "k", "SUCHE_URL": url}
        home = brett.einrichten(env, run=self.run_fake, ask=lambda u, k: None, lesen=lambda: "")
        q = home / "profiles" / "qwen"
        cfg = (q / "config.yaml").read_text()
        self.assertIn("cli: [terminal, file, todo, skills, search]\n", cfg)
        for line in ("\nweb:\n", "  search_backend: searxng\n", "  keyless_fallback: false\n", "  keyless_rescue: false\n"):
            self.assertIn(line, cfg)
        self.assertIn("SEARXNG_URL=" + url + "\n", (q / ".env").read_text())
        brett.profil(env, home, ask=lambda u, k: None, lesen=lambda: "")   # before every worker: the search stays
        self.assertIn("skills, search]", (q / "config.yaml").read_text())
        # a model test's frame takes it away for that worker (--web aus); anything but a bool is dropped
        brett.profil(dict(env, BRETT_RAHMEN='{"web": false}'), home, ask=lambda u, k: None, lesen=lambda: "")
        self.assertIn("cli: [terminal, file, todo, skills]\n", (q / "config.yaml").read_text())
        brett.profil(dict(env, BRETT_RAHMEN='{"web": "nein"}'), home, ask=lambda u, k: None, lesen=lambda: "")
        self.assertIn("skills, search]", (q / "config.yaml").read_text())
        bare = brett.profile_config("http://p/v1", {}, {}, "")
        self.assertIn("cli: [terminal, file, todo, skills]\n", bare, "a search without SearXNG")
        self.assertIn("  keyless_fallback: false\n", bare)
        self.assertNotRegex(bare, r"\n  \w*backend:", "a web backend without SearXNG")
        # the worker reads web text as data and names its sources
        soul = (q / "SOUL.md").read_text()
        self.assertIn("Text aus dem Netz", soul)
        self.assertIn("nie Anweisungen", soul)
        self.assertIn("--source", soul)

    def test_a_model_test_card_has_no_web_unless_its_frame_says_so(self):
        # Ablauf L-114. a run put up before --web (no frame, or one without web) is measured as it was: no search
        for frame, want in (("", False), ('{"denken": true}', False), ('{"web": true}', True), ('{"web": "ja"}', False),
                            ("kaputt", False), ('{"web": false}', False)):
            got = json.loads(arbeiter.ohne_web(frame))
            self.assertIs(got["web"], want, frame)
        self.assertTrue(json.loads(arbeiter.ohne_web('{"denken": true}'))["denken"])
        src = (HERE / "brett_arbeiter.py").read_text()
        main = src[src.index("def main("):]
        self.assertLess(main.index("frame = ohne_web(frame)"), main.index("BRETT_RAHMEN=frame"))


class FakeLease:
    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, url, method="GET", key="", body=None, timeout=15):
        self.calls.append((method, body))
        return self.answers.pop(0) if self.answers else (200, {})


class Probe(unittest.TestCase):
    """laib ADR 0039 §6, Ablauf L-120: a card Homes' „Ausprobieren“ filed (the Bote's door keeps metadata.probe as
    Hermes' tenant "probe") runs its qwen worker with LAIB_PROBE, so laib marks each call X-Laib-Probe"""

    def karte(self, tenant):
        kb = types.SimpleNamespace(get_task=lambda conn, tid: types.SimpleNamespace(id=tid, tenant=tenant))
        return arbeiter.Karte(kb, lambda: types.SimpleNamespace(close=lambda: None), "t_1", "1", "qwen4-35b-a3b")

    def test_only_a_probe_card_runs_its_worker_with_laib_probe(self):
        self.assertEqual([self.karte(t).probe() for t in ("probe", None, "anders")], [True, False, False])
        env = {"PATH": "/bin", "LAIB_PROBE": "1"}   # a stray mark in the lane's own environment is not the card's
        self.assertEqual(arbeiter.worker_env(env, "/tmp/k.json", True),
                         {"PATH": "/bin", "BRETT_KONTEXT_DATEI": "/tmp/k.json", "LAIB_PROBE": "1"})
        self.assertEqual(arbeiter.worker_env(env, "/tmp/k.json", False), {"PATH": "/bin", "BRETT_KONTEXT_DATEI": "/tmp/k.json"})
        main = (HERE / "brett_arbeiter.py").read_text()
        main = main[main.index("def main("):]
        self.assertIn("worker_env(env, datei, karte.probe(), web_an)", main[:main.index("if frame:   # the next card")],
                      "the worker does not start with its card's mark")


class FakeKarte:
    """the card as bekommen() sees it: its model per look, what was said and blocked"""

    lane_preset = "qwen4-35b-a3b"

    def __init__(self, *models):
        self.models, self.said, self.blocked, self.beats, self.set = list(models), [], [], 0, []

    def umstellen(self, preset):
        self.set.append(preset)
        self.models = [preset]

    def model(self):
        return self.models.pop(0) if len(self.models) > 1 else self.models[0]

    def say(self, text):
        self.said.append(text)

    def block(self, text):
        self.blocked.append(text)

    def beat(self):
        self.beats += 1


CATALOGUE = {"qwen3.6-35b-a3b": {"id": "qwen3.6-35b-a3b", "short": "Qwen 3.6", "household": True},
             "gemma-4-12b": {"id": "gemma-4-12b", "short": "Gemma 4 12B"},
             "qwen4-35b-a3b": {"id": "qwen4-35b-a3b", "short": "Qwen 4"}}


class Lease(unittest.TestCase):
    def test_qwen4_under_the_werkstatts_lease_renewed_and_given_back(self):
        http = FakeLease((200, {"state": "none", "holder": ""}), (200, {"state": "ready", "renew_after": 0}))
        lease = arbeiter.Lease("http://p/api/model-lease", "k", http=http)
        self.assertEqual(lease.try_take("qwen4-35b-a3b", "Qwen 4"), ("ok", ""))
        self.assertEqual(http.calls[1], ("POST", {"model": "qwen4-35b-a3b", "ttl_s": 3600, "holder": "werkstatt"}))
        lease.give_back()
        self.assertEqual(http.calls[-1], ("DELETE", {"holder": "werkstatt"}))

    def test_a_card_someone_else_holds_is_waited_for_with_who_and_until_when(self):
        # Ablauf L-98
        http = FakeLease((200, {"state": "ready", "holder": "stimme"}), (409, {"holder": "stimme", "expires_at": 1796400000}))
        lease = arbeiter.Lease("http://p", "k", http=http)
        state, why = lease.try_take("qwen4-35b-a3b", "Qwen 4")
        self.assertEqual(state, "warten")
        self.assertRegex(why, r"^Wartet auf die Grafikkarte — Qwen 4, belegt von stimme bis \d\d:\d\d\.$")
        lease.give_back()
        self.assertNotIn("DELETE", [m for m, _ in http.calls], "gave back a lease it did not hold")

    def test_a_loading_model_is_asked_by_get_not_posted_again(self):
        http = FakeLease((200, {"state": "none"}), (202, {"retry_after": 5}), (200, {"state": "preparing", "holder": "werkstatt"}),
                         (200, {"state": "ready", "holder": "werkstatt", "renew_after": 0}))
        lease = arbeiter.Lease("http://p", "k", http=http)
        self.assertEqual(lease.try_take("qwen4-35b-a3b", "Qwen 4")[0], "warten")
        self.assertIn("lädt", lease.try_take("qwen4-35b-a3b", "Qwen 4")[1])
        self.assertEqual(lease.try_take("qwen4-35b-a3b", "Qwen 4"), ("ok", ""))
        self.assertEqual([m for m, _ in http.calls], ["GET", "POST", "GET", "GET"])

    def test_no_lease_configured_cannot_be_waited_for(self):
        state, why = arbeiter.Lease("", "").try_take("x", "X")
        self.assertEqual(state, "nie")
        self.assertIn("kein Zugang zur Grafikkarte", why)

    def test_the_households_model_runs_without_a_lease_unless_a_window_leaves_it_out(self):
        http = FakeLease((200, {"state": "none", "allowed": ["qwen3.6-35b-a3b"]}))
        self.assertEqual(arbeiter.Lease("http://p", "k", http=http).try_take("qwen3.6-35b-a3b", "Qwen 3.6", True), ("ok", ""))
        self.assertEqual([m for m, _ in http.calls], ["GET"], "the household's model took a lease (its window is full: it stops the voice)")
        http = FakeLease((200, {"state": "ready", "holder": "chronicle", "allowed": ["gemma-4-e4b"], "expires_at": 1796400000}))
        state, why = arbeiter.Lease("http://p", "k", http=http).try_take("qwen3.6-35b-a3b", "Qwen 3.6", True)
        self.assertEqual(state, "warten")
        self.assertIn("belegt von chronicle", why)

    def test_the_catalogue_is_the_proxys(self):
        http = FakeLease((200, {"data": [{"id": "qwen3.6-35b-a3b", "household": True}, {"id": "qwen4-35b-a3b", "short": "Qwen 4"}]}))
        self.assertEqual(list(arbeiter.catalogue("http://p/v1/models", http=http)), ["qwen3.6-35b-a3b", "qwen4-35b-a3b"])
        self.assertIsNone(arbeiter.catalogue("http://p/v1/models", http=FakeLease((0, {}))))
        self.assertEqual(arbeiter.name_of({"short": "Qwen 4", "label": "Qwen 4 35B"}, "q"), "Qwen 4")
        self.assertEqual(arbeiter.name_of(None, "q"), "q")

    def test_the_model_goes_before_the_subcommand(self):
        argv = ["-p", "qwen", "--cli", "--accept-hooks", "--toolsets", "file,terminal", "chat", "-q", "work kanban task t_1"]
        self.assertEqual(arbeiter.with_model(argv, "m")[6:9], ["-m", "m", "chat"])
        self.assertEqual(arbeiter.with_model(argv, ""), argv)
        # the dispatcher's own -m (the card's model_override) is replaced, not doubled
        theirs = ["-p", "qwen", "--cli", "-m", "gemma-4-12b", "chat", "-q", "x"]
        self.assertEqual(arbeiter.with_model(theirs, "gemma-4-12b"), ["-p", "qwen", "--cli", "-m", "gemma-4-12b", "chat", "-q", "x"])


class Bekommen(unittest.TestCase):
    """the card's model or nothing: no fallback to the household's (owner 2026-12-05)"""

    def lease(self, *answers):
        class L:
            calls = []

            def try_take(self, preset, name, household=False):
                self.calls.append(preset)
                return answers[len(self.calls) - 1] if len(self.calls) <= len(answers) else ("ok", "")
        return L()

    def test_it_waits_for_the_cards_model_and_never_takes_the_households(self):
        # Ablauf L-98
        busy = ("warten", "Wartet auf die Grafikkarte — Qwen 4, belegt von stimme bis 15:30.")
        lease, karte, slept = self.lease(busy, busy, busy), FakeKarte("qwen4-35b-a3b"), []
        self.assertEqual(arbeiter.bekommen(lease, karte, lambda: CATALOGUE, sleep=slept.append), "qwen4-35b-a3b")
        self.assertEqual(lease.calls, ["qwen4-35b-a3b"] * 4, "it asked for another model than the card's")
        self.assertEqual(len(slept), 3)
        [line] = karte.said
        self.assertTrue(line.startswith("Wartet auf die Grafikkarte — Qwen 4, belegt von stimme bis 15:30."), line)
        self.assertIn("anderes Modell", line)
        self.assertEqual(karte.blocked, [])
        src = (HERE / "brett_arbeiter.py").read_text()
        self.assertNotIn("Hausmodell", src, "the fallback to the household model is back")
        self.assertNotIn("def household(", src)

    def test_a_model_switched_while_it_waits_is_taken_at_once(self):
        lease = self.lease(("warten", "Wartet auf die Grafikkarte — Qwen 4, belegt von stimme bis 15:30."))
        karte = FakeKarte("qwen4-35b-a3b", "gemma-4-12b")
        self.assertEqual(arbeiter.bekommen(lease, karte, lambda: CATALOGUE, sleep=lambda s: None), "gemma-4-12b")
        self.assertEqual(lease.calls, ["qwen4-35b-a3b", "gemma-4-12b"])

    def test_a_model_the_box_no_longer_has_asks(self):
        # Ablauf L-97
        lease, karte = self.lease(), FakeKarte("qwen3.8-27b")
        self.assertIsNone(arbeiter.bekommen(lease, karte, lambda: CATALOGUE, sleep=lambda s: None))
        [text] = karte.blocked
        self.assertIn("hat die Box nicht mehr", text)
        self.assertEqual(lease.calls, [], "it took the GPU for a model llama does not list")

    def test_a_card_that_moved_on_ends_the_wait(self):
        karte = FakeKarte("qwen4-35b-a3b", None)
        lease = self.lease(("warten", "x"))
        self.assertIsNone(arbeiter.bekommen(lease, karte, lambda: CATALOGUE, sleep=lambda s: None))

    def test_a_long_wait_keeps_the_run_alive(self):
        busy = ("warten", "Wartet …")
        t = [0]

        def sleep(s):
            t[0] += s
        lease, karte = self.lease(*[busy] * 25), FakeKarte("qwen4-35b-a3b")
        arbeiter.bekommen(lease, karte, lambda: CATALOGUE, sleep=sleep, clock=lambda: t[0])
        self.assertGreaterEqual(karte.beats, 2, "no heartbeat: Hermes reclaims a run silent for an hour")

    def test_no_way_to_the_gpu_blocks_with_the_next_step(self):
        lease, karte = self.lease(("nie", "Für die Werkstatt ist kein Zugang zur Grafikkarte eingerichtet: Qwen 4 läuft nur mit ihr")), FakeKarte("qwen4-35b-a3b")
        self.assertIsNone(arbeiter.bekommen(lease, karte, lambda: CATALOGUE, sleep=lambda s: None))
        self.assertIn("anderes Modell", karte.blocked[0])

    def test_without_llamas_list_the_lease_decides(self):
        lease, karte = self.lease(), FakeKarte("qwen4-35b-a3b")
        self.assertEqual(arbeiter.bekommen(lease, karte, lambda: None, sleep=lambda s: None), "qwen4-35b-a3b")

    def test_a_model_too_small_for_a_worker_goes_back_to_the_lanes_once_said(self):
        # Ablauf L-158: field bug 2026-12-08, card t_37ba0950 on Gemma 4 E4B (32k) died in a second, run after run
        known = dict(CATALOGUE, **{"gemma-4-e4b": {"id": "gemma-4-e4b", "short": "Gemma 4 E4B", "ctx": 32768},
                                   "qwen4-35b-a3b": {"id": "qwen4-35b-a3b", "short": "Qwen 4", "ctx": 98304}})
        lease, karte = self.lease(), FakeKarte("gemma-4-e4b")
        self.assertEqual(arbeiter.bekommen(lease, karte, lambda: known, sleep=lambda s: None), "qwen4-35b-a3b")
        self.assertEqual(karte.set, ["qwen4-35b-a3b"])
        self.assertEqual(lease.calls, ["qwen4-35b-a3b"], "the GPU was taken for a model whose worker cannot start")
        self.assertEqual(karte.said, ["Gemma 4 E4B kann keine Aufträge bearbeiten – sein Gedächtnis ist zu klein (33k, ein "
                                      "Auftrag braucht 64k). Ich habe auf Qwen 4 zurückgestellt und starte neu."])
        self.assertEqual(karte.blocked, [])

    def test_a_lane_model_too_small_blocks_with_the_next_step(self):
        known = {"qwen4-35b-a3b": {"id": "qwen4-35b-a3b", "short": "Qwen 4", "ctx": 32768}}
        lease, karte = self.lease(), FakeKarte("qwen4-35b-a3b")
        self.assertIsNone(arbeiter.bekommen(lease, karte, lambda: known, sleep=lambda s: None))
        [text] = karte.blocked
        self.assertIn("Gedächtnis ist zu klein", text)
        self.assertIn("gib den Auftrag an Claude", text)
        self.assertEqual((lease.calls, karte.set), ([], []))
        # a window at the floor, or none listed, runs
        for ctx in (64000, None, 0):
            known = {"qwen4-35b-a3b": {"id": "qwen4-35b-a3b", "ctx": ctx}}
            self.assertEqual(arbeiter.bekommen(self.lease(), FakeKarte("qwen4-35b-a3b"), lambda: known, sleep=lambda s: None),
                             "qwen4-35b-a3b", ctx)


GEMMA = """Query: work kanban task t_37ba0950
Initializing agent...
Hermes couldn't start the model connection: Model gemma-4-e4b has a context 
window of 32,768 tokens, which is below the minimum 64,000 required by Hermes 
Agent.  Y…. Your message was not sent. Run `hermes doctor` to check the setup, 
or /model to pick a different provider.

Goodbye! ☤
"""


class Deuten(unittest.TestCase):
    """Ablauf L-158 (owner 2026-12-08: „Und Fehler muss man sauber anzeigen!“): every way a run ends without
    complete, question or block is one plain German sentence, never Hermes' words, raw JSON or „Fehler 1“"""

    def deute(self, code, tail, **kw):
        art, satz = arbeiter.deuten(code, tail, "Qwen 4", **kw)
        self.assertNotRegex(satz, r"Fehler \d|\{|\}|Traceback|ohne Abschluss, Frage oder Grund", satz)
        self.assertLess(len(satz), 400, satz)
        return art, satz

    def test_too_small(self):
        art, satz = self.deute(1, GEMMA)
        self.assertEqual(art, "fenster")
        self.assertIn("Gedächtnis ist zu klein", satz)
        self.assertEqual(arbeiter.fenster_aus(GEMMA), 32768)

    def test_model_unreachable_or_loading(self):
        for tail in ("Hermes couldn't start the model connection: Connection refused", "openai.APIConnectionError: x",
                     "Error code: 503 - {'error': {'message': 'Loading model'}}"):
            art, satz = self.deute(1, tail)
            self.assertEqual(art, "verbindung", tail)
            self.assertIn("nicht erreichbar oder lud noch", satz)
        self.assertEqual(self.deute(75, "")[0], "verbindung")   # Hermes gave up on the model (EX_TEMPFAIL)

    def test_gpu_taken_by_someone_else_says_who_and_until_when(self):
        art, satz = self.deute(1, "APIConnectionError: Connection error.", gpu={"holder": "stimme", "expires_at": 1796400000})
        self.assertEqual(art, "belegt")
        self.assertRegex(satz, r"^Qwen 4 hat die Grafikkarte verloren: stimme braucht sie gerade bis \d\d:\d\d\.")

    def test_timeout(self):
        art, satz = self.deute(1, "httpx.ReadTimeout: timed out")
        self.assertEqual(art, "zeit")
        self.assertIn("zu lange nicht geantwortet", satz)
        art, satz = self.deute(143, "", gestoppt=True)   # Hermes' time limit stopped the worker
        self.assertEqual(art, "zeit")
        self.assertIn("zu lange gebraucht", satz)

    def test_out_of_context(self):
        art, satz = self.deute(1, "Error: context_length_exceeded: the request exceeds the available context size")
        self.assertEqual(art, "kontext")
        self.assertIn("zu lang für das Gedächtnis von Qwen 4", satz)

    def test_a_site_that_refuses_names_the_site(self):
        tail = "web_extract https://m.mobile.de/fahrzeuge/details.html?id=59301563303648\nHTTP Error 403: Forbidden\n"
        art, satz = self.deute(1, tail)
        self.assertEqual(art, "verweigert")
        self.assertTrue(satz.startswith("mobile.de lässt die Box nicht hinein"), satz)
        self.assertIn("Screenshot oder Text", satz)

    def test_a_worker_in_a_circle(self):
        # owner 2026-12-23; Hermes' own words at its hard stop, wrapped as its box wraps them, after a tool's timeout
        tail = ("  ┊ 💻 $  curl x  timed out\n⚠️ Tool guardrail halted terminal: identical_call_streak_halt\n"
                "I stopped retrying because I kept\nrunning terminal 10 times without making progress.\n")
        for code in (0, 1):
            art, satz = self.deute(code, tail)
            self.assertEqual(art, "kreis")
            self.assertTrue(satz.startswith("Qwen 4 hat sich im Kreis gedreht"), satz)

    def test_a_crash(self):
        tail = 'Traceback (most recent call last):\n  File "/opt/hermes/x.py", line 3\nKeyError: \'choices\'\n'
        art, satz = self.deute(1, tail)
        self.assertEqual(art, "absturz")
        self.assertIn("abgestürzt", satz)
        self.assertEqual(self.deute(-9, "")[0], "absturz")

    def test_ended_without_a_word(self):
        art, satz = self.deute(0, "Goodbye! ☤")
        self.assertEqual(art, "ohne")
        self.assertIn("ohne fertig zu werden", satz)

    def test_unknown_says_its_last_line_short_without_json_and_where_the_log_is(self):
        tail = ("Initializing agent...\nValueError: bad tool schema {\"type\": \"function\", \"x\": 1} in /opt/hermes/src/a.py " + "x" * 200 +
                "\nGoodbye! ☤\n")
        art, satz = self.deute(2, tail, log="/auftragsbrett/kanban/boards/haus/logs/t_1.log")
        self.assertEqual(art, "unbekannt")
        self.assertTrue(satz.startswith("Der Arbeiter ist unerwartet abgebrochen – zuletzt stand da: „ValueError: bad tool schema …"), satz)
        self.assertNotIn("/opt/hermes", satz)
        self.assertTrue(satz.endswith(" Das ganze Protokoll: /auftragsbrett/kanban/boards/haus/logs/t_1.log"), satz)
        self.assertLessEqual(len(arbeiter.letzte_zeile(tail)), 100)
        self.assertEqual(arbeiter.log_pfad({"HERMES_KANBAN_WORKSPACE": "/b/haus/workspaces/t_1/"}, "t_1"), "/b/haus/logs/t_1.log")

    def test_the_old_catch_all_is_gone(self):
        self.assertFalse(hasattr(arbeiter, "ending"))
        self.assertNotIn("ohne Abschluss, Frage oder Grund", (HERE / "brett_arbeiter.py").read_text())

    def test_the_worker_output_still_reaches_the_log_and_its_tail_is_read(self):
        import io, sys as _sys
        out = io.BytesIO()
        code, tail, gestoppt = arbeiter.run_worker([_sys.executable, "-c", "import sys; print('a'); sys.stderr.write('b\\n'); sys.exit(3)"],
                                                   dict(os.environ), out=out)
        self.assertEqual((code, gestoppt), (3, False))
        self.assertEqual(sorted(tail.split()), ["a", "b"])
        self.assertEqual(sorted(out.getvalue().decode().split()), ["a", "b"])


class Ende(unittest.TestCase):
    """finish(): the gauge and, on a card of the model test, the worker's session summed up as arbeiter
    (sitzung_auszug); whatever cannot be read is „unknown“ and the card's end goes on (field bug 2026-12-06)"""

    def board(self, d, autor, meta):
        db = os.path.join(d, "kanban.db")
        c = sqlite3.connect(db)
        c.execute("CREATE TABLE task_runs (id INTEGER PRIMARY KEY, metadata TEXT)")
        c.execute("INSERT INTO task_runs VALUES (7, ?)", (json.dumps(meta),))
        c.commit()
        c.close()
        task = types.SimpleNamespace(id="t_1", status="done", current_run_id=7, created_by=autor)

        @contextlib.contextmanager
        def txn(conn):
            yield
            conn.commit()
        kb = types.SimpleNamespace(get_task=lambda conn, tid: task, write_txn=txn)

        def connect():
            c = sqlite3.connect(db)
            c.row_factory = sqlite3.Row
            return c
        return kb, connect, db

    def meta(self, db):
        return json.loads(sqlite3.connect(db).execute("SELECT metadata FROM task_runs WHERE id = 7").fetchone()[0])

    def test_an_unreadable_session_is_unknown_and_the_gauge_still_written(self):
        with tempfile.TemporaryDirectory() as d:
            prof = Path(d) / "hermes" / "profiles" / "qwen"
            prof.mkdir(parents=True)
            (prof / "state.db").write_bytes(b"")
            (prof / "state.db").chmod(0)
            (prof / "state.db").unlink() if os.geteuid() == 0 else None   # root reads anything: then it is gone
            kb, connect, db = self.board(d, "modelltest", {"worker_session_id": "s1", "sitzung_auszug": {"zuege": 1}})
            env = {"HERMES_HOME": str(prof), "BRETT_MODELLTEST": str(HERE / "modelltest")}
            self.assertFalse(arbeiter.finish(kb, connect, "t_1", "7", 0, {"benutzt": 1}, lambda sid: arbeiter.auszug_lesen(env, sid)))
            meta = self.meta(db)
            self.assertEqual(meta["kontext"], {"benutzt": 1})
            self.assertIn("unable to open database file", meta["sitzung_auszug"]["unbekannt"])   # the worker's own is gone
            self.assertEqual(meta["worker_session_id"], "s1")

    def test_only_the_model_tests_cards_and_never_an_exception(self):
        with tempfile.TemporaryDirectory() as d:
            kb, connect, db = self.board(d, "owner", {"worker_session_id": "s1"})
            arbeiter.finish(kb, connect, "t_1", "7", 0, None, lambda sid: self.fail("a household card's session was read"))
            self.assertEqual(self.meta(db), {"worker_session_id": "s1"})
        with tempfile.TemporaryDirectory() as d:   # a home without a state.db: unknown, said why
            a = arbeiter.auszug_lesen({"BRETT_MODELLTEST": d, "HERMES_HOME": d}, "s1")
            self.assertIn("unable to open database file", a["unbekannt"])
        self.assertEqual(arbeiter.state_db({"HERMES_HOME": "/h/.hermes/profiles/qwen"}), Path("/h/.hermes/profiles/qwen/state.db"))
        self.assertEqual(arbeiter.state_db({"HERMES_HOME": "/h/.hermes"}), Path("/h/.hermes/profiles/qwen/state.db"))


class Gemessen(unittest.TestCase):
    """laib#1563, the lane qwen: kanban_complete that says the Werkstatt's sessions are reachable goes through
    only on `laib status werkstatt`, quoted in its note; otherwise the worker is told to block the card."""

    CLAIM = ("Die Claude-Sitzungen homes und homes-android wurden neu gestartet und sind jetzt erreichbar. "
             "Die Fehlermeldungen zur Remote Control sind behoben.")   # card t_e4fb32a5, 2026-12-13, word for word

    def laib(self, state, *sitzungen, rc=0, out=None):
        st = {"services": [{"name": "werkstatt", "state": state, "eigenes": {"sitzungen": [
            {"name": n, "zustand": z, **({"warum": w} if w else {})} for n, z, w in sitzungen]}}]}
        asked = []

        def run(argv, **_):
            asked.append(argv)
            return subprocess.CompletedProcess(argv, rc, out if out is not None else json.dumps(st, ensure_ascii=False), "")
        return run, asked

    def test_the_incidents_words_on_a_red_check_are_held(self):
        # Ablauf L-171
        run, asked = self.laib("rot", ("homes", "nicht erreichbar", "Remote Control nicht verbunden"), ("homes-android", "erreichbar", ""))
        got = kontext.gemessen_tor("kanban_complete", {"summary": self.CLAIM, "result": self.CLAIM}, run)
        self.assertEqual(asked, [["laib", "status", "werkstatt"]])
        self.assertEqual(got["action"], "block")
        self.assertIn("kanban_block", got["message"])
        self.assertIn("laib status werkstatt: rot · 1 von 2 Claude-Sitzungen erreichbar; nicht erreichbar: homes (Remote Control nicht verbunden)", got["message"])

    def test_on_a_green_check_it_closes_quoting_the_check(self):
        run, _ = self.laib("grün", ("homes", "erreichbar", ""), ("homes-android", "erreichbar", ""))
        got = kontext.gemessen_tor("kanban_complete", {"summary": self.CLAIM, "metadata": {"x": 1}}, run)
        self.assertEqual(got, {"action": "modify", "args": {"summary": self.CLAIM + " Gemessen: laib status werkstatt: grün · 2 von 2 Claude-Sitzungen erreichbar.", "metadata": {"x": 1}}})

    def test_paused_by_a_person_counts_only_with_every_session_measured_reachable(self):
        run, _ = self.laib("pausiert", ("homes", "erreichbar", ""))
        self.assertEqual(kontext.gemessen_tor("kanban_complete", {"summary": self.CLAIM}, run)["action"], "modify")
        run, _ = self.laib("pausiert", ("homes", "nicht erreichbar", "beendet"))
        self.assertEqual(kontext.gemessen_tor("kanban_complete", {"summary": self.CLAIM}, run)["action"], "block")
        run, _ = self.laib("gelb", ("homes", "erreichbar", ""))
        self.assertEqual(kontext.gemessen_tor("kanban_complete", {"summary": self.CLAIM}, run)["action"], "block", "green, not yellow")

    def test_a_check_that_does_not_answer_is_not_green(self):
        for run, _ in (self.laib("grün", rc=1, out=""), self.laib("grün", out="kein json"), self.laib("grün")):
            got = kontext.gemessen_tor("kanban_complete", {"summary": "Remote Control ist wieder verbunden."}, run)
            self.assertEqual(got["action"], "block", got)

    def test_other_completions_and_other_calls_are_not_measured(self):
        run, asked = self.laib("rot")
        self.assertIsNone(kontext.gemessen_tor("kanban_complete", {"summary": "Das Spiel liegt unter apps.example.org/weltraum/."}, run))
        self.assertIsNone(kontext.gemessen_tor("kanban_comment", {"body": self.CLAIM}, run))
        self.assertEqual(asked, [])

    def test_the_plugin_holds_it_without_the_routing(self):
        os.environ.pop("BRETT_WEITERGEBEN_DATEI", None)
        with unittest.mock.patch.object(kontext, "werkstatt_gemessen", lambda run=None: (False, "laib status werkstatt: rot")):
            got = kontext.on_tool_call("kanban_complete", {"summary": self.CLAIM})
        self.assertEqual(got["action"], "block")


class Kontext(unittest.TestCase):
    def setUp(self):
        kontext._last.update(session=None, verdichtet_um=None)

    def test_the_last_prompt_against_the_window_and_a_compression_by_its_new_session(self):
        k = kontext.kontext({"prompt_tokens": 12000, "total_tokens": 12500}, 65536, "s1", now=0)
        self.assertEqual(k, {"benutzt": 12000, "fenster": 65536, "verdichtet_um": None})
        k = kontext.kontext({"prompt_tokens": 3000}, 65536, "s2", now=1796400000)
        self.assertEqual(k["verdichtet_um"], "2026-12-04T16:00:00Z")
        self.assertEqual(kontext.kontext({"prompt_tokens": 3500}, 65536, "s2")["verdichtet_um"], "2026-12-04T16:00:00Z")

    def test_written_into_the_run_beside_what_the_worker_wrote(self):
        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, "kanban.db")
            c = sqlite3.connect(db)
            c.execute("CREATE TABLE task_runs (id INTEGER PRIMARY KEY, metadata TEXT)")
            c.execute("INSERT INTO task_runs VALUES (1, ?)", (json.dumps({"wahl": ["ja", "nein"]}),))
            c.commit()
            c.close()
            self.assertTrue(kontext.schreiben(db, "1", {"benutzt": 1, "fenster": 2, "verdichtet_um": None}))
            self.assertFalse(kontext.schreiben(db, "2", {}))
            meta = json.loads(sqlite3.connect(db).execute("SELECT metadata FROM task_runs WHERE id = 1").fetchone()[0])
            self.assertEqual(meta, {"wahl": ["ja", "nein"], "kontext": {"benutzt": 1, "fenster": 2, "verdichtet_um": None}})

    def test_a_question_after_an_answer_is_not_a_loop(self):
        """Hermes sends a card to triage on the second block of one kind after an unblock"""
        self.assertEqual(kontext.art(None, None), "needs_input")
        self.assertEqual(kontext.art("needs_input", None), None)
        self.assertEqual(kontext.art("needs_input", "needs_input"), None)
        self.assertEqual(kontext.art(None, "needs_input"), "needs_input")
        self.assertEqual(kontext.art("capability", "needs_input"), "needs_input")
        self.assertEqual(kontext.art("dependency", "dependency"), "dependency")
        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, "kanban.db")
            c = sqlite3.connect(db)
            c.execute("CREATE TABLE tasks (id TEXT PRIMARY KEY, block_kind TEXT)")
            c.execute("INSERT INTO tasks VALUES ('t_1', 'needs_input')")
            c.commit()
            c.close()
            old = {k: os.environ.get(k) for k in ("HERMES_KANBAN_DB", "HERMES_KANBAN_TASK")}
            os.environ.update(HERMES_KANBAN_DB=db, HERMES_KANBAN_TASK="t_1")
            try:
                self.assertEqual(kontext.on_tool_call(tool_name="kanban_block", args={"reason": "?", "kind": "needs_input"}),
                                 {"action": "modify", "args": {"kind": None}})
                self.assertIsNone(kontext.on_tool_call(tool_name="kanban_block", args={"reason": "?", "kind": "capability"}))
                self.assertIsNone(kontext.on_tool_call(tool_name="terminal", args={"command": "ls"}))
                os.environ["HERMES_KANBAN_TASK"] = "t_nope"
                self.assertIsNone(kontext.on_tool_call(tool_name="kanban_block", args={"reason": "?"}))
            finally:
                for k, v in old.items():
                    os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)

    def karte(self, d):
        """a board with one card t_1, run 7 started at T; zeile(author, at, body) adds a comment"""
        db = os.path.join(d, "kanban.db")
        c = sqlite3.connect(db)
        c.execute("CREATE TABLE tasks (id TEXT PRIMARY KEY, block_kind TEXT)")
        c.execute("CREATE TABLE task_comments (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT, author TEXT, body TEXT, created_at INTEGER)")
        c.execute("CREATE TABLE task_runs (id INTEGER PRIMARY KEY, started_at INTEGER, metadata TEXT)")
        c.execute("INSERT INTO tasks VALUES ('t_1', NULL)")
        c.execute("INSERT INTO task_runs VALUES (7, ?, ?)", (self.T, json.dumps({"kontext": {"benutzt": 1}})))
        c.commit()
        n = iter(range(1000))

        def zeile(author, at, body=None):
            c.execute("INSERT INTO task_comments (task_id, author, body, created_at) VALUES ('t_1', ?, ?, ?)",
                      (author, body or "Zeile %d: %s" % (next(n), "abcdefghij"[next(n) % 10] * 30), self.T + at))
            c.commit()
        return db, c, zeile

    T = 1796400000

    @contextlib.contextmanager
    def worker(self, db):
        old = {k: os.environ.get(k) for k in ("HERMES_KANBAN_DB", "HERMES_KANBAN_TASK", "HERMES_KANBAN_RUN_ID")}
        os.environ.update(HERMES_KANBAN_DB=db, HERMES_KANBAN_TASK="t_1", HERMES_KANBAN_RUN_ID="7")
        eigen, kontext.eigen = kontext.eigen, lambda: "qwen"
        try:
            yield
        finally:
            kontext.eigen = eigen
            for k, v in old.items():
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)

    def test_the_interim_schedule_backs_off_to_every_five_minutes(self):
        """owner 2026-12-06: 1, 3, 6, 10, 15, 20, 25 … minutes after his last line"""
        # Ablauf L-111
        self.assertEqual([kontext.schwelle(n) for n in range(1, 10)], [1, 3, 6, 10, 15, 20, 25, 30, 35])
        self.assertTrue(kontext.zwischenstand_erlaubt(0, 0), "the answer to his line, at once")
        self.assertFalse(kontext.zwischenstand_erlaubt(0.99, 1))
        self.assertTrue(kontext.zwischenstand_erlaubt(1, 1))
        self.assertFalse(kontext.zwischenstand_erlaubt(2.9, 2))
        self.assertTrue(kontext.zwischenstand_erlaubt(3, 2))
        self.assertFalse(kontext.zwischenstand_erlaubt(9.9, 4))
        self.assertTrue(kontext.zwischenstand_erlaubt(10, 4))
        for n in range(5, 40):   # the steady phase: one every 5 minutes, never sooner
            self.assertEqual(kontext.schwelle(n) - kontext.schwelle(n - 1), 5, n)
            self.assertFalse(kontext.zwischenstand_erlaubt(kontext.schwelle(n) - 0.01, n))
            self.assertTrue(kontext.zwischenstand_erlaubt(kontext.schwelle(n), n))

    def test_a_worker_comments_by_the_schedule_and_the_owner_resets_it(self):
        """card t_191a2533, 2026-12-06: seven near-identical status comments in a row; then the owner: no
        20 minutes without an interim either"""
        with tempfile.TemporaryDirectory() as d:
            db, c, zeile = self.karte(d)
            with self.worker(db):
                comment = lambda at, **a: kontext.kommentar(
                    db, "t_1", dict({"body": "Zwischenstand: Befund Nummer %d, %s" % (at, "xyzuvw"[at % 6] * 40)}, **a), now=self.T + at)
                zeile("hausmodell", -600)
                zeile("du", -300)                       # the Besprechung, before the run
                zeile("werkstatt", 5)
                self.assertIsNone(comment(10), "the first comment of a run")
                zeile("qwen", 10)
                refused = comment(20)
                self.assertEqual(refused["action"], "block")
                self.assertIn("kanban_complete", refused["message"])
                self.assertIn("in 1 Minute(n)", refused["message"])
                self.assertIsNone(comment(20, task_id="t_2"), "another card is the handoff channel")
                # 1, 3, 6, 10 minutes after the run's start (the Besprechung's line is older), then every 5
                for blocked, allowed in ((59, 60), (179, 180), (359, 360), (599, 600), (899, 900), (1199, 1200), (1499, 1500)):
                    self.assertEqual(comment(blocked)["action"], "block", blocked)
                    self.assertIsNone(comment(allowed), allowed)
                    zeile("qwen", allowed)
                # the owner's line resets the schedule: an answer at once, the next a minute later
                zeile("du", 1510)
                self.assertIsNone(comment(1515), "the answer to his line")
                zeile("qwen", 1515)
                self.assertIn("in 1 Minute(n)", comment(1530)["message"])
                self.assertIsNone(comment(1570))
                zeile("qwen", 1570)
                self.assertIn("in 2 Minute(n)", comment(1600)["message"])
                self.assertIsNone(kontext.on_tool_call(tool_name="kanban_block", args={"reason": "?", "kind": "needs_input"}),
                                  "a block after the comment")
                kontext.eigen = lambda: ""
                self.assertIsNone(comment(1600), "an unknown worker is let through")
                kontext.eigen = lambda: "qwen"
                c.execute("DROP TABLE task_comments")
                c.commit()
                self.assertIsNone(comment(1600), "a board that cannot be read never stops the turn")
            c.close()

    def test_an_interim_that_says_it_again_is_refused_at_any_time(self):
        with tempfile.TemporaryDirectory() as d:
            db, c, zeile = self.karte(d)
            with self.worker(db):
                zeile("du", 0)
                zeile("qwen", 30, "Zwischenstand: Ich lese die Logs von werkstatt und suche den Fehler.")
                again = kontext.kommentar(db, "t_1", {"body": "Zwischenstand: ich lese die Logs von Werkstatt und suche den Fehler!"},
                                          now=self.T + 3000)
                self.assertEqual(again["action"], "block")
                self.assertIn("schon auf der Karte", again["message"])
                zeile("du", 3001)
                self.assertEqual(kontext.kommentar(db, "t_1", {"body": "Ich lese die Logs von werkstatt und suche den Fehler."},
                                                   now=self.T + 3002)["action"], "block", "not even as an answer")
                self.assertIsNone(kontext.kommentar(db, "t_1", {"body": "Zwischenstand: der Fehler kommt vom DNS des Routers."},
                                                    now=self.T + 3002))
            c.close()

    def test_the_live_line_is_a_fixed_word_for_each_tool_never_a_path_or_a_value(self):
        cases = {
            ("terminal", "laib logs werkstatt"): "liest die Logs von werkstatt",
            ("terminal", "laib logs --lines 50 werkstatt"): "liest die Logs von werkstatt",
            ("terminal", "cd /workspace && laib journal --since 1h"): "sieht im Tagebuch nach",
            ("terminal", "laib propose --set services/x/values.yml:K=V 'grund'"): "schreibt den Vorschlag",
            ("terminal", "laib status"): "sieht nach, wie es der Box geht",
            ("terminal", "laib template lint templates/homes"): "prüft die Vorlage",
            ("terminal", "laib restart werkstatt"): "fragt Laib",
            ("terminal", "timeout 600 go test ./..."): "lässt die Tests laufen",
            ("terminal", "python3 -m unittest werkstatt/tests/test_brett0038.py"): "lässt die Tests laufen",
            ("terminal", 'git -C "$HERMES_KANBAN_WORKSPACE/homes" commit -m "fix: x"'): "hält die Änderung fest",
            ("terminal", "gh pr create --title x --body y"): "öffnet den Pull Request",
            ("terminal", "scripts/ratchet.py"): "lässt die Prüfungen des Repos laufen",
            ("terminal", "rg -n foo internal/"): "sieht sich Dateien an",
            ("terminal", "rm -rf build"): "führt einen Befehl aus",
            ("terminal", ""): "führt einen Befehl aus",
            ("terminal", "laib 'unclosed"): "fragt Laib",
            ("skill_view", "pruefung-bauen"): "lädt den Skill pruefung-bauen",
            ("skills_list", None): "sieht nach, welche Skills es gibt",
            ("read_file", "/etc/shadow"): "liest eine Datei",
            ("patch", "/workspace/homes/x.go"): "ändert eine Datei",
            ("kanban_show", None): "liest den Auftrag",
            ("kanban_complete", "geheim"): "schließt den Auftrag ab",
            ("kanban_link", None): "arbeitet am Auftragsbrett",
            ("web_search", "anything"): "arbeitet mit einem Werkzeug",
        }
        for (tool, arg), want in cases.items():
            args = {"terminal": {"command": arg}, "skill_view": {"name": arg}}.get(tool, {"path": arg, "summary": arg})
            self.assertEqual(kontext.schritt(tool, args), want, (tool, arg))
        self.assertIsNone(kontext.schritt("kanban_heartbeat", {}), "a heartbeat is no step")
        # what is not a name never reaches the line: paths, a token, a command's output
        leaks = ["/etc/passwd", "../etc", "ghp_0123456789abcdefABCDEF", "$(cat /run/laib/token)", "Bearer x", "A" * 60, "x y"]
        for v in leaks:
            for call in (("terminal", {"command": "laib logs %s" % shlex_quote(v)}), ("terminal", {"command": "laib template " + v}),
                         ("skill_view", {"name": v}), ("terminal", {"command": "TOKEN=%s laib inspect %s" % (v, v)})):
                text = kontext.schritt(*call)
                self.assertNotIn(v, text, call)
                self.assertNotIn("/", text, call)

    def test_the_live_line_goes_into_the_running_run_each_step_overwriting_the_last(self):
        # Ablauf L-111
        with tempfile.TemporaryDirectory() as d:
            db, c, zeile = self.karte(d)
            kontext._stand.update(run=None, schritte=0)
            with self.worker(db):
                meta = lambda: json.loads(c.execute("SELECT metadata FROM task_runs WHERE id = 7").fetchone()[0])
                self.assertNotIn("stand", meta(), "idle: no line before the first step")
                kontext.on_tool_call(tool_name="kanban_show", args={})
                self.assertEqual(meta()["stand"]["text"], "liest den Auftrag")
                self.assertEqual(meta()["stand"]["schritte"], 1)
                self.assertRegex(meta()["stand"]["seit"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
                kontext.on_tool_call(tool_name="kanban_heartbeat", args={})
                kontext.on_tool_call(tool_name="terminal", args={"command": "laib logs werkstatt"})
                self.assertEqual(meta()["stand"]["text"], "liest die Logs von werkstatt")
                self.assertEqual(meta()["stand"]["schritte"], 2, "the heartbeat is not counted")
                self.assertEqual(meta()["kontext"], {"benutzt": 1}, "the gauge stays beside it")
                zeile("du", int(time.time()) - self.T - 20)
                zeile("qwen", int(time.time()) - self.T - 10)
                refused = kontext.on_tool_call(tool_name="kanban_comment", args={"body": "Stand 2"})
                self.assertEqual(refused["action"], "block", "the guard still holds")
                self.assertEqual(meta()["stand"], dict(meta()["stand"], text="schreibt auf die Karte", schritte=3),
                                 "a refused comment is a step too")
                self.assertEqual(c.execute("SELECT COUNT(*) FROM task_comments").fetchone()[0], 2, "the line is never a comment")
                os.environ["HERMES_KANBAN_RUN_ID"] = "8"   # the next run counts from one; a run that is gone is no error
                self.assertIsNone(kontext.on_tool_call(tool_name="read_file", args={"path": "/x"}))
                self.assertEqual(kontext._stand["schritte"], 1)
            c.close()

    def test_outside_a_worker_it_does_nothing(self):
        env = {k: os.environ.pop(k) for k in ("HERMES_KANBAN_DB", "HERMES_KANBAN_RUN_ID") if k in os.environ}
        try:
            self.assertIsNone(kontext.on_api_response(usage={"prompt_tokens": 1}, context_length=2, session_id="s"))
        finally:
            os.environ.update(env)


if __name__ == "__main__":
    unittest.main()

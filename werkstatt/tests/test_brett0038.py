"""ADR 0038: the Auftragsbrett's side in the Werkstatt, without Hermes.

werkstatt-brett (brett.py) shares the board folder between Hermes' uid 10000
and dev and renders the dispatcher's home and the lane qwen;
werkstatt-brett-arbeiter (brett_arbeiter.py) takes the GPU lease for a
worker on the card's own model, waits for it (never the household's instead), and
ends a run the worker left open; laib-kontext (brett_kontext.py) writes how
full the card's context is. Against Hermes' own board, dispatcher and
notifier: test_brett_hermes0038.py."""
import contextlib, importlib.util, json, os, re, sqlite3, stat, tempfile, types, unittest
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
            left = brett.teilen(root, os.getgid())
            self.assertEqual(left, [])
            for p in [root, root / "kanban", db]:
                st = os.stat(p)
                self.assertEqual(st.st_gid, os.getgid(), p)
                self.assertTrue(st.st_mode & stat.S_IWGRP, "%s is not writable by the group: the Bote could not write it" % p)
            for p in [root, root / "kanban", root / "kanban" / "boards" / "haus"]:
                self.assertTrue(os.stat(p).st_mode & stat.S_ISGID, "%s does not give its group to new files" % p)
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
                     "Zwischenstände schreibst du nie als Kommentar", "einmal je Zeile von ihm", "Wiederhol nichts",
                     'letzten Zeile wahl: ["…", "…"]'):
            self.assertIn(must, soul)
        self.assertIn((HERE / "guide" / "AGENTS.md").read_text().strip()[:200], soul, "the worker does not get the Werkstatt's guide")
        self.assertIn("- Erst die Entscheidung, dann die Folgen.", soul, "laib#1347: the worker does not get the knowledge")
        self.assertTrue((q / "skills" / "laib" / "a-probe-that-cannot-fail-is-not-a-check" / "SKILL.md").exists())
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
        self.assertLess(src.index("        profil("), src.index("code = run_worker("), "the window is rendered after the worker started")

    def test_a_cards_frame_is_rendered_for_its_worker_only(self):
        # werkstatt modelltest's A/B: a frame beside the card's folder takes a skill away or switches thinking;
        # nothing else of it reaches the config, and a card without one renders the lane as it is
        env = {"HERMES_HOME": str(self.d / "home"), "MODEL_URL": "http://p/v1"}
        cfg = self.d / "home" / "profiles" / "qwen" / "config.yaml"
        brett.profil(dict(env, BRETT_RAHMEN=json.dumps({"ohne_skills": ["am-i-right-and-am-i-done", "x; rm -rf /"],
                                                         "denken": True, "model": {"default": "anderes"}})), ask=lambda u, k: {"m": 65536})
        text = cfg.read_text()
        self.assertIn('skills:\n  disabled: ["am-i-right-and-am-i-done"]\n', text)
        self.assertRegex(text, r'models:\n      "m": \{context_length: 65536\}\n    extra_body: \{chat_template_kwargs: \{enable_thinking: true\}\}\n')
        self.assertNotIn("rm -rf", text)
        self.assertNotIn("anderes", text)
        brett.profil(dict(env, BRETT_RAHMEN=json.dumps({"denken": False})), ask=lambda u, k: {"m": 65536})
        self.assertIn("enable_thinking: false", cfg.read_text())
        self.assertNotIn("skills:", cfg.read_text())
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


class FakeLease:
    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, url, method="GET", key="", body=None, timeout=15):
        self.calls.append((method, body))
        return self.answers.pop(0) if self.answers else (200, {})


class FakeKarte:
    """the card as bekommen() sees it: its model per look, what was said and blocked"""

    def __init__(self, *models):
        self.models, self.said, self.blocked, self.beats = list(models), [], [], 0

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

    def test_the_autoloops_window_is_not_switched_to_another_model(self):
        http = FakeLease((200, {"state": "ready", "holder": "werkstatt", "model": "full", "alias": "qwen3.8-27b"}))
        state, why = arbeiter.Lease("http://p", "k", http=http).try_take("qwen4-35b-a3b", "Qwen 4")
        self.assertEqual(state, "warten")
        self.assertIn("pi in der Werkstatt", why)
        self.assertEqual([m for m, _ in http.calls], ["GET"], "a POST would have switched pi's model")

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

    def test_an_open_run_ends_with_a_reason_and_a_next_step(self):
        text = arbeiter.ending(0)
        self.assertIn("ohne Ergebnis", text)
        self.assertIn("Nächster Schritt", text)
        self.assertIn("Fehler 3", arbeiter.ending(3))
        self.assertIn("Sprachmodell nicht antwortete", arbeiter.ending(75))   # measured: a worker whose model is gone exits 75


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

    def test_a_worker_comments_once_per_line_of_the_owner(self):
        """card t_191a2533, 2026-12-06: seven near-identical status comments in a row; the second is refused"""
        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, "kanban.db")
            c = sqlite3.connect(db)
            c.execute("CREATE TABLE tasks (id TEXT PRIMARY KEY, block_kind TEXT)")
            c.execute("CREATE TABLE task_comments (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT, author TEXT, body TEXT, created_at INTEGER)")
            c.execute("INSERT INTO tasks VALUES ('t_1', NULL)")
            c.commit()

            def zeile(author):
                c.execute("INSERT INTO task_comments (task_id, author, body, created_at) VALUES ('t_1', ?, 'x', 0)", (author,))
                c.commit()

            old = {k: os.environ.get(k) for k in ("HERMES_KANBAN_DB", "HERMES_KANBAN_TASK")}
            os.environ.update(HERMES_KANBAN_DB=db, HERMES_KANBAN_TASK="t_1")
            eigen, kontext.eigen = kontext.eigen, lambda: "qwen"
            try:
                comment = lambda **a: kontext.on_tool_call(tool_name="kanban_comment", args=dict({"body": "Stand"}, **a))
                zeile("du")
                zeile("hausmodell")
                zeile("werkstatt")
                self.assertIsNone(comment(), "the first comment of a run")
                zeile("qwen")
                refused = comment()
                self.assertEqual(refused["action"], "block")
                self.assertIn("kanban_complete", refused["message"])
                self.assertIsNone(comment(task_id="t_2"), "another card is the handoff channel")
                self.assertEqual(comment(task_id="t_1")["action"], "block")
                zeile("du")
                self.assertIsNone(comment(), "an answer to the owner's new line")
                zeile("qwen")
                self.assertIsNone(kontext.on_tool_call(tool_name="kanban_block", args={"reason": "?", "kind": "needs_input"}),
                                  "a block after the comment")
                kontext.eigen = lambda: ""
                self.assertIsNone(comment(), "an unknown worker is let through")
                kontext.eigen = lambda: "qwen"
                c.execute("DROP TABLE task_comments")
                c.commit()
                self.assertIsNone(comment(), "a board that cannot be read never stops the turn")
            finally:
                c.close()
                kontext.eigen = eigen
                for k, v in old.items():
                    os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)

    def test_outside_a_worker_it_does_nothing(self):
        env = {k: os.environ.pop(k) for k in ("HERMES_KANBAN_DB", "HERMES_KANBAN_RUN_ID") if k in os.environ}
        try:
            self.assertIsNone(kontext.on_api_response(usage={"prompt_tokens": 1}, context_length=2, session_id="s"))
        finally:
            os.environ.update(env)


if __name__ == "__main__":
    unittest.main()

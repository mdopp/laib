"""ADR 0038: the Auftragsbrett's side in the Werkstatt, without Hermes.

werkstatt-brett (brett.py) shares the board folder between Hermes' uid 10000
and dev and renders the dispatcher's home and the lane qwen;
werkstatt-brett-arbeiter (brett_arbeiter.py) takes the GPU lease for a
worker, falls back to the household preset with a sentence on the card, and
ends a run the worker left open; laib-kontext (brett_kontext.py) writes how
full the card's context is. Against Hermes' own board, dispatcher and
notifier: test_brett_hermes0038.py."""
import importlib.util, json, os, re, sqlite3, stat, tempfile, unittest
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
            b = brett.BRETT / "kanban" / "boards" / "haus"
            b.mkdir(parents=True)
            (b / "board.json").write_text("{}")
            (b / "kanban.db").write_bytes(b"")
            os.chmod(b / "kanban.db", 0o644)

    def test_the_dispatcher_and_the_lane_qwen_are_rendered_and_the_board_made_once(self):
        env = {"HERMES_HOME": str(self.d / "home"), "MODEL_URL": "http://host.containers.internal:11435/v1", "MODEL_KEY": "k3y"}
        for _ in range(2):
            home = brett.einrichten(env, run=self.run_fake)
        self.assertEqual([c[:3] for c in self.calls], [["profile", "create", "qwen"], ["kanban", "boards", "create"]], "made again on a restart")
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
        for must in ("kanban_complete", "kanban_block", "kanban_comment", "wahl:", "worktree", "Daten der Familie", "laib propose"):
            self.assertIn(must, soul)
        self.assertIn((HERE / "guide" / "AGENTS.md").read_text().strip()[:200], soul, "the worker does not get the Werkstatt's guide")
        self.assertTrue((q / "skills" / "laib" / "a-probe-that-cannot-fail-is-not-a-check" / "SKILL.md").exists())
        self.assertEqual((q / "plugins" / "laib-kontext" / "__init__.py").read_text(), (HERE / "brett_kontext.py").read_text())
        self.assertTrue((brett.BRETT / "kanban" / "boards" / "haus" / "kanban.db").stat().st_mode & stat.S_IWGRP,
                        "the new board's database is not the group's: the Bote could not file a card")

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


class Lease(unittest.TestCase):
    def test_qwen4_under_the_werkstatts_lease_renewed_and_given_back(self):
        http = FakeLease((200, {"state": "none", "holder": ""}), (200, {"state": "ready", "renew_after": 0}))
        lease = arbeiter.Lease("http://p/api/model-lease", "k", http=http)
        self.assertEqual(lease.take("qwen4-35b-a3b"), (True, ""))
        self.assertEqual(http.calls[1], ("POST", {"model": "qwen4-35b-a3b", "ttl_s": 3600, "holder": "werkstatt"}))
        lease.give_back()
        self.assertEqual(http.calls[-1], ("DELETE", {"holder": "werkstatt"}))

    def test_a_card_someone_else_holds_is_a_sentence_and_no_lease(self):
        # Ablauf L-93
        http = FakeLease((200, {"state": "ready", "holder": "stimme"}), (409, {"holder": "stimme", "expires_at": 1796400000}))
        lease = arbeiter.Lease("http://p", "k", http=http)
        ok, why = lease.take("qwen4-35b-a3b")
        self.assertFalse(ok)
        self.assertIn("belegt (stimme, bis ", why)
        lease.give_back()
        self.assertNotIn("DELETE", [m for m, _ in http.calls], "gave back a lease it did not hold")

    def test_the_autoloops_window_is_not_switched_to_another_model(self):
        http = FakeLease((200, {"state": "ready", "holder": "werkstatt", "model": "qwen3.8-27b"}))
        ok, why = arbeiter.Lease("http://p", "k", http=http).take("qwen4-35b-a3b")
        self.assertFalse(ok)
        self.assertIn("pi", why)
        self.assertEqual([m for m, _ in http.calls], ["GET"], "a POST would have switched pi's model")

    def test_a_loading_model_is_waited_for(self):
        http = FakeLease((200, {"state": "none"}), (202, {"retry_after": 5}), (200, {"state": "preparing"}), (200, {"state": "ready", "renew_after": 0}))
        slept = []
        ok, _ = arbeiter.Lease("http://p", "k", http=http, sleep=slept.append).take("qwen4-35b-a3b")
        self.assertTrue(ok)
        self.assertEqual(slept, [5, 30])

    def test_no_lease_configured_says_so(self):
        ok, why = arbeiter.Lease("", "").take("x")
        self.assertFalse(ok)
        self.assertIn("kein Zugang zur Grafikkarte", why)

    def test_the_household_preset_is_the_proxys_first(self):
        http = FakeLease((200, {"data": [{"id": "qwen3.6-35b-a3b"}, {"id": "qwen4-35b-a3b"}]}))
        self.assertEqual(arbeiter.household("http://p/v1/models", http=http), "qwen3.6-35b-a3b")
        self.assertEqual(arbeiter.household("http://p/v1/models", http=FakeLease((0, {}))), "")

    def test_the_model_goes_before_the_subcommand(self):
        argv = ["-p", "qwen", "--cli", "--accept-hooks", "--toolsets", "file,terminal", "chat", "-q", "work kanban task t_1"]
        self.assertEqual(arbeiter.with_model(argv, "m")[6:9], ["-m", "m", "chat"])
        self.assertEqual(arbeiter.with_model(argv, ""), argv)

    def test_an_open_run_ends_with_a_reason_and_a_next_step(self):
        text = arbeiter.ending(0)
        self.assertIn("ohne Ergebnis", text)
        self.assertIn("Nächster Schritt", text)
        self.assertIn("Fehler 3", arbeiter.ending(3))
        self.assertIn("Sprachmodell nicht antwortete", arbeiter.ending(75))   # measured: a worker whose model is gone exits 75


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

    def test_outside_a_worker_it_does_nothing(self):
        env = {k: os.environ.pop(k) for k in ("HERMES_KANBAN_DB", "HERMES_KANBAN_RUN_ID") if k in os.environ}
        try:
            self.assertIsNone(kontext.on_api_response(usage={"prompt_tokens": 1}, context_length=2, session_id="s"))
        finally:
            os.environ.update(env)


if __name__ == "__main__":
    unittest.main()

"""ADR 0038 against Hermes itself: the board, the Bote's card, the nudge, the end of a run.

Runs with Hermes' own Python, where hermes_cli imports: CI runs it in the
image the Bote pins (templates/bote values.example.yml HERMES_IMAGE, the
tag the Werkstatt installs), HERMES_SRC=/opt/hermes. Elsewhere it is
skipped. Nothing here is a fake of Hermes: werkstatt-brett makes the board
with Hermes' CLI, laib-auftrag files into it with kanban_db, Hermes'
notifier claims the events, and its formatter renders them with the
locales overlay pre-start writes.

What it shows (the ADR's open points, read in the code, now run):
- the board folder works for two writers: the database is the group's
  after werkstatt-brett, and the -wal and -shm a writer with umask 022 (the
  Bote) makes take the database's group-writable mode;
- a gateway without a messaging adapter (the Werkstatt's, which owns the
  dispatcher) claims no nudge, the Bote's gateway claims the card's;
- the nudge is one line with the card's link;
- a run the worker left open is blocked with its reason, and the context
  gauge survives Hermes replacing the run's metadata on complete and block;
- Besprechung (owner 2026-12-05): a card filed from Signal waits in triage,
  the Werkstatt's dispatcher neither spawns nor decomposes it (its config
  turns auto_decompose off, read by Hermes' own resolver), „Los“ sends it
  to work, and „Anhalten“ stops a running worker and leaves the card the
  owner's, not blocked.
"""
import asyncio, importlib.util, json, os, shutil, stat, subprocess, sys, tempfile, types, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
REPO = HERE.parent
if os.environ.get("HERMES_SRC"):
    sys.path.insert(0, os.environ["HERMES_SRC"])
try:
    from hermes_cli import kanban_db as kb, kanban_db_connect as kbc, kanban_db_notify as kbn
except ImportError:   # not Hermes' Python
    if os.environ.get("BRETT_HERMES_PFLICHT"):   # CI: a skip there would be a check that cannot fail
        raise
    kb = None


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ADMIN = "+4917000000001"


@unittest.skipIf(kb is None, "Hermes is not importable here (CI runs this in the Bote's Hermes image)")
class Brett(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        self.env = dict(os.environ)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(self.env)))
        self.addCleanup(os.umask, os.umask(0o002))
        os.environ.update(HOME=str(self.d), HERMES_KANBAN_HOME=str(self.d / "brett"), HERMES_KANBAN_BOARD="haus",
                          HERMES_HOME=str(self.d / "werkstatt"))
        for k in ("HERMES_KANBAN_DB", "HERMES_KANBAN_TASK", "HERMES_KANBAN_RUN_ID"):
            os.environ.pop(k, None)
        shim = self.d / "hermes"
        shim.write_text("#!/bin/sh\nexec %s -m hermes_cli.main \"$@\"\n" % sys.executable)
        shim.chmod(0o755)
        if os.environ.get("HERMES_SRC"):
            os.environ["PYTHONPATH"] = os.environ["HERMES_SRC"]
        self.brett = load("brett", HERE / "brett.py")
        self.brett.BRETT, self.brett.GID, self.brett.HERMES = self.d / "brett", os.getgid(), str(shim)
        self.brett.GUIDE, self.brett.KONTEXT = HERE / "guide", HERE / "brett_kontext.py"
        self.brett.einrichten(dict(os.environ, MODEL_URL="http://127.0.0.1:1/v1"))
        self.db = self.d / "brett" / "kanban" / "boards" / "haus" / "kanban.db"

    def bote(self):
        """the Bote's home as pre-start and post-deploy leave it, and its plugin"""
        data = self.d / "bote-data"
        if not shutil.which("python3"):   # Hermes' image has python only; pre-start's snippets are stdlib
            (self.d / "bin").mkdir(exist_ok=True)
            os.symlink(sys.executable, self.d / "bin" / "python3")
            os.environ["PATH"] = "%s:%s" % (self.d / "bin", os.environ.get("PATH", ""))
        env = dict(os.environ, LAIB_DATA_DIR=str(data), SIGNAL_ACCOUNT="+4900000001", MATRIX_HOMESERVER="", TELEGRAM_ALLOWED_USERS="",
                   DISCORD_ALLOWED_USERS="", LAIB_SECRET_BOTE_LAIB_TOKEN="x", LAIB_DOMAIN="example.org")
        p = subprocess.run(["bash", str(REPO / "templates/bote/pre-start")], env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        home = data / "bote" / "hermes"
        (home / "personen.json").write_text(json.dumps({"signal:" + ADMIN: "michael"}))
        (home / "auftrag-admins.json").write_text(json.dumps({"admins": ["signal:" + ADMIN]}))
        os.environ.update(HERMES_HOME=str(home), AUFTRAG_LINK="https://www.example.org/auftraege")
        return load("auftrag_plugin", REPO / "templates/bote/auftrag_plugin.py")

    SOURCE = {"platform": "signal", "user_id": ADMIN, "chat_id": ADMIN, "chat_type": "dm"}

    def file_card(self, wort="Auftrag sofort:"):
        plugin = self.plugin = getattr(self, "plugin", None) or self.bote()
        os.umask(0o022)   # the Bote's gateway: not this repo's umask
        res = asyncio.run(plugin.on_admitted(text=wort + " Bau ein Weltraumspiel\nmit Sternen", source=self.SOURCE))
        tid = res["reply"].split()[1]
        self.assertTrue(tid.startswith("t_"), res)
        return tid

    def test_a_skill_taken_away_is_neither_offered_nor_loadable_and_one_named_on_the_card_is_preloaded(self):
        # werkstatt modelltest's A/B, read by Hermes' own code in the lane's home as werkstatt-brett renders it:
        # the frame's skill is out of the worker's skill index and refused when asked for; without a frame it is
        # offered; a card's --skill is preloaded into the worker; thinking reaches llama as chat_template_kwargs
        name = "fertig-pruefen"
        prof = self.d / "werkstatt" / "profiles" / "qwen"
        probe = (
            "import json, os\n"
            "from agent.skill_utils import get_disabled_skill_names\n"
            "from agent.prompt_builder import build_skills_system_prompt\n"
            "from agent.skill_commands import build_preloaded_skills_prompt\n"
            "from agent.agent_init import _custom_provider_extra_body_for_agent\n"
            "from hermes_cli.config import load_config_readonly\n"
            "cfg = load_config_readonly()\n"
            "index = build_skills_system_prompt(available_tools={'skill_view', 'skills_list'}, available_toolsets={'skills'})\n"
            "pre, geladen, fehlt = build_preloaded_skills_prompt([%r])\n"
            "eb = _custom_provider_extra_body_for_agent(provider='custom', model='m', base_url=cfg['model']['base_url'],"
            " custom_providers=cfg.get('custom_providers') or [])\n"
            "print(json.dumps({'aus': sorted(get_disabled_skill_names()), 'angeboten': %r in index,"
            " 'andere': 'pruefung-bauen' in index, 'geladen': geladen, 'text': 'Done means' in pre,"
            " 'extra': eb}))\n" % (name, name))

        def hermes_sieht(rahmen):
            env = dict(os.environ, MODEL_URL="http://127.0.0.1:1/v1")
            if rahmen is not None:
                env["BRETT_RAHMEN"] = json.dumps(rahmen)
            self.brett.profil(env, ask=lambda u, k: {"m": 65536})
            p = subprocess.run([sys.executable, "-c", probe], env=dict(os.environ, HERMES_HOME=str(prof)),
                               capture_output=True, text=True, timeout=120)
            self.assertEqual(p.returncode, 0, p.stderr[-2000:])
            return json.loads(p.stdout.strip().splitlines()[-1])

        ohne = hermes_sieht({"ohne_skills": [name], "denken": True})
        self.assertEqual(ohne["aus"], [name])
        self.assertFalse(ohne["angeboten"], "the skill taken away is still in the worker's index")
        self.assertTrue(ohne["andere"], "the other skills went with it")
        self.assertEqual(ohne["geladen"], [], "a skill taken away was loaded anyway")
        self.assertEqual(ohne["extra"], {"chat_template_kwargs": {"enable_thinking": True, "reasoning_effort": "max"}})
        stufe = hermes_sieht({"denken": True, "budget": 1024})   # a thinking level: its budget reaches llama too
        self.assertEqual(stufe["extra"], {"chat_template_kwargs": {"enable_thinking": True, "reasoning_effort": "low"},
                                          "reasoning_budget_tokens": 1024})   # the level as effort too (Inkling 2)
        mit = hermes_sieht(None)   # the lane as it is: offered, and a card's --skill preloads it
        self.assertEqual(mit["aus"], [])
        self.assertTrue(mit["angeboten"], "the guide's skill is not offered to the worker")
        self.assertEqual(mit["geladen"], [name])
        self.assertTrue(mit["text"], "the preloaded skill's text is not in the worker's prompt")
        self.assertIsNone(mit["extra"], "thinking is switched without a frame")
        from hermes_cli.kanban_db_dispatch import _worker_argv
        conn = kbc.connect(board="haus")
        try:   # what `hermes kanban create --skill` stores, the dispatcher hands to the worker as --skills
            tid = kb.create_task(conn, title="Modelltest: x", assignee="qwen", skills=[name], initial_status="blocked")
            argv = _worker_argv(kb.get_task(conn, tid), "qwen", None)
        finally:
            conn.close()
        self.assertEqual(argv[argv.index("--skills") + 1], name)

    def test_a_besprechung_card_is_never_dispatched_or_decomposed(self):
        # Ablauf L-100
        from gateway.kanban_watchers_common import _resolve_auto_decompose_settings
        from hermes_cli.config import load_config_readonly
        werkstatt = dict(os.environ, HERMES_HOME=str(self.d / "werkstatt"))   # the gateway's home, as werkstatt-brett runs it
        besprechung, sofort = self.file_card("Auftrag:"), self.file_card()
        old = os.environ["HERMES_HOME"]
        os.environ["HERMES_HOME"] = werkstatt["HERMES_HOME"]
        try:
            cfg = load_config_readonly()
        finally:
            os.environ["HERMES_HOME"] = old
        self.assertTrue(cfg["kanban"]["dispatch_in_gateway"], "not the Werkstatt's config")
        self.assertEqual(_resolve_auto_decompose_settings(lambda: cfg)[0], False,
                         "the Werkstatt's gateway would let Hermes' decomposer take a card in Besprechung")
        from hermes_cli.kanban_db_dispatch import dispatch_once
        spawned = []
        os.environ["HERMES_HOME"] = werkstatt["HERMES_HOME"]   # the dispatcher's gateway: its profile qwen
        conn = kbc.connect(board="haus")
        try:
            for _ in range(3):
                dispatch_once(conn, spawn_fn=lambda t, ws, **_: spawned.append(t.id) or None, board="haus")
            kb.recompute_ready(conn)
            t = kb.get_task(conn, besprechung)
            self.assertEqual(t.status, "triage")
            self.assertEqual(t.body, "Was: Bau ein Weltraumspiel\nmit Sternen")
            self.assertEqual([(c.author, c.body) for c in kb.list_comments(conn, besprechung)], [("du", "Bau ein Weltraumspiel\nmit Sternen")])
            self.assertEqual(kb.child_ids(conn, besprechung), [])
            self.assertIsNone(kb.latest_run(conn, besprechung))
        finally:
            conn.close()
        self.assertIn(sofort, spawned, "the dispatcher spawned nothing: this check could not have failed")
        self.assertNotIn(besprechung, spawned, "a card in Besprechung was dispatched")
        os.environ["HERMES_HOME"] = old
        # „Los“ in the chat: Hermes' own update, the card ready for its lane
        res = asyncio.run(self.plugin.on_admitted(text="Los", source=self.SOURCE))
        self.assertIn("Auftrag %s geht los" % besprechung, res["reply"])
        conn = kbc.connect(board="haus")
        try:
            self.assertEqual(kb.get_task(conn, besprechung).status, "ready")
        finally:
            conn.close()

    def test_a_probe_card_is_read_as_one_by_its_worker(self):
        # laib ADR 0039 §6, Ablauf L-120: the door files a trial's card with Hermes' tenant "probe" (Hermes' own
        # create handler, as the door calls it); the qwen worker reads the mark from the real card, no other card has it
        from plugins.kanban.dashboard import plugin_api
        arbeiter = load("brett_arbeiter", HERE / "brett_arbeiter.py")
        probe = plugin_api.create_task(plugin_api.CreateTaskBody(title="Probier den Skill aus", assignee="qwen", tenant="probe"),
                                       board="haus")["task"]["id"]
        plain = self.file_card()
        connect = lambda: kbc.connect(board="haus")
        self.assertEqual([arbeiter.Karte(kb, connect, t, None, "qwen4-35b-a3b").probe() for t in (probe, plain)], [True, False])

    def test_anhalten_stops_the_running_worker_and_the_card_is_the_owners(self):
        # Ablauf L-100: back to Besprechung from Homes (the door's PATCH status triage, Hermes' own handler)
        from plugins.kanban.dashboard import plugin_api
        tid = self.file_card()
        arbeiter = load("brett_arbeiter", HERE / "brett_arbeiter.py")
        connect = lambda: kbc.connect(board="haus")
        conn = connect()
        try:
            run = kb.claim_task(conn, tid, ttl_seconds=600).current_run_id
        finally:
            conn.close()
        karte = arbeiter.Karte(kb, connect, tid, str(run), "qwen4-35b-a3b")
        self.assertTrue(karte.noch())
        import threading, time
        threading.Timer(0.5, lambda: plugin_api.update_task(tid, plugin_api.UpdateTaskBody(status="triage"), board="haus")).start()
        start = time.monotonic()
        code, _tail, _ = arbeiter.run_worker([sys.executable, "-c", "import time; time.sleep(120)"], dict(os.environ), karte.noch, every=0.2)
        self.assertLess(time.monotonic() - start, 30, "the worker ran on after „Anhalten“")
        self.assertNotEqual(code, 0)
        self.assertFalse(arbeiter.finish(kb, connect, tid, str(run), code, None), "a card put back in Besprechung was blocked")
        conn = connect()
        try:
            t = kb.get_task(conn, tid)
            self.assertEqual((t.status, t.claim_lock), ("triage", None))
            self.assertIsNotNone(kb.latest_run(conn, tid).ended_at)
        finally:
            conn.close()

    def test_two_writers_one_board_and_the_nudge_reaches_only_the_bote(self):
        self.assertTrue(self.db.stat().st_mode & stat.S_IWGRP, "werkstatt-brett left the database to its writer alone")
        tid = self.file_card()
        conn = kbc.connect(board="haus")   # a reader holding the WAL open, as the gateways do
        try:
            task = kb.get_task(conn, tid)
            self.assertEqual((task.assignee, task.status), ("qwen", "ready"))
            for side in ("-wal", "-shm"):
                mode = os.stat(str(self.db) + side).st_mode
                self.assertTrue(mode & stat.S_IWGRP, "%s made under umask 022 is not the group's: %o" % (side, mode))
            [sub] = kbn.list_notify_subs(conn, tid)
            self.assertEqual((sub["platform"], sub["delivery_mode"], sub["notifier_profile"]), ("signal", "notify", "default"))
            # the worker asks: claim, then block with a question, as kanban_block does
            run = kb.claim_task(conn, tid, ttl_seconds=600)
            self.assertTrue(kb.block_task(conn, tid, reason="Welche Farbe?\nRot oder Blau?", kind="needs_input", expected_run_id=run.current_run_id))
        finally:
            conn.close()

        from gateway.config import Platform
        from gateway.kanban_watchers_notifier import _KanbanNotification, _notifier_collect

        def runner(adapters, owns_lock):
            r = types.SimpleNamespace(adapters=adapters, _profile_adapters={}, config=None)
            r._owns_kanban_dispatcher_lock = lambda: owns_lock
            r._authorization_adapter = lambda platform, profile: adapters.get(platform)
            return r

        werkstatt = runner({}, True)   # owns the dispatcher, no messaging adapter
        self.assertEqual(_notifier_collect(werkstatt, kb, notifier_profile="default", gc_due=False, gc_retention_days=7), [],
                         "the Werkstatt's gateway claimed the Bote's nudge: it would never reach Signal")
        bote = runner({Platform("signal"): object()}, False)
        [d] = _notifier_collect(bote, kb, notifier_profile="default", gc_due=False, gc_retention_days=7)
        lines = [m for m in (_KanbanNotification(bote, d, platform_cls=Platform, sub_fail_counts={}).format_event(ev) for ev in d["events"]) if m]
        self.assertEqual(lines, ["Auftrag %s wartet auf dich · https://www.example.org/auftraege/%s" % (tid, tid)])

    def test_a_conversation_on_the_card_does_not_end_in_triage(self):
        """two questions, each answered, then a failed run: blocked every time, never Hermes' triage"""
        tid = self.file_card()
        arbeiter = load("brett_arbeiter", HERE / "brett_arbeiter.py")
        kontext = load("brett_kontext", HERE / "brett_kontext.py")
        connect = lambda: kbc.connect(board="haus")
        for step in ("frage", "frage", "offen", "offen"):
            conn = connect()
            try:
                run = kb.claim_task(conn, tid, ttl_seconds=600).current_run_id
                if step == "frage":   # what laib-kontext's pre_tool_call makes of the model's kanban_block
                    kind = kontext.art(kontext.gespeichert(str(self.db), tid), "needs_input")
                    self.assertTrue(kb.block_task(conn, tid, reason="Welche Farbe?", kind=kind, expected_run_id=run))
            finally:
                conn.close()
            if step == "offen":
                self.assertTrue(arbeiter.finish(kb, connect, tid, str(run), 1, None))
            conn = connect()
            try:
                self.assertEqual(kb.get_task(conn, tid).status, "blocked", step)
                self.assertTrue(kb.unblock_task(conn, tid))
            finally:
                conn.close()

    def test_a_failure_is_said_once_by_one_author_and_the_third_alike_stops_the_worker(self):
        """Ablauf L-158 (field bug 2026-12-08, t_37ba0950: the same „Fehler 1“ after every nudge): the sentence once,
        the third alike on one model says it stops, and the next run on that model starts no worker"""
        tid = self.file_card()
        arbeiter = load("brett_arbeiter", HERE / "brett_arbeiter.py")
        connect = lambda: kbc.connect(board="haus")
        ende = ("verbindung", "Das Sprachmodell der Box war nicht erreichbar oder lud noch, Qwen 4 kam nicht zu Wort. "
                              "Schreib in ein paar Minuten „weiter“ auf die Karte, dann versucht er es neu.")
        runs = []
        for _ in range(3):
            conn = connect()
            try:
                runs.append(kb.claim_task(conn, tid, ttl_seconds=600).current_run_id)
            finally:
                conn.close()
            self.assertIsNone(arbeiter.gesperrt(connect, tid, str(runs[-1]), "qwen4-35b-a3b"))
            self.assertTrue(arbeiter.finish(kb, connect, tid, str(runs[-1]), 1, None, None, ende, "qwen4-35b-a3b"))
            conn = connect()
            try:
                self.assertTrue(kb.unblock_task(conn, tid))
            finally:
                conn.close()
        conn = connect()
        try:
            said = [c.body for c in kb.list_comments(conn, tid) if c.author == "werkstatt"]
            self.assertEqual(said, [ende[1], arbeiter.gestoppt_text(ende[1])], "said again on a retry, or the stop not said")
            self.assertEqual({c.author for c in kb.list_comments(conn, tid)} - {"du", "dashboard", "user"}, {"werkstatt"})
            meta = kb.latest_run(conn, tid).metadata or {}
            self.assertEqual((meta.get("ergebnis"), meta["fehler"]["art"], meta["fehler"].get("stopp")), ("gescheitert", "verbindung", True))
            nxt = kb.claim_task(conn, tid, ttl_seconds=600).current_run_id
        finally:
            conn.close()
        stopp = arbeiter.gesperrt(connect, tid, str(nxt), "qwen4-35b-a3b")
        self.assertEqual(stopp["satz"], arbeiter.gestoppt_text(ende[1]))
        self.assertIsNone(arbeiter.gesperrt(connect, tid, str(nxt), "gemma-4-12b"), "another model is a new try")
        # the next nudge on that model: no worker, blocked as failed, nothing said again
        self.assertTrue(arbeiter.finish(kb, connect, tid, str(nxt), 1, None, None, (stopp["art"], stopp["satz"]), "qwen4-35b-a3b", stopp=True))
        conn = connect()
        try:
            self.assertEqual(len([c for c in kb.list_comments(conn, tid) if c.author == "werkstatt"]), 2, "the stop was said again")
            meta = kb.latest_run(conn, tid).metadata or {}
            self.assertEqual((meta.get("ergebnis"), meta["fehler"]["satz"]), ("gescheitert", stopp["satz"]))
        finally:
            conn.close()

    def test_routing_hands_a_running_card_up_on_hermes_own_board(self):
        """ADR 0040, Ablauf L-159, with Hermes' own kanban_db (no model, no worker): the first choice sets the card's
        model and says so; a signal reclaims the run, sets the next tier, lowers the card behind the waiting ones and
        says who works now and why; the card is ready again for the dispatcher, the record is on the ended run, and
        the next run on the next tier goes no further up (one hop per tier). To Claude: the lane, no model."""
        arbeiter = load("brett_arbeiter", HERE / "brett_arbeiter.py")
        R = arbeiter.route_modul({})
        connect = lambda: kbc.connect(board="haus")
        env = {"BRETT_ROUTING": "an"}
        namen = {"bonsai-27b": "Bonsai 27B", "qwen4-q3": "Qwen 4 Q3"}.get

        def lauf(tid):
            conn = connect()
            try:
                return str(kb.claim_task(conn, tid, ttl_seconds=600).current_run_id)
            finally:
                conn.close()

        tid = self.file_card()
        run = lauf(tid)
        karte = arbeiter.Karte(kb, connect, tid, run, "qwen4-35b-a3b")
        r = arbeiter.Routing(R, karte, env, "", namen)
        r.einteilen(lambda text: None)
        karte.vermerken({"modellwahl": r.wahl})
        self.assertEqual(karte.model(), "bonsai-27b", "no rule, no word: the first tier")
        r.vorbereiten("bonsai-27b")
        self.assertEqual(r.weiter, "qwen4-q3")
        R.weitergeben(["Ich", "komme", "nicht", "weiter"], {R.DATEI: r.datei})
        self.assertFalse(r.wache(str(self.d)))
        w = r.nach_lauf("bonsai-27b", None)
        r.aufraeumen()
        self.assertTrue(arbeiter.finish(kb, connect, tid, run, -15, None, None, ("absturz", "…"), "bonsai-27b",
                                        modellwahl=w) is False, "a card handed up is not blocked")
        conn = connect()
        try:
            t = kb.get_task(conn, tid)
            self.assertEqual((t.status, t.model_override, t.priority, t.assignee), ("ready", "qwen4-q3", -1, "qwen"))
            said = [c.body for c in kb.list_comments(conn, tid) if c.author == "werkstatt"]
            self.assertEqual(said, ["Bonsai 27B arbeitet daran. Kommt es nicht weiter, übernimmt Qwen 4 Q3.",
                                    "An Qwen 4 Q3 übergeben – Bonsai 27B gab ab: „Ich komme nicht weiter“."])
            ended = kb.latest_run(conn, tid)
            self.assertEqual((ended.outcome, ended.metadata["modellwahl"]["nach"]), ("reclaimed", "qwen4-q3"))
            self.assertNotIn("fehler", ended.metadata)
            self.assertEqual(R.hops(arbeiter.wahlen(conn, tid)), 1)
        finally:
            conn.close()
        run2 = lauf(tid)
        r2 = arbeiter.Routing(R, arbeiter.Karte(kb, connect, tid, run2, "qwen4-35b-a3b"), env, "", namen)
        r2.vorbereiten("qwen4-q3")
        self.assertIsNone(r2.weiter, "Claude is no tier without the owner's yes")
        # with the yes: up to the Claude lane, its model cleared
        r3 = arbeiter.Routing(R, arbeiter.Karte(kb, connect, tid, run2, "qwen4-35b-a3b"), dict(env, BRETT_ROUTING_CLAUDE="an"), "", namen)
        r3.vorbereiten("qwen4-q3")
        self.assertEqual(r3.weiter, "claude")
        self.assertIsNotNone(r3.nach_lauf("qwen4-q3", ("kontext", "…")))
        r3.aufraeumen()
        conn = connect()
        try:
            t = kb.get_task(conn, tid)
            self.assertEqual((t.status, t.assignee, t.model_override), ("ready", "claude", None))
        finally:
            conn.close()

    def test_a_run_left_open_is_blocked_and_the_gauge_survives_the_end(self):
        # Ablauf L-93
        tid = self.file_card()
        done = self.file_card()
        arbeiter = load("brett_arbeiter", HERE / "brett_arbeiter.py")
        kontext = load("brett_kontext", HERE / "brett_kontext.py")
        gauge = {"benutzt": 24000, "fenster": 65536, "verdichtet_um": None}
        conn = kbc.connect(board="haus")
        try:
            open_run = kb.claim_task(conn, tid, ttl_seconds=600).current_run_id
            done_run = kb.claim_task(conn, done, ttl_seconds=600).current_run_id
            self.assertTrue(kontext.schreiben(str(self.db), open_run, gauge), "the run has no metadata column any more")
            self.assertTrue(kb.complete_task(conn, done, summary="Das Spiel läuft.", metadata={"wahl": ["ok"]}, expected_run_id=done_run))
        finally:
            conn.close()
        connect = lambda: kbc.connect(board="haus")
        self.assertTrue(arbeiter.finish(kb, connect, tid, str(open_run), 0, gauge))
        self.assertFalse(arbeiter.finish(kb, connect, done, str(done_run), 0, gauge), "a finished card was blocked")
        conn = kbc.connect(board="haus")
        try:
            self.assertEqual(kb.get_task(conn, tid).status, "blocked")
            [c] = [c for c in kb.list_comments(conn, tid) if c.author == "werkstatt"]
            self.assertIn("Schreib auf die Karte", c.body)
            self.assertEqual(kb.get_task(conn, done).status, "done")
            for t, extra in ((tid, {}), (done, {"wahl": ["ok"]})):
                meta = kb.latest_run(conn, t).metadata or {}
                self.assertEqual(meta.get("kontext"), gauge, t)
                for k, v in extra.items():
                    self.assertEqual(meta.get(k), v, "the worker's own metadata was lost")
        finally:
            conn.close()

    def test_the_wissen_cards_worker_hands_its_ordering_in_through_hermes_own_attachments(self):
        """werkstatt-wissen against Hermes' CLI: dev unblocks the card for its worker, the worker (scoped to the card,
        the repository read-only) attaches its ordering, dev's pass reads it from the board's folder, takes it off the
        card and asks the first question (laib#1347, owner 2026-12-06)"""
        # Ablauf L-109
        wissen = load("wissen", HERE / "wissen.py")
        wissen.DIR, wissen.BRETT, wissen.HERMES = self.d / "wissen", str(self.d / "brett"), str(self.d / "hermes")
        os.environ.update(MODEL_URL="http://127.0.0.1:1/v1", BRETT_ENV=str(self.d / "none"))
        with wissen.Stand() as st:
            kid = wissen.karte(st)
            wissen.roh_aufnehmen(st, [{"zeile": "Owner wants the decision first"}, {"zeile": "Keep answers short"}])
        wissen.entscheiden()
        conn = kbc.connect(board="haus")
        try:
            self.assertEqual(kb.get_task(conn, kid).status, "ready", "dev's pass did not send the worker")
            run = kb.claim_task(conn, kid, ttl_seconds=600).current_run_id
        finally:
            conn.close()
        os.environ.update(HERMES_KANBAN_TASK=kid, HERMES_KANBAN_RUN_ID=str(run))
        os.chmod(wissen.DIR, 0o555)
        try:
            wissen.ordnen({"themen": [{"titel": "Wie du arbeitest", "zeilen": [
                {"zeile": "Erst die Entscheidung, dann die Erklärung.", "aus": [1]},
                {"zeile": "Kurze Antworten.", "aus": [2]}]}]})
        finally:
            os.chmod(wissen.DIR, 0o755)
            for k in ("HERMES_KANBAN_TASK", "HERMES_KANBAN_RUN_ID"):
                os.environ.pop(k)
        conn = kbc.connect(board="haus")
        try:
            [a] = kb.list_attachments(conn, kid)
            self.assertTrue(a.filename.startswith("wissen-ordnung"), a.filename)
            self.assertTrue(kb.block_task(conn, kid, reason="Geordnet.", expected_run_id=run))
        finally:
            conn.close()
        wissen.entscheiden()
        conn = kbc.connect(board="haus")
        try:
            self.assertEqual(kb.list_attachments(conn, kid), [], "the ordering stays on the card")
            last = kb.list_comments(conn, kid)[-1].body
        finally:
            conn.close()
        self.assertIn("1 von 2 · Wie du arbeitest\nSoll sich jeder Arbeiter das merken: „Erst die Entscheidung", last)
        self.assertTrue(last.endswith('wahl: ["Übernehmen", "Weglassen", "Ändern …", "Später weiter"]'), last)

    def test_the_card_carries_its_model_and_a_waiting_run_stays_alive(self):
        # Ablauf L-98: the card's model_override is what the worker waits for; the lane's is written on a card without one
        tid = self.file_card()
        arbeiter = load("brett_arbeiter", HERE / "brett_arbeiter.py")
        from hermes_cli.kanban_db_dispatch import heartbeat_worker
        connect = lambda: kbc.connect(board="haus")
        conn = connect()
        try:
            self.assertIsNone(kb.get_task(conn, tid).model_override)
            run = kb.claim_task(conn, tid, ttl_seconds=600).current_run_id
        finally:
            conn.close()
        karte = arbeiter.Karte(kb, connect, tid, str(run), "qwen4-35b-a3b", heartbeat_worker)
        self.assertEqual(karte.model(), "qwen4-35b-a3b")
        conn = connect()
        try:
            self.assertEqual(kb.get_task(conn, tid).model_override, "qwen4-35b-a3b", "the card does not say what it works on")
            self.assertTrue(kb.set_model_override(conn, tid, "gemma-4-12b"))   # what the door does from Homes
        finally:
            conn.close()
        self.assertEqual(karte.model(), "gemma-4-12b")
        karte.say("Wartet auf die Grafikkarte — Gemma 4 12B, belegt von stimme bis 15:30.")
        karte.beat()
        conn = connect()
        try:
            t = kb.get_task(conn, tid)
            self.assertEqual(t.status, "running")
            self.assertIsNotNone(t.last_heartbeat_at, "the wait did not keep the run alive")
            self.assertIn("Wartet auf die Grafikkarte", kb.list_comments(conn, tid)[-1].body)
        finally:
            conn.close()
        karte.block("Das Modell x hat die Box nicht mehr.")
        conn = connect()
        try:
            self.assertEqual(kb.get_task(conn, tid).status, "blocked")
        finally:
            conn.close()
        self.assertIsNone(karte.model(), "a blocked card is still this run's")

    def first_turn(self):
        """(estimated tokens, tool names) of a worker's first request, as Hermes builds it under the lane's profile:
        the CLI's own toolset choice (`hermes -p qwen chat`), the dispatcher's HERMES_KANBAN_TASK, an empty
        workspace. Tokens from characters: the model's tokenizer gave 4.17 characters a token for these
        schemas and 4.0-4.1 for the prompt's text on 2026-12-08, so 4.0 and 3.9 err high."""
        home = self.d / "werkstatt" / "profiles" / "qwen"
        ws = self.d / "ws"
        ws.mkdir(exist_ok=True)
        cwd = os.getcwd()
        self.addCleanup(os.chdir, cwd)
        os.chdir(ws)
        os.environ.update(HERMES_HOME=str(home), HERMES_KANBAN_TASK="t_mess", HERMES_KANBAN_RUN_ID="1",
                          HERMES_KANBAN_WORKSPACE=str(ws), OPENAI_API_KEY="x", SEARXNG_URL="http://127.0.0.1:9/searxng")
        from hermes_cli.config import invalidate_env_cache, load_config
        invalidate_env_cache()
        from hermes_cli.tools_config import _get_platform_tools
        from run_agent import AIAgent
        from agent.system_prompt import build_system_prompt_parts
        a = AIAgent(model="qwen4-35b-a3b", base_url="http://127.0.0.1:1/v1", api_key="x", platform="cli", quiet_mode=True,
                    enabled_toolsets=sorted(_get_platform_tools(load_config(), "cli")))
        js = "".join("\n" + json.dumps(t, ensure_ascii=False) for t in a.tools or [])
        text = "\n\n".join(v for v in build_system_prompt_parts(a).values() if v)
        return round(len(js) / 4.0 + len(text) / 3.9), [t["function"]["name"] for t in a.tools or []]

    def test_a_workers_first_turn_stays_lean(self):
        # owner 2026-12-08: a card's first request was ~18.5k tokens before its first word (the model test's first
        # card of a run, 24k with its later turns); 10.9k measured with the tokenizer after. Cold tools wait behind
        # tool_search, the coding-agent guidance is off, the SOUL carries the guide's rules and points at the rest.
        cap = 12000
        self.brett.profil(dict(os.environ, SUCHE_URL="http://127.0.0.1:9/searxng"), self.d / "werkstatt",
                          ask=lambda u, k: None, lesen=lambda: "")
        n, names = self.first_turn()
        self.assertLessEqual(n, cap, "a worker's first turn grew to about %d tokens: %s" % (n, names))
        for need in ("terminal", "read_file", "write_file", "patch", "search_files", "web_search", "skill_view", "skills_list",
                     "kanban_show", "kanban_complete", "kanban_block", "kanban_comment", "kanban_attachments", "tool_search"):
            self.assertIn(need, names)
        for cold in ("kanban_create", "skill_manage", "kanban_heartbeat", "memory", "delegate_task"):
            self.assertNotIn(cold, names)
        # the check can go red: the lane as it was (the whole guide, Hermes' defer list, its guidance)
        self.brett.DEFER, self.brett.regeln = ("todo_list",), (lambda g: g.strip())
        self.brett.profil(dict(os.environ, SUCHE_URL="http://127.0.0.1:9/searxng"), self.d / "werkstatt",
                          ask=lambda u, k: None, lesen=lambda: "")
        cfg = self.d / "werkstatt" / "profiles" / "qwen" / "config.yaml"
        cfg.write_text(cfg.read_text().replace("agent:\n  execution_guidance: false\n  parallel_tool_call_guidance: false\n", ""))
        self.assertGreater(self.first_turn()[0], cap, "the lane as it was fits under the cap: the cap measures nothing")

    def test_hermes_reads_each_models_real_window_from_the_lanes_config(self):
        # laib#1348: the window Hermes compresses at, and the gauge's `fenster`, is presets.json's ctx
        import hermes_yaml as yaml   # Hermes reads its config with this
        from agent.model_metadata import get_model_context_length
        from hermes_cli.config_providers import get_compatible_custom_providers
        url = "http://host.containers.internal:11435/v1"
        cfg = yaml.safe_load(self.brett.profile_config(url, {"qwen3.6-35b-a3b": 131072, "qwen4-35b-a3b": 32768}))
        routes = get_compatible_custom_providers(cfg)
        for model, want in (("qwen3.6-35b-a3b", 131072), ("qwen4-35b-a3b", 32768), ("gemma-4-12b", 32768)):
            self.assertEqual(get_model_context_length(model, url, provider="custom", custom_providers=routes), want, model)

    def test_a_worker_that_repeats_itself_is_stopped(self):
        # Ablauf L-158. owner 2026-12-23: Hermes' own brake with the profile werkstatt-brett writes, on the worker's platform cli
        import hermes_yaml as yaml
        from agent.tool_guardrails import ToolCallGuardrailConfig, ToolCallGuardrailController
        cfg = yaml.safe_load(self.brett.profile_config("http://p/v1", {}))["tool_loop_guardrails"]

        def bis(cfg, aufrufe):
            c = ToolCallGuardrailController(ToolCallGuardrailConfig.from_mapping(cfg, platform="cli"))
            for n, (befehl, aus) in enumerate(aufrufe, 1):
                c.after_call("terminal", {"command": befehl}, aus, failed=False)
                c.observe_call("terminal", {"command": befehl}, aus)
                if c.halt_decision:
                    return n
            return None
        gleich = [("suche lampe", "2 Lampen")] * 50
        self.assertEqual(bis(cfg, gleich), 10)
        self.assertEqual(bis(cfg, [("a", "1"), ("b", "2")] * 50), 20, "two steps in turn are a circle too")
        self.assertIsNone(bis(cfg, [("pruefe", "Lauf %d" % i) for i in range(50)]), "a changing answer is work")
        self.assertIsNone(bis({}, gleich), "Hermes stops it by itself now: the setting measures nothing")

    def test_a_worker_searches_only_the_boxs_searxng_and_never_a_third_partys_api(self):
        # Ablauf L-114. owner 2026-12-06: the lane qwen searches the web through Frage's SearXNG. Hermes' own web_search
        # with the profile werkstatt-brett writes, against a fake SearXNG (Frage's /searxng shape); then
        # SearXNG gone: an error, not the keyless free-tier ring (exa, parallel, firecrawl, keenable)
        import http.server, threading
        asked = []
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                asked.append(self.path)
                body = json.dumps({"query": "q", "results": [{"title": "Quadlet", "url": "https://docs.podman.io/quadlet", "content": "units"}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)
            def log_message(self, *a):
                pass
        srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        url = "http://127.0.0.1:%d/searxng" % srv.server_port
        for k in [k for k in os.environ if k.endswith("_API_KEY") or k in ("SEARXNG_URL", "FIRECRAWL_API_URL")]:
            del os.environ[k]
        home = self.brett.einrichten(dict(os.environ, SUCHE_URL=url, MODEL_URL="http://127.0.0.1:1/v1"),
                                     run=lambda *a, **kw: types.SimpleNamespace(returncode=0), ask=lambda u, k: None,
                                     lesen=lambda: "")
        os.environ["HERMES_HOME"] = str(home / "profiles" / "qwen")   # what `hermes -p qwen` makes it
        from hermes_cli.config import invalidate_env_cache
        invalidate_env_cache()
        from toolsets import resolve_toolset
        from tools import web_tools
        from tools.web_tools_rescue import _keyless_rescue_enabled
        from agent.web_search_registry import _keyless_tier_enabled
        import hermes_yaml as yaml
        cfg = yaml.safe_load((home / "profiles" / "qwen" / "config.yaml").read_text())
        tools = [t for ts in cfg["platform_toolsets"]["cli"] for t in resolve_toolset(ts)]
        self.assertIn("web_search", tools)
        self.assertNotIn("web_extract", tools, "web_extract has no backend on the box: every one Hermes has is a third party's")
        self.assertFalse(_keyless_tier_enabled(), "the keyless free-tier ring is on")
        self.assertFalse(_keyless_rescue_enabled(), "a failed search would be rescued through a third party")
        got = json.loads(web_tools.web_search_tool("quadlet", 3))
        self.assertTrue(got["success"], got)
        self.assertEqual(got["data"]["web"][0]["url"], "https://docs.podman.io/quadlet")
        self.assertEqual(asked, ["/searxng/search?q=quadlet&format=json&pageno=1"])
        srv.shutdown()
        srv.server_close()
        got = json.loads(web_tools.web_search_tool("quadlet weg", 3))
        self.assertFalse(got["success"], got)
        self.assertIn("SearXNG", got["error"])


if __name__ == "__main__":
    unittest.main()

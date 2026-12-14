"""The Claude lane (ADR 0038 §3): werkstatt/claudelane.py against a fake `hermes` and a fake `claude`.

The fake hermes keeps the board in SQLite with the columns the runner reads
and the one it writes (task_runs.metadata), and fences like Hermes v0.22.2:
`complete` on a live claim needs the run's id in HERMES_KANBAN_TASK /
HERMES_KANBAN_RUN_ID, `unblock` refuses inside a worker, and a second block
of the same kind after an unblock goes to triage.
"""

import importlib.util
import json
import threading
import time
import os
import re
import sqlite3
import subprocess
import tempfile
import unittest
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
ROOT = HERE.parent
TPL = ROOT / "templates" / "werkstatt"
spec = importlib.util.spec_from_file_location("claudelane", HERE / "claudelane.py")
lane = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lane)

FAKE_HERMES = r'''#!/usr/bin/env python3
import json, os, sqlite3, sys, time
from pathlib import Path
home = Path(os.environ["HERMES_KANBAN_HOME"])
a = sys.argv[1:]
assert a[0] == "kanban" and a[1] == "--board", a
board, cmd, rest = a[2], a[3], a[4:]
root = home / "kanban" / "boards" / board
con = sqlite3.connect(root / "kanban.db")
con.row_factory = sqlite3.Row
with open(os.environ.get("FAKE_LOG") or home / "hermes.log", "a") as f:
    f.write(json.dumps({"argv": a[3:], "task": os.environ.get("HERMES_KANBAN_TASK"), "run": os.environ.get("HERMES_KANBAN_RUN_ID"),
                        "author": os.environ.get("HERMES_PROFILE_NAME")}) + "\n")
now = int(time.time())
def opt(name, default=None):
    return rest[rest.index(name) + 1] if name in rest else default
def words():
    out, skip = [], False
    for i, w in enumerate(rest[1:]):
        if skip: skip = False; continue
        if w.startswith("--"): skip = True; continue
        out.append(w)
    return " ".join(out)
def task(tid):
    return dict(con.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone())
def event(tid, kind, payload):
    con.execute("INSERT INTO task_events (task_id, kind, payload, created_at) VALUES (?,?,?,?)", (tid, kind, json.dumps(payload), now))
def comment(tid, author, body):
    con.execute("INSERT INTO task_comments (task_id, author, body, created_at) VALUES (?,?,?,?)", (tid, author, body, now))
def end_run(tid, outcome, summary=None, metadata=None):
    con.execute("UPDATE task_runs SET status=?, outcome=?, summary=?, metadata=?, ended_at=? WHERE task_id=? AND ended_at IS NULL",
                (outcome, outcome, summary, json.dumps(metadata) if metadata else None, now, tid))
def fenced(tid):
    t = task(tid)
    if t["status"] != "running":
        return False
    run = con.execute("SELECT id FROM task_runs WHERE task_id=? AND ended_at IS NULL", (tid,)).fetchone()
    return os.environ.get("HERMES_KANBAN_TASK") == tid and os.environ.get("HERMES_KANBAN_RUN_ID") == str(run["id"])
with con:
    if cmd == "list":
        rows = con.execute("SELECT * FROM tasks WHERE assignee=? AND status=? ORDER BY id", (opt("--assignee"), opt("--status")))
        print(json.dumps([dict(r) for r in rows]))
    elif cmd == "show":
        tid = rest[0]
        runs = [dict(r) for r in con.execute("SELECT * FROM task_runs WHERE task_id=? ORDER BY id", (tid,))]
        for r in runs:
            r["metadata"] = json.loads(r["metadata"]) if r["metadata"] else None
        ev = [dict(e) for e in con.execute("SELECT * FROM task_events WHERE task_id=? ORDER BY id", (tid,))]
        for e in ev:
            e["payload"] = json.loads(e["payload"]) if e["payload"] else None
        print(json.dumps({"task": task(tid), "runs": runs, "events": ev,
                          "comments": [dict(c) for c in con.execute("SELECT author, body, created_at FROM task_comments WHERE task_id=? ORDER BY id", (tid,))]}))
    elif cmd == "claim":
        tid = rest[0]
        if task(tid)["status"] != "ready":
            print(f"cannot claim {tid}", file=sys.stderr); sys.exit(1)
        t = task(tid)
        ws = t["workspace_path"] or str(root / "workspaces" / tid)
        Path(ws).mkdir(parents=True, exist_ok=True)
        con.execute("UPDATE tasks SET status='running', claim_ttl=? WHERE id=?", (int(opt("--ttl")), tid))
        cur = con.execute("INSERT INTO task_runs (task_id, status, started_at) VALUES (?, 'running', ?)", (tid, now))
        con.execute("UPDATE tasks SET current_run_id=? WHERE id=?", (cur.lastrowid, tid))
        print(f"Claimed {tid}\nWorkspace: {ws}")
    elif cmd == "context":
        t = task(rest[0])
        print(f"# {t['title']}\n\n{t['body']}\n")
    elif cmd == "heartbeat":
        sys.exit(0 if task(rest[0])["status"] == "running" else 1)
    elif cmd == "complete":
        tid = rest[0]
        if not fenced(tid):
            print("live claim", file=sys.stderr); sys.exit(1)
        if "GOALGATE" in (task(tid)["body"] or ""):
            print("goal gate: no evidence", file=sys.stderr); sys.exit(1)
        con.execute("UPDATE tasks SET status='done', result=?, block_kind=NULL WHERE id=?", (opt("--result"), tid))
        end_run(tid, "completed", opt("--summary"), json.loads(opt("--metadata")))
    elif cmd == "block":
        tid, kind, reason = rest[0], opt("--kind"), words()
        t = task(tid)
        if t["status"] == "running" and not fenced(tid):
            sys.exit(1)
        status = "triage" if (t["unblocked"] and t["block_kind"] == kind) else "blocked"
        comment(tid, os.environ.get("HERMES_PROFILE_NAME") or "user", "BLOCKED: " + reason)
        con.execute("UPDATE tasks SET status=?, block_kind=?, unblocked=0 WHERE id=?", (status, kind, tid))
        end_run(tid, "blocked", reason)
        event(tid, "blocked", {"kind": kind, "reason": reason})
    elif cmd == "comment":
        comment(rest[0], opt("--author"), words())
    elif cmd == "unblock":
        if os.environ.get("HERMES_KANBAN_TASK"):
            sys.exit(1)
        if task(rest[0])["status"] != "blocked":
            sys.exit(1)
        con.execute("UPDATE tasks SET status='ready', unblocked=1 WHERE id=?", (rest[0],))
    elif cmd == "reclaim":
        con.execute("UPDATE tasks SET status='ready' WHERE id=?", (rest[0],))
        end_run(rest[0], "reclaimed")
    else:
        sys.exit(2)
'''

# answers.json next to it: one answer per call, in order
FAKE_CLAUDE = r'''#!/usr/bin/env python3
import json, os, sys, time
from pathlib import Path
here = Path(__file__).parent
prompt = sys.stdin.read()
answers = json.loads((here / "answers.json").read_text())
mode = answers.pop(0) if answers else {"ergebnis": "fertig", "text": "Fertig."}
(here / "answers.json").write_text(json.dumps(answers))
with open(here / "claude.log", "a") as f:
    f.write(json.dumps({"argv": sys.argv[1:], "cwd": os.getcwd(), "prompt": prompt, "env": sorted(os.environ)}) + "\n")
argv = sys.argv[1:]
sid = argv[argv.index("--resume") + 1] if "--resume" in argv else argv[argv.index("--session-id") + 1]
if mode.get("missing") and "--resume" in argv:
    print("No conversation found with session ID", file=sys.stderr); sys.exit(1)
if mode.get("sleep"):
    time.sleep(mode["sleep"])
for name, body in (mode.get("schreibt") or {}).items():   # what Claude changes in the card's folder this round
    Path(name).write_text(body)
for i, (name, inp) in enumerate(mode.get("tools", [])):   # tool calls, each a message of the stream, as Claude Code writes them
    print(json.dumps({"type": "assistant", "session_id": sid, "message": {"content": [
        {"type": "text", "text": "Ich sehe nach."}, {"type": "tool_use", "id": "tu_%d" % i, "name": name, "input": inp}]}}), flush=True)
    time.sleep(mode.get("pause", 0))
    if mode.get("spy"):   # what the card's run says while Claude works: the test's eyes on the board
        import sqlite3
        con = sqlite3.connect(mode["spy"])
        row = con.execute("SELECT metadata FROM task_runs WHERE ended_at IS NULL").fetchone()
        con.close()
        with open(here / "spy.log", "a") as f:
            f.write((row[0] if row and row[0] else "{}") + "\n")
if mode.get("exit"):
    sys.exit(mode["exit"])
model = argv[argv.index("--model") + 1] if "--model" in argv else ""
print(json.dumps({"type": "system", "subtype": "init", "session_id": sid,
                  "model": {"sonnet": "claude-sonnet-5-5", "opus": "claude-opus-5-5"}.get(model, "claude-standard-1")}))
if mode.get("compact"):
    print(json.dumps({"type": "system", "subtype": "compact_boundary", "session_id": sid, "timestamp": "2026-12-04T10:00:00Z"}))
out = {k: v for k, v in mode.items() if k in ("ergebnis", "text", "wahl")}
print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "session_id": sid, "result": json.dumps(out),
                  "structured_output": out, "permission_denials": mode.get("denied", []),
                  "usage": {"input_tokens": 9, "output_tokens": 50, "iterations": [
                      {"input_tokens": 5, "cache_read_input_tokens": 1000, "cache_creation_input_tokens": 200, "output_tokens": 20},
                      {"input_tokens": 4, "cache_read_input_tokens": 30000, "cache_creation_input_tokens": 500, "output_tokens": 30}]},
                  "num_turns": 2, "total_cost_usd": 0.25,
                  "modelUsage": {"claude-opus": {"contextWindow": 200000, "inputTokens": 9, "outputTokens": 50, "thinkingTokens": 20,
                                                 "cacheReadInputTokens": 31000, "cacheCreationInputTokens": 700},
                                 "claude-haiku": {"contextWindow": 100000, "inputTokens": 1, "outputTokens": 5,
                                                  "cacheReadInputTokens": 0, "cacheCreationInputTokens": 0}}}))
'''


class Board(unittest.TestCase):
    def setUp(self):
        quiet = unittest.mock.patch.object(lane, "jlog", lambda *a, **k: None)
        quiet.start()
        self.addCleanup(quiet.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.home = self.dir / "auftragsbrett"
        self.root = self.home / "kanban" / "boards" / "haus"
        self.root.mkdir(parents=True)
        bin_ = self.dir / "bin"
        bin_.mkdir()
        for name, body in (("hermes", FAKE_HERMES), ("claude", FAKE_CLAUDE)):
            (bin_ / name).write_text(body)
            (bin_ / name).chmod(0o755)
        self.answers = bin_ / "answers.json"
        self.answers.write_text("[]")
        self.claude_log = bin_ / "claude.log"
        self.db = self.root / "kanban.db"
        con = sqlite3.connect(self.db)
        con.executescript("""
            CREATE TABLE tasks (id TEXT PRIMARY KEY, title TEXT, body TEXT, assignee TEXT, status TEXT,
                workspace_kind TEXT DEFAULT 'scratch', workspace_path TEXT, block_kind TEXT, unblocked INTEGER DEFAULT 0,
                result TEXT, claim_ttl INTEGER, current_run_id INTEGER, model_override TEXT, tenant TEXT);
            CREATE TABLE task_runs (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT, status TEXT, outcome TEXT,
                summary TEXT, metadata TEXT, started_at INTEGER, ended_at INTEGER);
            CREATE TABLE task_comments (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT, author TEXT, body TEXT, created_at INTEGER);
            CREATE TABLE task_events (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT, kind TEXT, payload TEXT, created_at INTEGER);
        """)
        con.close()
        user_home = self.dir / "home"
        user_home.mkdir()
        self.cfg = lane.config_from_env({
            "HERMES_KANBAN_HOME": str(self.home), "CLAUDELANE_HERMES": str(bin_ / "hermes"),
            "CLAUDELANE_CLAUDE": str(bin_ / "claude"), "CLAUDELANE_ENABLED": "true", "HOME": str(user_home),
            "CLAUDE_CODE_OAUTH_TOKEN": "sk-ant-oat-test", "WERKSTATT_GIT_TOKEN": "github_pat_test",
            "CLAUDELANE_HEARTBEAT_S": "1", "CLAUDELANE_MODELLTEST": str(self.dir / "modelltest" / "karten")})
        self.log = self.home / "hermes.log"

    def tearDown(self):
        self.tmp.cleanup()

    def card(self, tid="t_1", body="Baue ein Weltraumspiel.", status="ready", assignee="claude", **cols):
        con = sqlite3.connect(self.db)
        with con:
            con.execute("INSERT INTO tasks (id, title, body, assignee, status, workspace_kind, workspace_path, model_override, tenant) "
                        "VALUES (?,?,?,?,?,?,?,?,?)", (tid, "Weltraumspiel", body, assignee, status, cols.get("kind", "scratch"),
                                                       cols.get("path"), cols.get("model"), cols.get("tenant")))
        con.close()

    def say(self, *answers):
        self.answers.write_text(json.dumps(list(answers)))

    def comment(self, tid, author, body):
        con = sqlite3.connect(self.db)
        with con:
            con.execute("INSERT INTO task_comments (task_id, author, body, created_at) VALUES (?,?,?,strftime('%s','now'))", (tid, author, body))
        con.close()

    def row(self, sql, *args):
        con = sqlite3.connect(self.db)
        con.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in con.execute(sql, args)]
        finally:
            con.close()

    def status(self, tid="t_1"):
        return self.row("SELECT status FROM tasks WHERE id=?", tid)[0]["status"]

    def runs(self, tid="t_1"):
        runs = self.row("SELECT * FROM task_runs WHERE task_id=? ORDER BY id", tid)
        for r in runs:
            r["metadata"] = json.loads(r["metadata"]) if r["metadata"] else None
        return runs

    def calls(self):
        return [json.loads(l) for l in self.log.read_text().splitlines()] if self.log.exists() else []

    def claude_calls(self):
        return [json.loads(l) for l in self.claude_log.read_text().splitlines()] if self.claude_log.exists() else []


class Gemessen(Board):
    """laib#1563: card t_e4fb32a5 (2026-12-13) was closed with „die Claude-Sitzungen … sind jetzt erreichbar“
    while the Werkstatt's check was red. A completion that says so goes through only on `laib status werkstatt`."""

    CLAIM = "Die Claude-Sitzungen homes und homes-android wurden neu gestartet und sind jetzt erreichbar."

    def laib(self, state, *sitzungen):
        d = self.root / "laibbin"
        d.mkdir(exist_ok=True)
        st = {"services": [{"name": "werkstatt", "state": state, "eigenes": {"sitzungen": [
            {"name": n, "zustand": z, **({"warum": w} if w else {})} for n, z, w in sitzungen]}}]}
        (d / "laib").write_text("#!/bin/sh\n[ \"$1 $2\" = \"status werkstatt\" ] || exit 2\ncat <<'J'\n%s\nJ\n" % json.dumps(st, ensure_ascii=False))
        (d / "laib").chmod(0o755)
        patch = unittest.mock.patch.dict(os.environ, {"PATH": "%s:%s" % (d, os.environ["PATH"])})
        patch.start()
        self.addCleanup(patch.stop)

    def test_reachable_on_a_red_check_stays_open_blocked_with_the_measurement(self):
        # Ablauf L-171
        self.laib("rot", ("homes", "nicht erreichbar", "Claude-Anmeldung fehlt"), ("homes-android", "erreichbar", ""))
        self.card()
        self.say({"ergebnis": "fertig", "text": self.CLAIM})
        self.assertEqual(lane.tick(self.cfg), "gescheitert")
        self.assertNotIn("complete", [c["argv"][0] for c in self.calls()], "never closed")
        self.assertEqual(self.status(), "blocked")
        said = [c for c in self.calls() if c["argv"][0] == "comment"][-1]["argv"][-1]
        self.assertIn(self.CLAIM, said, "what the worker saw")
        self.assertIn("laib status werkstatt: rot · 1 von 2 Claude-Sitzungen erreichbar; nicht erreichbar: homes (Claude-Anmeldung fehlt)", said)

    def test_reachable_on_a_green_check_is_done_and_its_note_quotes_the_check(self):
        self.laib("grün", ("homes", "erreichbar", ""), ("homes-android", "erreichbar", ""))
        self.card()
        self.say({"ergebnis": "fertig", "text": self.CLAIM})
        self.assertEqual(lane.tick(self.cfg), "fertig")
        complete = [c for c in self.calls() if c["argv"][0] == "complete"][0]
        self.assertEqual(complete["argv"][complete["argv"].index("--summary") + 1],
                         self.CLAIM + " " + lane.fertig_modul().UNGEPRUEFT +
                         " Gemessen: laib status werkstatt: grün · 2 von 2 Claude-Sitzungen erreichbar.")

    def test_a_check_that_cannot_be_read_is_not_green(self):
        self.laib("grün")                                           # no session measured
        self.card()
        self.say({"ergebnis": "fertig", "text": "Remote Control ist wieder verbunden."})
        self.assertEqual(lane.tick(self.cfg), "gescheitert")

    def test_a_completion_about_something_else_is_not_measured(self):
        self.laib("rot", ("homes", "nicht erreichbar", "beendet"))
        self.card()
        self.say({"ergebnis": "fertig", "text": "Das Spiel liegt unter apps.example.org/weltraum/."})
        self.assertEqual(lane.tick(self.cfg), "fertig")


class Lane(Board):
    def test_a_ready_card_is_claimed_worked_in_its_workspace_and_completed(self):
        # Ablauf L-92
        self.card()
        self.say({"ergebnis": "fertig", "text": "Das Spiel liegt unter apps.example.org/weltraum/."})
        self.assertEqual(lane.tick(self.cfg), "fertig")
        self.assertEqual(self.status(), "done")
        claim = [c for c in self.calls() if c["argv"][0] == "claim"][0]
        self.assertEqual(claim["argv"][-2:], ["--ttl", str(7200 + 600)], "the claim outlives the longest run")
        complete = [c for c in self.calls() if c["argv"][0] == "complete"][0]
        self.assertEqual((complete["task"], complete["run"]), ("t_1", str(self.runs()[0]["id"])), "complete proves the run")
        self.assertEqual(complete["argv"][complete["argv"].index("--result") + 1], "Das Spiel liegt unter apps.example.org/weltraum/. "
                         "Nicht gemessen: für diesen Auftrag gibt es keine Prüfung (pruefe.py), die Werkstatt hat nichts nachgemessen.",
                         "a card without a check says so in its note (owner's audit 2026-12-14)")
        (call,) = self.claude_calls()
        self.assertEqual(os.path.realpath(call["cwd"]), os.path.realpath(self.root / "workspaces" / "t_1"))
        self.assertIn("Baue ein Weltraumspiel.", call["prompt"], "the prompt is hermes kanban context")
        self.assertIn("/opt/werkstatt/guide/", call["prompt"])
        self.assertIn("--session-id", call["argv"])
        self.assertIn("--json-schema", call["argv"])
        meta = self.runs()[0]["metadata"]
        self.assertEqual(meta["sitzung"], call["argv"][call["argv"].index("--session-id") + 1])
        self.assertEqual(meta["ergebnis"], "fertig")
        # the window at the last model call: 4 + 30000 + 500 + 30; the largest model window
        self.assertEqual(meta["kontext"], {"benutzt": 30534, "fenster": 200000, "verdichtet_um": None})

    def test_the_cards_model_picks_claudes_model_and_the_run_says_which_answered(self):
        # owner 2026-12-06: Sonnet and Opus as references in the model test; claude stays Claude Code's default
        for tid, model, flag, answered in (("t_1", None, None, "claude-standard-1"), ("t_2", "claude", None, "claude-standard-1"),
                                           ("t_3", "claude-sonnet", "sonnet", "claude-sonnet-5-5"),
                                           ("t_4", "claude-opus", "opus", "claude-opus-5-5"),
                                           ("t_5", "qwen4-35b-a3b", None, "claude-standard-1")):
            self.card(tid, model=model)
            self.assertEqual(lane.tick(self.cfg), "fertig", tid)
            argv = self.claude_calls()[-1]["argv"]
            self.assertEqual(argv[argv.index("--model") + 1] if "--model" in argv else None, flag, tid)
            self.assertEqual(self.runs(tid)[0]["metadata"]["modell"], answered, tid)

    def test_claude_argv_per_model(self):
        for model, want in ((None, None), ("claude", None), ("claude-sonnet", ["--model", "sonnet"]),
                            ("claude-opus", ["--model", "opus"]), ("claude-haiku", None)):
            argv = lane.claude_argv(self.cfg, "s-1", False, None, model)
            got = argv[argv.index("--model"):argv.index("--model") + 2] if "--model" in argv else None
            self.assertEqual(got, want, model)
            self.assertEqual(argv[:2], [self.cfg["claude"], "-p"])

    def test_a_question_blocks_with_its_choices_and_the_answer_resumes_the_same_session(self):
        # Ablauf L-92: chatting with the card
        self.card()
        self.say({"ergebnis": "frage", "text": "Soll das Spiel öffentlich sein?", "wahl": ["Ja", "Nur die Familie"]},
                 {"ergebnis": "frage", "text": "Welche Farbe soll das Raumschiff haben?"},
                 {"ergebnis": "fertig", "text": "Fertig, rot und nur für die Familie."})
        self.assertEqual(lane.tick(self.cfg), "frage")
        self.assertEqual(self.status(), "blocked")
        first = self.runs()[0]["metadata"]
        self.assertEqual((first["ergebnis"], first["wahl"]), ("frage", ["Ja", "Nur die Familie"]))
        self.assertIn("kontext", first)
        block = [c for c in self.calls() if c["argv"][0] == "block"][0]
        self.assertIn("needs_input", block["argv"])
        self.assertEqual(block["author"], "claude")
        self.assertIsNone(lane.tick(self.cfg), "nothing to do while the card waits")
        self.comment("t_1", "du", "Nur die Familie")
        self.assertEqual(lane.tick(self.cfg), "frage")
        second = self.claude_calls()[1]
        self.assertEqual(second["argv"][second["argv"].index("--resume") + 1], first["sitzung"], "the card keeps its session")
        self.assertIn("du: Nur die Familie", second["prompt"])
        # a resumed session gets the brief as it is now and the new messages, not the whole card again
        self.assertIn("The card's brief now", second["prompt"])
        self.assertEqual(second["prompt"].count("Baue ein Weltraumspiel."), 1)
        self.assertNotIn("You are the Claude lane", second["prompt"])
        self.assertEqual(self.status(), "blocked", "a second question is a conversation, not triage")
        self.comment("t_1", "du", "Rot")
        self.assertEqual(lane.tick(self.cfg), "fertig")
        self.assertEqual(self.status(), "done")
        self.assertEqual({r["metadata"]["sitzung"] for r in self.runs()}, {first["sitzung"]})

    def test_a_card_the_owner_did_not_answer_stays_blocked(self):
        self.card(status="blocked")
        self.comment("t_1", "claude", "BLOCKED: Frage")
        self.assertEqual(lane.wake(self.cfg), [])
        self.assertEqual(self.status(), "blocked")

    def test_a_failure_is_a_comment_and_a_block(self):
        self.card()
        self.say({"ergebnis": "gescheitert", "text": "Der Build ist rot. Nächster Schritt: die Tests ansehen."})
        self.assertEqual(lane.tick(self.cfg), "gescheitert")
        self.assertEqual(self.status(), "blocked")
        bodies = [c["body"] for c in self.row("SELECT * FROM task_comments WHERE task_id='t_1' ORDER BY id")]
        self.assertEqual(bodies[0], "Der Build ist rot. Nächster Schritt: die Tests ansehen.")
        self.assertTrue(bodies[1].startswith("BLOCKED: Gescheitert"))
        self.assertEqual(self.runs()[0]["metadata"]["ergebnis"], "gescheitert")

    def test_a_run_past_its_limit_is_stopped_and_said(self):
        self.cfg.update(max_run_s=2, heartbeat_s=1)
        self.card()
        self.say({"sleep": 30})
        self.assertEqual(lane.tick(self.cfg), "gescheitert")
        comment = self.row("SELECT body FROM task_comments WHERE task_id='t_1' ORDER BY id")[0]["body"]
        self.assertIn("angehalten", comment)
        self.assertIn("Nächster Schritt", comment)
        self.assertTrue([c for c in self.calls() if c["argv"][0] == "heartbeat" and c["run"]], "the run beats while it works")

    def test_the_card_says_what_claude_does_now_and_the_line_ends_with_the_run(self):
        # Ablauf L-111
        self.cfg.update(stand_s=0.2, watch_s=5)
        spy = self.answers.parent / "spy.log"
        tools = [["Bash", {"command": "laib logs werkstatt"}], ["Read", {"file_path": "/home/dev/.claude/.credentials.json"}],
                 ["WebFetch", {"url": "https://docs.example.org/pfad?token=geheim"}], ["Task", {"prompt": "Prüf alles"}]]
        for ergebnis in ("fertig", "gescheitert"):
            spy.unlink(missing_ok=True)
            self.card("t_" + ergebnis)
            self.say({"ergebnis": ergebnis, "text": "Erledigt. Nächster Schritt: nichts.", "tools": tools, "pause": 0.8, "spy": str(self.db)})
            self.assertEqual(lane.tick(self.cfg), ergebnis)
            seen = [json.loads(l).get("stand") for l in spy.read_text().splitlines()]
            self.assertEqual([x and x["text"] for x in seen],
                             ["liest die Logs von werkstatt", "liest eine Datei", "liest die Seite docs.example.org", "gibt eine Teilaufgabe ab"],
                             "running: each step on the card while Claude works")
            self.assertEqual([x["schritte"] for x in seen], [1, 2, 3, 4])
            self.assertRegex(seen[0]["seit"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
            self.assertNotIn("credentials", json.dumps(seen))
            self.assertNotIn("geheim", json.dumps(seen))
            run = self.runs("t_" + ergebnis)[0]
            self.assertNotIn("stand", run["metadata"], "%s: the line ends with the run" % ergebnis)
            self.assertEqual(run["metadata"]["ergebnis"], ergebnis)
            self.assertFalse([c for c in self.row("SELECT body FROM task_comments WHERE task_id=?", "t_" + ergebnis)
                              if "werkstatt" in c["body"] or "Datei" in c["body"]], "the line is never a comment")

    def test_the_live_line_reads_only_whole_lines_of_the_stream_and_names_the_newest_step(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "stream.jsonl")
            st = lane.Stand()
            self.assertIsNone(st.lesen(path), "idle: no stream yet")

            def tool(name, inp):
                return json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "input": inp}]}})
            with open(path, "w") as f:
                f.write(json.dumps({"type": "system", "subtype": "init"}) + "\n" + tool("Grep", {"pattern": "x"}) + "\n")
                f.write(tool("Bash", {"command": "go test ./..."}) + "\n" + tool("Edit", {"file_path": "/a"})[:20])
            self.assertEqual(st.lesen(path), "lässt die Tests laufen", "the newest whole call")
            self.assertEqual(st.schritte, 2)
            self.assertIsNone(st.lesen(path), "a half-written line waits")
            with open(path, "a") as f:
                f.write(tool("Edit", {"file_path": "/a"})[20:] + "\n" + json.dumps({"type": "user"}) + "\nkein json\n")
            self.assertEqual(st.lesen(path), "ändert eine Datei")
            self.assertEqual(st.schritte, 3)
            self.assertIsNone(lane.Stand(schritt=lambda *_: None).lesen(path), "no step from the table: no line")

    def test_claudes_tools_have_the_same_fixed_words_never_a_path_or_a_value(self):
        k = lane._schritte_modul()
        cases = {
            ("Bash", "command", "laib journal --since 1h"): "sieht im Tagebuch nach",
            ("Bash", "command", "cat /run/laib/token"): "sieht sich Dateien an",
            ("Read", "file_path", "/etc/shadow"): "liest eine Datei",
            ("Grep", "pattern", "TOKEN=.*"): "durchsucht Dateien",
            ("Edit", "file_path", "/x"): "ändert eine Datei",
            ("Write", "file_path", "/x"): "schreibt eine Datei",
            ("WebFetch", "url", "https://User:pw@Docs.Example.org:8443/a?b=c"): "liest die Seite docs.example.org",
            ("WebFetch", "url", "file:///etc/passwd"): "liest eine Seite",
            ("WebFetch", "url", "http://localhost/x"): "liest eine Seite",
            ("WebSearch", "query", "geheime Frage"): "sucht im Netz",
            ("Task", "prompt", "x"): "gibt eine Teilaufgabe ab",
            ("Agent", "prompt", "x"): "gibt eine Teilaufgabe ab",
            ("Skill", "skill", "am-i-right-and-am-i-done"): "lädt den Skill am-i-right-and-am-i-done",
            ("Skill", "skill", "../x"): "lädt einen Skill",
            ("TodoWrite", "todos", "x"): "plant die nächsten Schritte",
            ("StructuredOutput", "text", "x"): "schreibt die Antwort",
            ("mcp__laib__laib_logs", "service", "werkstatt"): "liest die Logs",
            ("mcp__laib__laib_apply", "x", "y"): "fragt Laib",
            ("mcp__other__thing", "x", "y"): "arbeitet mit einem Werkzeug",
            ("Neu", "x", "y"): "arbeitet mit einem Werkzeug",
        }
        for (tool, key, value), want in cases.items():
            self.assertEqual(k.schritt_claude(tool, {key: value}), want, (tool, value))
        self.assertEqual(k.schritt_claude("Bash", None), "führt einen Befehl aus")

    def test_anhalten_stops_claude_and_keeps_the_session_for_the_next_los(self):
        # Ablauf L-100: the owner puts the running card back into Besprechung (Hermes' triage)
        self.cfg.update(watch_s=1, heartbeat_s=1)
        self.card()
        self.say({"sleep": 30})

        def anhalten():
            time.sleep(2)
            con = sqlite3.connect(self.db)
            with con:   # what Hermes' PATCH status triage leaves: the run ended, the claim freed
                con.execute("UPDATE tasks SET status='triage', current_run_id=NULL WHERE id='t_1'")
            con.close()
        threading.Thread(target=anhalten).start()
        start = time.monotonic()
        self.assertEqual(lane.tick(self.cfg), "angehalten")
        self.assertLess(time.monotonic() - start, 25, "Claude ran on after „Anhalten“")
        self.assertEqual(self.status(), "triage")
        self.assertFalse([c for c in self.calls() if c["argv"][0] in ("complete", "block", "comment")], "a stopped card was ended")
        meta = self.runs()[0]["metadata"]
        self.assertEqual(meta["ergebnis"], "angehalten")
        self.assertTrue(meta["sitzung"], "the session is lost for the next „Los“")

    def test_no_answer_from_claude_is_a_plain_german_failure(self):
        self.card()
        self.say({"exit": 1})
        self.assertEqual(lane.tick(self.cfg), "gescheitert")
        comment = self.row("SELECT body FROM task_comments WHERE task_id='t_1' ORDER BY id")[0]["body"]
        self.assertIn("keine Antwort", comment)
        self.assertNotRegex(comment, r"Traceback|Error:|exit code")

    def test_a_completion_the_board_refuses_becomes_a_failure(self):
        self.card(body="Abnahme: GOALGATE")
        self.say({"ergebnis": "fertig", "text": "Fertig."})
        self.assertEqual(lane.tick(self.cfg), "gescheitert")
        self.assertEqual(self.status(), "blocked")
        self.assertIn("nimmt den Abschluss aber nicht an", self.row("SELECT body FROM task_comments ORDER BY id")[0]["body"])

    def test_compaction_is_reported(self):
        self.card()
        self.say({"ergebnis": "fertig", "text": "Fertig.", "compact": True})
        lane.tick(self.cfg)
        self.assertEqual(self.runs()[0]["metadata"]["kontext"]["verdichtet_um"], "2026-12-04T10:00:00Z")

    def test_a_lost_session_starts_again_with_the_whole_card(self):
        self.card()
        self.say({"ergebnis": "frage", "text": "Welche Farbe?"}, {"missing": True}, {"ergebnis": "fertig", "text": "Fertig."})
        lane.tick(self.cfg)
        self.comment("t_1", "du", "Rot")
        self.assertEqual(lane.tick(self.cfg), "fertig")
        third = self.claude_calls()[2]
        self.assertIn("--session-id", third["argv"])
        self.assertIn("Baue ein Weltraumspiel.", third["prompt"])

    def test_refused_tools_are_named_on_a_question(self):
        self.card()
        self.say({"ergebnis": "frage", "text": "Darf ich bauen?", "denied": [{"tool_name": "Bash"}]})
        lane.tick(self.cfg)
        self.assertIn("Bash", self.row("SELECT body FROM task_comments ORDER BY id")[0]["body"])

    def test_only_claude_cards_are_worked(self):
        self.card(assignee="qwen")
        self.assertIsNone(lane.tick(self.cfg))
        self.assertEqual(self.claude_calls(), [])


class NotOnFamilyData(Board):
    def test_a_card_with_a_folder_outside_the_board_is_refused_before_the_claim(self):
        # ADR 0032: the runner never runs Claude in a folder the board does not own
        for tid, kind, path in (("t_1", "dir", "/mnt/data/immich"), ("t_2", "dir", str(self.root / "workspaces" / ".." / "..")),
                                ("t_3", "worktree", None), ("t_4", "dir", "relative/path")):
            self.card(tid, kind=kind, path=path)
            self.assertEqual(lane.work(self.cfg, self.row("SELECT * FROM tasks WHERE id=?", tid)[0]), "abgelehnt", tid)
            self.assertEqual(self.status(tid), "blocked")
        self.assertFalse([c for c in self.calls() if c["argv"][0] == "claim"])
        self.assertEqual(self.claude_calls(), [])
        self.assertIn("Arbeitsordnern des Auftragsbretts", self.row("SELECT body FROM task_comments ORDER BY id")[0]["body"])

    def test_a_folder_inside_the_board_is_worked(self):
        inner = self.root / "workspaces" / "spiel"
        self.card(kind="dir", path=str(inner))
        self.say({"ergebnis": "fertig", "text": "Fertig."})
        self.assertEqual(lane.tick(self.cfg), "fertig")

    def test_a_model_test_folder_is_worked_and_nothing_beside_it(self):
        # werkstatt modelltest run claude: its cards work in throwaway folders under its results
        karten = self.dir / "modelltest" / "karten"
        (karten / "lauf" / "basis-pal-1").mkdir(parents=True)
        (self.dir / "modelltest" / "laeufe").mkdir()
        self.card("t_1", kind="dir", path=str(karten / "lauf" / "basis-pal-1"))
        self.say({"ergebnis": "fertig", "text": "Fertig."})
        self.assertEqual(lane.tick(self.cfg), "fertig")
        self.card("t_2", kind="dir", path=str(self.dir / "modelltest" / "laeufe"))
        self.assertEqual(lane.work(self.cfg, self.row("SELECT * FROM tasks WHERE id=?", "t_2")[0]), "abgelehnt")
        self.assertEqual(lane.config_from_env({})["roots"][1], "/auftragsbrett/modelltest", "on the board, not dev's /workspace (#1402)")

    def test_a_model_tests_level_is_claudes_effort_and_every_run_says_what_it_used(self):
        # owner 2026-12-06: the same model at different thinking levels; the frame beside the card's folder names
        # Claude Code's --effort, the run records it and its tokens (Claude Code's result, every model summed)
        karten = self.dir / "modelltest" / "karten" / "lauf"
        for stamm, rahmen in (("a", {"aufwand": "max"}), ("b", {"aufwand": "sehr"}), ("c", None)):
            (karten / stamm).mkdir(parents=True)
            if rahmen:
                (karten / f"{stamm}.rahmen.json").write_text(json.dumps(rahmen))
        (karten / "d").mkdir()
        os.symlink(karten / "a.rahmen.json", karten / "d.rahmen.json")    # a worker's link is not followed
        for tid, stamm, effort in (("t_1", "a", "max"), ("t_2", "b", None), ("t_3", "c", None), ("t_4", "d", None)):
            self.card(tid, kind="dir", path=str(karten / stamm))
            self.assertEqual(lane.tick(self.cfg), "fertig", tid)
            argv = self.claude_calls()[-1]["argv"]
            self.assertEqual(argv[argv.index("--effort") + 1] if "--effort" in argv else None, effort, tid)
            meta = self.runs(tid)[0]["metadata"]
            self.assertEqual(meta["aufwand"], effort, tid)
            self.assertEqual(meta["verbrauch"], {"prompt": 9 + 31000 + 700 + 1, "antwort": 55, "denken": 20, "cache": 31000,
                                                 "zuege": 2, "kosten_usd": 0.25}, tid)
        ws = self.root / "workspaces" / "t_5"   # a household card: no frame is read beside it
        ws.mkdir(parents=True)
        Path(str(ws) + ".rahmen.json").write_text(json.dumps({"aufwand": "max"}))
        self.assertIsNone(lane.rahmen_aufwand(self.cfg, str(ws)))
        self.assertIsNone(lane.verbrauch({"type": "result", "modelUsage": {"x": {"contextWindow": 1}}}), "no counts became 0")
        self.assertIsNone(lane.verbrauch(None))

    def test_a_model_test_card_ends_with_claudes_self_assessment_and_the_folder_stays_as_it_was(self):
        # laib#1509: the same question the lane qwen asks, one turn, no tools, in an empty folder; only when the
        # frame says so, recorded on the run before the card ends
        karten = self.dir / "modelltest" / "karten" / "lauf"
        for stamm, rahmen in (("a", {"kalibrieren": True}), ("b", {"web": False})):
            (karten / stamm).mkdir(parents=True)
            (karten / stamm / "loesung.py").write_text("def f():\n    return 1\n")
            (karten / f"{stamm}.rahmen.json").write_text(json.dumps(rahmen))
        gefragt = []
        orig = lane.kalibrieren
        lane.kalibrieren = lambda cfg, card, brief, ws, model, **kw: (gefragt.append((card, brief, ws, model)),
                                                                      {"sicher": 80, "weitergeben": False, "grund": "ok", "s": 3.0})[1]
        self.addCleanup(setattr, lane, "kalibrieren", orig)
        self.card("t_1", kind="dir", path=str(karten / "a"), model="claude-opus")
        self.card("t_2", kind="dir", path=str(karten / "b"))
        self.assertEqual(lane.tick(self.cfg), "fertig")
        self.assertEqual(lane.tick(self.cfg), "fertig")
        self.assertEqual(self.runs("t_1")[0]["metadata"]["kalibrierung"]["sicher"], 80)
        self.assertNotIn("kalibrierung", self.runs("t_2")[0]["metadata"], "a frame without it is not asked")
        self.assertEqual([(g[0], g[1], g[3]) for g in gefragt], [("t_1", "Baue ein Weltraumspiel.", "claude-opus")])

        aufrufe = []

        def run(argv, input=None, cwd=None, env=None, **kw):
            aufrufe.append((argv, input, cwd, env))
            return subprocess.CompletedProcess(argv, 0, json.dumps({"type": "result", "result":
                                                                    'Gern: {"sicher": 40, "weitergeben": true, "grund": "Ungetestet."}'}), "")
        k = orig(self.cfg, "t_1", "Schreib f.", str(karten / "a"), "claude-sonnet", run=run)
        self.assertEqual((k["sicher"], k["weitergeben"], k["grund"], k["pruefung"]), (40, True, "Ungetestet.", "nicht gelaufen"))
        argv, frage, cwd, env = aufrufe[0]
        self.assertEqual(argv[argv.index("--tools") + 1], "", "no tool: it cannot change the folder")
        self.assertEqual(argv[argv.index("--model") + 1], "sonnet")
        self.assertIn("--no-session-persistence", argv)
        self.assertNotEqual(os.path.realpath(cwd), os.path.realpath(karten / "a"))
        for teil in ("Schreib f.", "return 1", "Wie sicher bist du, dass die Lösung stimmt (0–100)?", '"grund"'):
            self.assertIn(teil, frage)
        self.assertNotIn("WERKSTATT_GIT_TOKEN", env)
        self.assertEqual((karten / "a" / "loesung.py").read_text(), "def f():\n    return 1\n")
        kaputt = orig(self.cfg, "t_1", "x", str(karten / "a"), None,
                      run=lambda argv, **kw: subprocess.CompletedProcess(argv, 1, "", "kaputt"))
        self.assertIn("unbekannt", kaputt)

    def test_the_lane_searches_the_boxs_searxng_and_never_with_claude_codes_own_web(self):
        # Ablauf L-114. laib#1400: the same search as the lane qwen, `werkstatt suche` on the box's SearXNG;
        # Claude Code's WebSearch (a third party's search) and WebFetch (whole pages) are off on every card, also
        # in bypass. A model test's card gets the search only with web: true in its frame (--web an); without
        # SearXNG no card gets it; the run records what it had.
        self.cfg["suche"] = "http://host.containers.internal:8710/searxng"
        karten = self.dir / "modelltest" / "karten" / "lauf"
        for stamm, rahmen in (("an", {"web": True}), ("aus", {"web": False}), ("alt", None), ("komisch", {"web": "ja"})):
            (karten / stamm).mkdir(parents=True)
            if rahmen is not None:
                (karten / f"{stamm}.rahmen.json").write_text(json.dumps(rahmen))
        for tid, path, web in (("t_1", None, True), ("t_2", karten / "an", True), ("t_3", karten / "aus", False),
                               ("t_4", karten / "alt", False), ("t_5", karten / "komisch", False)):
            self.card(tid, **({"kind": "dir", "path": str(path)} if path else {}))
            self.assertEqual(lane.tick(self.cfg), "fertig", tid)
            call = self.claude_calls()[-1]
            argv = call["argv"]
            verboten = argv[argv.index("--disallowedTools") + 1:]
            self.assertEqual(verboten[:2], ["WebSearch", "WebFetch"], tid)
            self.assertEqual("Bash(werkstatt suche:*)" in argv[argv.index("--allowedTools"):argv.index("--disallowedTools")], web, tid)
            self.assertEqual("Bash(werkstatt suche:*)" in verboten[:3], not web, tid)
            self.assertEqual("WERKSTATT_SUCHE_URL" in call["env"], web, tid)
            self.assertIs(self.runs(tid)[0]["metadata"]["web"], web, tid)
        self.cfg["bypass"] = True
        argv = lane.claude_argv(self.cfg, "s-1", False, None, web=True)
        self.assertIn("--dangerously-skip-permissions", argv)
        self.assertEqual(argv[argv.index("--disallowedTools") + 1:argv.index("--disallowedTools") + 3], ["WebSearch", "WebFetch"])
        self.cfg["suche"] = ""
        self.assertFalse(lane.rahmen_web(self.cfg, str(karten / "an")), "a search without SearXNG")
        self.assertFalse(lane.rahmen_web(self.cfg, ""))

    def test_a_model_test_folder_the_lane_does_not_see_is_refused_before_the_claim(self):
        # field bug 2026-12-06: the lane had no /workspace; the claim made an empty folder in its own layer and
        # Claude worked there, beside the card's files. A folder outside the board must already be there.
        gone = self.dir / "modelltest" / "karten" / "lauf" / "basis-pal-1"
        self.card(kind="dir", path=str(gone))
        self.assertEqual(lane.tick(self.cfg), "abgelehnt")
        self.assertEqual(self.status(), "blocked")
        self.assertFalse(gone.exists(), "no claim, so no empty folder")
        self.assertFalse([c for c in self.calls() if c["argv"][0] == "claim"])
        self.assertEqual(self.claude_calls(), [])
        self.assertIn("sieht die Claude-Spur nicht", self.row("SELECT body FROM task_comments ORDER BY id")[0]["body"])
        self.card("t_2", kind="dir", path=str(self.root / "workspaces" / "neu"))   # the board's own: the claim makes it
        self.say({"ergebnis": "fertig", "text": "Fertig."})
        self.assertEqual(lane.tick(self.cfg), "fertig")

    def test_claude_gets_a_clean_environment(self):
        self.card()
        self.say({"ergebnis": "fertig", "text": "Fertig."})
        os.environ["WERKSTATT_SSH_PASSWORD"] = "geheim"
        try:
            lane.tick(self.cfg)
        finally:
            del os.environ["WERKSTATT_SSH_PASSWORD"]
        env = self.claude_calls()[0]["env"]
        self.assertNotIn("WERKSTATT_SSH_PASSWORD", env)
        self.assertNotIn("HERMES_KANBAN_HOME", env, "Claude does not write the board; the runner ends the run")
        self.assertIn("CLAUDE_CODE_OAUTH_TOKEN", env)
        self.assertIn("GH_TOKEN", env)
        for c in self.claude_calls() + self.calls():
            self.assertNotIn("sk-ant-oat-test", json.dumps(c["argv"]), "a token on argv shows in ps")
            self.assertNotIn("github_pat_test", json.dumps(c["argv"]))


    def test_a_probe_cards_session_marks_what_it_proposes(self):
        # laib ADR 0039 §6, Ablauf L-120: a card Homes' „Ausprobieren“ filed (the door's metadata.probe, Hermes'
        # tenant "probe") runs with LAIB_PROBE, so laib marks each call X-Laib-Probe; no other card does
        self.card("t_1", tenant="probe")
        self.card("t_2", body="Ausprobieren steht nur im Text, die Karte ist keine Probe.")
        self.say({"ergebnis": "fertig", "text": "Fertig."}, {"ergebnis": "fertig", "text": "Fertig."})
        lane.tick(self.cfg)
        lane.tick(self.cfg)
        envs = [c["env"] for c in self.claude_calls()]
        self.assertEqual(["LAIB_PROBE" in e for e in envs], [True, False], envs)


class Restart(Board):
    def test_a_running_claude_card_at_start_is_given_back(self):
        self.card(status="running")
        self.card("t_2", status="running", assignee="qwen")
        self.assertEqual(lane.release_orphans(self.cfg), ["t_1"])
        self.assertEqual((self.status("t_1"), self.status("t_2")), ("ready", "running"))

    def test_switched_off_by_default(self):
        self.assertFalse(lane.config_from_env({})["enabled"])
        self.assertEqual(lane.config_from_env({})["db"], "/auftragsbrett/kanban/boards/haus/kanban.db")


class Unit(unittest.TestCase):
    def test_the_lane_is_its_own_container_with_its_own_home(self):
        unit = (TPL / "werkstatt-claudelane.container").read_text()
        self.assertIn("Environment=WERKSTATT_ROLE=claudelane", unit)
        self.assertIn("Environment=HERMES_KANBAN_HOME=/auftragsbrett", unit)
        self.assertRegex(unit, r"(?m)^Tmpfs=/run/laib", "its tokens in its own tmpfs (#44)")
        vols = dict(l.split("=", 1)[1].rsplit(":", 1)[0].split(":", 1) for l in unit.splitlines() if l.startswith("Volume="))
        self.assertEqual(vols.get("${DATA_DIR}/werkstatt/claudelane"), "/home/dev", "one ~/.claude.json, one writer")
        self.assertEqual(vols.get("${DATA_DIR}/auftragsbrett"), "/auftragsbrett")
        self.assertNotIn("${DATA_DIR}/werkstatt/home", vols)
        # every folder a card may name is mounted here where the dev container (the model test) writes it
        dev = dict(l.split("=", 1)[1].rsplit(":", 1)[0].split(":", 1) for l in (TPL / "werkstatt.container").read_text().splitlines()
                   if l.startswith("Volume="))
        for root in lane.config_from_env({})["roots"]:
            src = [s for s, t in vols.items() if root == t or root.startswith(t.rstrip("/") + "/")]
            self.assertTrue(src, f"{root}: not mounted in the Claude lane (field bug 2026-12-06)")
            self.assertEqual(dev.get(src[0]), vols[src[0]], f"{root}: the dev container sees another folder there")
        contract = (TPL / "laib.yml").read_text()
        for src in vols:
            self.assertRegex(contract, r"(?m)^  - path: " + re.escape(src) + r"\b", f"{src} is mounted but not declared")
        values = (TPL / "values.example.yml").read_text()
        for var in set(re.findall(r"\$\{([A-Z_]+)\}", unit)) - {"DATA_DIR"}:
            self.assertRegex(values, rf"(?m)^{var}:", f"{var} has no value")

    def test_the_image_starts_the_runner_in_its_role(self):
        entry = (HERE / "entrypoint.sh").read_text()
        self.assertIn('"claudelane" ]; then', entry)
        self.assertIn("/opt/werkstatt/claudelane.py", entry)
        self.assertIn("COPY claudelane.py /opt/werkstatt/claudelane.py", (HERE / "Containerfile").read_text())


class Takt(unittest.TestCase):
    """owner 2026-12-06: the Claude lane's model test took a minute per 10-second card. After a worked card
    the board is empty for a few seconds (the test scores and archives before it posts the next), and the
    lane slept its long interval. Now it looks every few seconds for half a minute, and idle keeps the long one."""

    def lauf(self, karte_ab):
        """a simulated clock: a card is worked at 0, the next is posted at karte_ab; when is it picked up?"""
        uhr, genommen = [0.0], []
        posted = {"t_1": 0.0, "t_2": karte_ab}

        def tick(cfg):
            for k, t in list(posted.items()):
                if t <= uhr[0]:
                    del posted[k]
                    genommen.append((k, uhr[0]))
                    uhr[0] += 10   # the card's work
                    return "fertig"
            return None

        def sleep(s):
            uhr[0] += s
        cfg = {"enabled": True, "interval_s": 60, "board": "haus"}
        with unittest.mock.patch.object(lane, "release_orphans", lambda c: []):
            lane.schleife(cfg, tick_fn=tick, sleep=sleep, clock=lambda: uhr[0], runden=40)
        return dict(genommen), uhr

    def test_a_card_posted_seconds_after_the_last_is_taken_within_seconds(self):
        genommen, _ = self.lauf(karte_ab=10 + 8)           # 8 s after the first card ended
        self.assertLessEqual(genommen["t_2"] - 18, lane.NACH_S)

    def test_idle_the_lane_keeps_its_long_interval(self):
        cfg = {"interval_s": 60}
        self.assertEqual(lane.pause(cfg, None, 1000), 60)
        self.assertEqual(lane.pause(cfg, 0, lane.NACH_FENSTER_S + 1), 60)   # half a minute after the last card
        self.assertEqual(lane.pause(cfg, 0, 5), lane.NACH_S)
        genommen, _ = self.lauf(karte_ab=10 + 120)          # a card long after: the long interval found it
        self.assertGreater(genommen["t_2"] - 130, lane.NACH_S)


class Wissen(unittest.TestCase):
    def test_the_lane_only_reads_the_knowledge(self):
        # laib#1347, #1402: the lane's folder is read-only and dev's pass applies the owner's „ja“; the
        # lane reads the committed text and never decides
        with tempfile.TemporaryDirectory() as d:
            log, fake = Path(d) / "log", Path(d) / "werkstatt-wissen"
            fake.write_text(f"#!/bin/sh\necho \"$1\" >> {log}\n[ \"$1\" = text ] && echo '- Erst die Entscheidung, dann die Folgen.'\nexit 0\n")
            fake.chmod(0o755)
            out = lane.wissen({"wissen": str(fake)})
            self.assertEqual(log.read_text().split(), ["text"])
            self.assertIn("- Erst die Entscheidung, dann die Folgen.", out)
            fake.write_text("#!/bin/sh\nexit 1\n")
            self.assertEqual(lane.wissen({"wissen": str(fake)}), "", "a knowledge that cannot be read stops the card")


if __name__ == "__main__":
    unittest.main()

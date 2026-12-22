#!/usr/bin/env python3
"""`werkstatt-claudelane` — Claude Code works the Auftragsbrett's cards assigned to `claude` (laib ADR 0038 §3).

The board is stock Hermes Kanban. `claude` is no Hermes profile, so the
dispatcher leaves such a card `ready` (skipped_nonspawnable) and this loop
pulls it, one card at a time, with the board's own CLI:

  list --assignee claude --status ready --json → claim --ttl → context →
  `claude -p` in the card's workspace → complete | block | comment + block

What carries the design:

  THE LIMITS LIVE HERE, NOT IN THE PROMPT. The longest run
    is a subprocess timeout; the folder a card may work in is checked before
    the claim and again on the path the claim resolved; Claude never touches
    the board itself, the runner ends every run.

  THE CLAIM IS AS LONG AS THE RUN. Measured in Hermes v0.22.2's code
    (hermes_cli/kanban_db_dispatch.py heartbeat_worker): `hermes kanban
    heartbeat` only stamps `last_heartbeat_at` and an event, it does NOT move
    `claim_expires`; the extending `heartbeat_claim` matches the claimer's
    `host:pid`, which is the short-lived CLI process, and no command exposes
    it. So the claim's TTL is the longest run plus a margin, and the
    heartbeat is a liveness sign on the card only. A claim from the CLI has no
    `worker_pid`, so the dispatcher's crash sweep leaves it alone; only the
    TTL ends it, back to `ready`.

  THE CARD KEEPS ITS CONVERSATION. Each run records its Claude session in
    the run's metadata (`sitzung`). When the card comes back to `ready` — the
    owner answered a question in the Homes app (`laib_auftrag schreibe`, a
    comment from „du“ that unblocks it), or this loop saw such a comment on a
    blocked card and unblocked it — the next run resumes that session with
    `--resume` and gets only the new messages: chatting with the card.

  ONE ANSWER PER RUN, IN GERMAN. Claude ends with a structured answer
    (`--json-schema`): fertig (one sentence), frage (a question, optional
    choices → `metadata.wahl`) or gescheitert (reason and next step). Every
    other ending (a timeout, no answer, an error) becomes comment + block
    with a plain German reason. Every run writes `kontext` (tokens used,
    the window, when Claude Code compacted) into the run's metadata.

  THE CARD SAYS WHAT CLAUDE DOES NOW (laib Ablauf L-111, owner 2026-12-06:
    „nicht 20 Minuten auf einen Zwischenstand warten“). Claude Code's stream
    (stream-json) names every tool call before it runs; while Claude works
    the runner reads the stream every CLAUDELANE_STAND_S and writes the
    newest call's step into the run's metadata as `stand` {text, seit,
    schritte}, the same words as the qwen lane's (brett_kontext.py's
    schritt_claude: a fixed table, Bash by its command, WebFetch by host
    only, no path or value). Nothing runs inside Claude for it, and Claude
    still never touches the board; complete and block replace the
    metadata, so the line ends with the run. The lane comments only at the
    end of a run, so the interim-comment schedule has nothing to hold here.

  BLOCK CARRIES NO METADATA IN THE CLI. `hermes kanban block` has no
    `--metadata`; the runner writes the blocked run's metadata row itself
    (task_runs.metadata, the column `complete --metadata` fills).

  HERMES' LOOP BREAKER SEES A CHAT AS A LOOP. Two blocks of the same kind
    after an unblock route a card to `triage` (BLOCK_RECURRENCE_LIMIT 2,
    kanban_db.py _route_block), and nothing but an LLM sweep leaves triage.
    A question answered and a new question is a conversation, not a loop, so
    the runner alternates the kind (needs_input, then untyped) and marks what
    a block means in `metadata.ergebnis` (frage | gescheitert).

  „ANHALTEN“ STOPS CLAUDE (owner 2026-12-05, „Besprechung als Normalfall“).
    The owner may put a running card back into Besprechung (Hermes'
    triage) from the Homes app. Hermes ends the run and frees the claim but
    cannot signal this process (another container), so while Claude runs
    the runner looks at the card every CLAUDELANE_WATCH_S; once the run is
    no longer its own, Claude is stopped and the run keeps its session
    (`sitzung`, `ergebnis` angehalten) for the next „Los“, which resumes it
    with the brief as it is then.

  THE CARD NAMES ITS CLAUDE (owner 2026-12-06). A card's model field
    (Hermes' `model_override`) is empty or `claude` for Claude Code's
    default, `claude-sonnet` or `claude-opus` for `--model sonnet|opus`
    (the CLI's aliases, the latest of each, never a dated id); any other
    value runs the default. Which model answered is the run's `modell`
    (the stream's init message), so a model test can say what it measured.
    A model test's card may name its thinking level beside its folder
    (`<folder>.rahmen.json`, `aufwand`): Claude Code's `--effort` (low …
    max), recorded as the run's `aufwand`, and whether it gets the web
    search (`web: true`, `--web an`; recorded as the run's `web`). Every
    card has Claude Code's WebSearch and WebFetch off; it searches the web
    with `werkstatt suche` on the box's SearXNG, as the lane qwen does
    (laib#1400). Every run also writes what it
    used (`verbrauch`: tokens in with the cache, out, thinking, turns, cost,
    from Claude Code's result), so a model test can count tokens per point.

  THE BRIEF IS THE TASK. A card's body is its brief (Was · Fertig, wenn …
    · Grenzen), written in the Besprechung with the household model; its
    comments before the first run are that talk, for reference only.

Never on family data (ADR 0032): the Werkstatt mounts none, and a card whose
workspace is outside the board's workspaces is refused before it is claimed.
The one other folder a card may name is the model test's (`werkstatt
modelltest run claude`: its cards work in throwaway folders on the board,
/auftragsbrett/modelltest; not in the dev container's /workspace, which
this container does not mount since #1402).
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import signal
import socket
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

LANE = "claude"
# a card's model → `claude -p --model`; None: Claude Code's default (laib ADR 0038, owner 2026-12-06)
MODELLE = {"claude": None, "claude-sonnet": "sonnet", "claude-opus": "opus"}
AUFWAND = ("low", "medium", "high", "xhigh", "max")   # Claude Code's --effort, a model test's thinking level
ANHAENGE_MAX, ANHANG_BYTES = 10, 20 << 20   # files a run may hand the owner, and the largest
PROFILE_ENV = "HERMES_PROFILE_NAME"  # the board's author of the runner's comments and blocks
SCHEMA = {
    "type": "object",
    "properties": {
        "ergebnis": {"type": "string", "enum": ["fertig", "frage", "gescheitert"]},
        "text": {"type": "string", "minLength": 1},
        "wahl": {"type": "array", "items": {"type": "string"}, "maxItems": 4},
        # files for the owner, paths inside the card's folder: the runner attaches them (laib#1489)
        "anhaenge": {"type": "array", "items": {"type": "string"}, "maxItems": ANHAENGE_MAX},
    },
    "required": ["ergebnis", "text"],
    "additionalProperties": False,
}
PROTOCOL = """\
---
You are the Claude lane of the household's Auftragsbrett (laib ADR 0038). The
card above is your order; the folder you run in is the card's workspace.
- The Werkstatt's guide is /opt/werkstatt/guide/ (apps.md: a small app or page
  under its own name; templates.md: a Laib template; skills/). Its rules hold:
  you propose, Laib changes the box (laib propose, then the owner decides).
  You reach Laib as the hand arbeiter: read the box and propose, nothing
  else (laib alone lists what you may call). A repo you work on you clone
  into this folder from GitHub; the Werkstatt's /workspace is not here.
- The card's attachments: {attachments}
- Your task is the card's body, its brief (Was · Fertig, wenn … · Grenzen).
  Comments before your first run are the Besprechung that wrote it (the owner
  and „hausmodell“, the household model): read them for context only.
- What you can do here and how, and what you cannot and what to do instead:
  /opt/werkstatt/guide/faehigkeiten.md (`werkstatt-faehig zeigen`). What you
  can do, you do; never tell the owner to do it himself. Home Assistant's
  devices and automations, a measurement from a phone, a repair of a red
  service, a pull request: all yours, each behind its own gate.
- To hand the owner a file (a YAML, a guide, a picture), put it in this
  folder and name its path in "anhaenge"; the Werkstatt attaches it to the
  card. Never a secret.
- Never read or touch the family's data (laib ADR 0032): a card is no Einblick.
- Done means the card's acceptance criteria are met and measured (laib#1566).
  Before you build, write the brief's „Fertig, wenn …“ as pruefe.py in this
  folder: one line per point, „ok: <Satz>“ or „fehlt: <Satz>“, exit 0 only
  when every point holds (`werkstatt-fertig vorlage` gives a start; the skill
  these-log-auswertung). Run it with `werkstatt-fertig` as you go: each check
  shows on the card as a „Zwischenstand“. When you answer fertig, the
  Werkstatt runs it once more and quotes it in the card's closing note
  (a card without a check closes as „Nicht gemessen“); while it is red you
  get the card back with what is missing and go on, another way if needed;
  after a few tries you ask the owner what to decide. Stop earlier only for
  a decision that is his.
- A card you filed in the Inbox (laib propose, laib repair, laib-app ship)
  is not done while it waits for the owner's tap: answering fertig then
  keeps the card open, waiting. Once he decided, the Werkstatt gives you
  the card back with what he decided: measure again (laib-app ship <name>
  once more, laib-app check, laib-app look, werkstatt-fertig) and answer
  fertig only when that is green.
- When the owner corrected you on this card, propose one line for the
  Werkstatt's knowledge before you end: werkstatt-wissen vorschlagen "…"
  --karte <this card's id>. You never write the knowledge yourself.
- End with the structured answer, its text in German for the owner, written
  by the guide's skill schreib-fuer-menschen (here its short form): the effect for
  him first, words a reader without context understands, du; ask only on a
  real trade-off, each choice saying what it does; what happens if he does
  nothing, about four short lines, no „Ich habe …“:
  ergebnis "fertig": one sentence, what is done and where to see it; only
  when something that measures confirms the card's „Fertig, wenn …“, never
  your own reading: a Werkstatt session is reachable only when `laib status
  werkstatt` is green, and the lane keeps such a card open otherwise;
  ergebnis "frage": one question; when it is a choice, the choices in "wahl"
  (two to three short answers, the recommended one first);
  ergebnis "gescheitert": the reason and the next step, two sentences.
"""
NACHBESSERN = """\
You answered „fertig“, and the Werkstatt ran the card's check (pruefe.py in
this folder):

{text}

Carry on with the card. End with the structured answer as before.
"""
RESUME = """\
The card's brief now (it may have changed since your last run):

{brief}

New messages on the card since your last answer:

{messages}

Carry on with the card. End with the structured answer as before.
"""


def jlog(level: str, message: str, **args: object) -> None:
    sys.stdout.write(json.dumps({"level": level, "tag": "claudelane", "message": message, "args": args}) + "\n")
    sys.stdout.flush()


def config_from_env(environ=os.environ) -> dict:
    home = environ.get("HERMES_KANBAN_HOME") or "/auftragsbrett"
    board = environ.get("CLAUDELANE_BOARD") or "haus"
    root = Path(home) / "kanban" if board == "default" else Path(home) / "kanban" / "boards" / board
    # the same pins Hermes honours (kanban_db.py _board_path)
    db = environ.get("HERMES_KANBAN_DB") or str(Path(home) / "kanban.db" if board == "default" else root / "kanban.db")
    workspaces = environ.get("HERMES_KANBAN_WORKSPACES_ROOT") or str(root / "workspaces")
    attachments = environ.get("HERMES_KANBAN_ATTACHMENTS_ROOT") or str(root / "attachments")
    max_run = int(environ.get("CLAUDELANE_MAX_RUN_S") or 7200)
    return {
        "enabled": (environ.get("CLAUDELANE_ENABLED") or "false").strip().lower() in ("1", "true", "yes", "on"),
        "hermes": environ.get("CLAUDELANE_HERMES") or "hermes",
        "claude": environ.get("CLAUDELANE_CLAUDE") or "claude",
        "home": home,
        "board": board,
        "db": db,
        "workspaces": workspaces,
        # the board's workspaces, and the model test's throwaway folders
        "roots": [workspaces, environ.get("CLAUDELANE_MODELLTEST") or str(Path(home) / "modelltest")],
        "attachments": attachments,
        "max_run_s": max_run,
        "ttl_s": max_run + 600,  # the claim outlives the run: the runner ends it, never the TTL
        "heartbeat_s": int(environ.get("CLAUDELANE_HEARTBEAT_S") or 300),
        "watch_s": int(environ.get("CLAUDELANE_WATCH_S") or 20),
        "stand_s": float(environ.get("CLAUDELANE_STAND_S") or 3),
        "interval_s": int(environ.get("CLAUDELANE_INTERVAL_S") or 60),
        "owner": environ.get("CLAUDELANE_OWNER_AUTHOR") or "du",
        "bypass": (environ.get("WERKSTATT_PERMISSION_MODE") or "default") == "bypass",
        "user_home": environ.get("HOME") or "/home/dev",
        "oauth": environ.get("CLAUDE_CODE_OAUTH_TOKEN") or "",
        "git_token": environ.get("WERKSTATT_GIT_TOKEN") or "",
        "wissen": environ.get("CLAUDELANE_WISSEN") or "werkstatt-wissen",
        # the box's own SearXNG (laib#1400): `werkstatt suche`, the lane qwen's search; empty: none
        "suche": environ.get("WERKSTATT_SUCHE_URL") or "",
        # the lane's capabilities measured hourly as a card has them (laib#1489); empty: not measured
        "faehig": environ.get("CLAUDELANE_FAEHIG", "werkstatt-faehig"),
        # dev's proxy, which five of those capabilities go through (werkstattctl.PROXY_SOCKET)
        "proxy": environ.get("WERKSTATT_PROXY") or "/run/werkstatt-proxy/dienste.sock",
    }


# ── the board, through its CLI ───────────────────────────────────────────────


def hermes(cfg: dict, *args: str, card: str = "", run: int | None = None) -> tuple[int, str, str]:
    """One `hermes kanban` call. With card and run the call proves it owns the
    run (HERMES_KANBAN_TASK / _RUN_ID, the worker protocol), which `complete`
    needs on a live claim."""
    env = {"PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"), "HOME": cfg["user_home"],
           "LANG": "C.UTF-8", "HERMES_KANBAN_HOME": cfg["home"], PROFILE_ENV: LANE}
    for pin in ("HERMES_KANBAN_DB", "HERMES_KANBAN_WORKSPACES_ROOT", "HERMES_KANBAN_ATTACHMENTS_ROOT"):
        if os.environ.get(pin):
            env[pin] = os.environ[pin]
    if card and run is not None:
        env.update(HERMES_KANBAN_TASK=card, HERMES_KANBAN_RUN_ID=str(run))
    try:
        p = subprocess.run([cfg["hermes"], "kanban", "--board", cfg["board"], *args],
                           env=env, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, "", str(e)
    return p.returncode, p.stdout, p.stderr


def hermes_json(cfg: dict, *args: str):
    rc, out, err = hermes(cfg, *args, "--json")
    if rc != 0:
        raise RuntimeError(f"hermes kanban {args[0]}: {err.strip()[:300]}")
    return json.loads(out or "null")


def cards(cfg: dict, status: str) -> list[dict]:
    return hermes_json(cfg, "list", "--assignee", LANE, "--status", status) or []


def inside(path: str, roots: list[str]) -> bool:
    real = os.path.realpath(path)
    for root in roots:
        r = os.path.realpath(root)
        if real == r or real.startswith(r.rstrip("/") + "/"):
            return True
    return False


def workspace_allowed(cfg: dict, task: dict) -> bool:
    """A scratch card without a path lands in the board's workspaces; any
    other card names a path, and it must be in there too (ADR 0032)."""
    kind, path = task.get("workspace_kind") or "scratch", task.get("workspace_path")
    if kind == "scratch" and not path:
        return True
    return bool(path) and os.path.isabs(path) and inside(path, cfg["roots"])


def workspace_unseen(cfg: dict, task: dict) -> bool:
    """A folder outside the board's own workspaces (the model test's) is made
    by whoever filed the card; when this container does not see it, the claim
    would make an empty one here and Claude would work beside the card's files
    (field bug 2026-12-06: the lane had no /workspace mounted)."""
    path = task.get("workspace_path")
    return bool(path) and not inside(path, [cfg["workspaces"]]) and not os.path.isdir(path)


def current_run(show: dict) -> int | None:
    open_ = [r for r in show.get("runs") or [] if not r.get("ended_at")]
    return int(open_[-1]["id"]) if open_ else None


def last_session(show: dict) -> tuple[str, int]:
    """The Claude session of the card's last run that recorded one, and when it ended."""
    for r in reversed(show.get("runs") or []):
        meta = r.get("metadata") or {}
        if r.get("ended_at") and meta.get("sitzung"):
            return str(meta["sitzung"]), int(r["ended_at"])
    return "", 0


def last_block(show: dict) -> tuple[str | None, int]:
    """The kind and time of the card's last block event."""
    for e in reversed(show.get("events") or []):
        if e.get("kind") in ("blocked", "block_loop_detected"):
            return (e.get("payload") or {}).get("kind"), int(e.get("created_at") or 0)
    return None, 0


def block_kind(show: dict, wanted: str) -> str | None:
    """Two blocks of one kind after an unblock send Hermes' card to triage; a
    conversation alternates (see the module's docstring)."""
    prev, _ = last_block(show)
    return None if prev == wanted else wanted


def still_mine(cfg: dict, card: str, run: int) -> bool:
    """Is the card still running on this run? False once the owner put it back into Besprechung („Anhalten“)
    or Hermes took the run back; a board that cannot be read now counts as still ours (looked at again)."""
    try:
        con = sqlite3.connect(f"file:{cfg['db']}?mode=ro", uri=True, timeout=10)
        try:
            row = con.execute("SELECT status, current_run_id FROM tasks WHERE id = ?", (card,)).fetchone()
        finally:
            con.close()
    except sqlite3.Error:
        return True
    return row is not None and row[0] == "running" and row[1] == run


def set_run_metadata(cfg: dict, card: str, run: int, meta: dict) -> bool:
    """The blocked run's metadata, which `hermes kanban block` cannot write."""
    try:
        con = sqlite3.connect(cfg["db"], timeout=30)
        try:
            with con:
                cur = con.execute("UPDATE task_runs SET metadata = ? WHERE id = ? AND task_id = ?",
                                  (json.dumps(meta, ensure_ascii=False), run, card))
            return cur.rowcount == 1
        finally:
            con.close()
    except sqlite3.Error as e:
        jlog("warn", "the run's metadata was not written", card=card, run=run, error=str(e)[:200])
        return False


def merge_run_metadata(cfg: dict, card: str, run: int, key: str, value) -> bool:
    """One key of the running run's metadata, the rest kept (as laib-kontext writes `kontext` and `stand`)."""
    try:
        con = sqlite3.connect(cfg["db"], timeout=5)   # a busy board costs the line a beat, never the run
        try:
            with con:
                row = con.execute("SELECT metadata FROM task_runs WHERE id = ? AND task_id = ?", (run, card)).fetchone()
                if row is None:
                    return False
                try:
                    meta = json.loads(row[0]) if row[0] else {}
                except ValueError:
                    meta = {}
                meta = meta if isinstance(meta, dict) else {}
                meta[key] = value
                con.execute("UPDATE task_runs SET metadata = ? WHERE id = ? AND task_id = ?",
                            (json.dumps(meta, ensure_ascii=False), run, card))
            return True
        finally:
            con.close()
    except sqlite3.Error:
        return False


def _schritte_modul():
    """brett_kontext.py beside this file (the repo's werkstatt/, the image's /opt/werkstatt): its step table."""
    try:
        spec = importlib.util.spec_from_file_location("brett_kontext", os.path.join(os.path.dirname(os.path.realpath(__file__)), "brett_kontext.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception:   # noqa: BLE001 — without it the card shows no line, the run goes on
        return None


class Stand:
    """The run's live line from Claude Code's stream: the newest tool call's step, the calls so far; and in `skills`
    the guide's skills it opened, beside those it was given (brett_skills.py)."""

    def __init__(self, schritt=None, S=None, skills=None):
        mod = None if schritt else _schritte_modul()
        self.schritt = schritt or (mod.schritt_claude if mod else None)
        self.ab, self.schritte = 0, 0
        self.S, self.skills, self.neu = S, skills, False

    def von_vorn(self) -> None:
        """The next run of Claude Code writes a new stream."""
        self.ab = 0

    def lesen(self, path: str) -> str | None:
        """The step of the newest tool call written since the last look; None when there is none."""
        if not self.schritt and not self.S:
            return None
        try:
            with open(path, "rb") as f:
                f.seek(self.ab)
                neu = f.read()
        except OSError:
            return None
        ende = neu.rfind(b"\n") + 1   # a line still being written waits for the next look
        self.ab += ende
        text = None
        for line in neu[:ende].decode("utf-8", errors="replace").splitlines():
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if not isinstance(msg, dict) or msg.get("type") != "assistant":
                continue
            for block in (msg.get("message") or {}).get("content") or []:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    name = self.S.geoeffnet(block.get("name"), block.get("input")) if self.S and self.skills else None
                    if name and self.S.merken(self.skills, name):
                        self.neu = True
                    try:
                        text = self.schritt(block.get("name"), block.get("input"))
                    except Exception:   # noqa: BLE001
                        text = None
                    if text:
                        self.schritte += 1
        return text

    def schreiben(self, cfg: dict, card: str, run: int, path: str) -> bool:
        text = self.lesen(path)
        if self.neu:
            self.neu = not merge_run_metadata(cfg, card, run, "skills", self.skills)
        if not text:
            return False
        return merge_run_metadata(cfg, card, run, "stand", {
            "text": text, "seit": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "schritte": self.schritte})


# ── Claude Code ──────────────────────────────────────────────────────────────


PROBE = "probe"   # a trial's card (laib ADR 0039 §6): the Bote's door stores metadata.probe as Hermes' tenant


def is_probe(task: dict | None) -> bool:
    """A card Homes' „Ausprobieren“ filed: its session's proposals are Probes."""
    return (task or {}).get("tenant") == PROBE


def claude_env(cfg: dict, card: str, probe: bool = False, web: bool = False, workspace: str = "") -> dict:
    """A clean environment: none of the container's other secrets reach the run. A trial's card runs with
    LAIB_PROBE, so `laib` (and Claude Code's headersHelper `laib --headers`) marks each call X-Laib-Probe.
    WERKSTATT_KARTE and _ORDNER: the Werkstatt's `laib` notes a proposal's Inbox card in the card's folder
    (werkstatt-fertig, werkstatt-wecken; owner's audit 2026-12-14)."""
    env = {"HOME": cfg["user_home"], "USER": "dev", "LOGNAME": "dev", "SHELL": "/bin/bash", "LANG": "C.UTF-8",
           "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"), "LAIB_SESSION": f"auftrag-{card}"[:60],
           # one knowledge (laib#1347): Claude proposes lines with werkstatt-wissen, it keeps no memory of its own
           "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
           "DISABLE_AUTOUPDATER": "1"}   # Claude Code is the image's (laib#1562)
    # the token only while the home has no claude.ai login of its own (#498), as the dev container's profile.d
    if cfg["oauth"] and not (Path(cfg["user_home"]) / ".claude" / ".credentials.json").is_file():
        env["CLAUDE_CODE_OAUTH_TOKEN"] = cfg["oauth"]
    if cfg["git_token"]:
        env["GH_TOKEN"] = cfg["git_token"]  # gh for issues and pull requests; git has the credential store
    if probe:
        env["LAIB_PROBE"] = "1"
    if workspace:
        env.update(WERKSTATT_KARTE=card, WERKSTATT_KARTE_ORDNER=workspace)
        env["HERMES_KANBAN_WORKSPACE"] = workspace   # werkstatt-fertig and the card's logbook, as the lane qwen has it (laib#1565)
    if web and cfg.get("suche"):
        env["WERKSTATT_SUCHE_URL"] = cfg["suche"]   # werkstatt suche: the same SearXNG the lane qwen asks
    return env


# Claude Code's own web tools are off on every card (laib#1400): WebSearch asks a third party's search, and
# WebFetch reads whole pages (ADR 0025 rejected fetching pages); the lane searches as the lane qwen does
OHNE_WEB = ["WebSearch", "WebFetch"]
SUCHE = "Bash(werkstatt suche:*)"
# what every card may run in default mode too: the commands behind the capabilities the matrix promises
# this lane (werkstatt/faehig.py, guide/faehigkeiten.md, laib#1489), each behind its own gate — reading,
# the Inbox (laib propose, repair; the hand arbeiter refuses the rest), the owner's code (automat), the
# person's yes (messen), a pull request; the knowledge (laib#1347) and an issue (laib#1357). Not
# `gh pr merge`: a merge is not the lane's.
ERLAUBT = ["Bash(werkstatt-wissen:*)", "Bash(werkstatt-faehig:*)", "Bash(werkstatt-fertig:*)", "Bash(gh issue create:*)", "Bash(gh issue list:*)",
           "Bash(laib:*)", "Bash(laib-app:*)", "Bash(werkstatt automat:*)", "Bash(werkstatt messen:*)",
           "Bash(werkstatt dienste:*)", "Bash(werkstatt sitzungen:*)", "Bash(git:*)", "Bash(gh repo clone:*)", "Bash(gh pr create:*)",
           "Bash(gh pr view:*)", "Bash(gh pr list:*)", "Bash(gh pr checks:*)"]


def claude_argv(cfg: dict, session: str, resume: bool, attachments: str | None, model: str | None = None,
                effort: str | None = None, web: bool = False) -> list[str]:
    argv = [cfg["claude"], "-p", "--output-format", "stream-json", "--verbose",
            "--json-schema", json.dumps(SCHEMA)]
    if MODELLE.get(model or ""):
        argv += ["--model", MODELLE[model]]
    if effort in AUFWAND:
        argv += ["--effort", effort]
    argv += ["--resume", session] if resume else ["--session-id", session]
    # PERMISSION_MODE (#898) is the owner's: bypass runs every command; default
    # lets Claude edit in the workspace, and what it was refused is said on the card
    argv += ["--dangerously-skip-permissions"] if cfg["bypass"] else ["--permission-mode", "acceptEdits"]
    if not cfg["bypass"]:
        # what every card may run in default mode too: propose a line for the knowledge (laib#1347), and file
        # an issue — the Laib review card's findings (laib#1357); an issue is a proposal, it changes nothing
        argv += ["--allowedTools", *ERLAUBT] + ([SUCHE] if web else [])
    # denied in bypass mode too; without the web (a model test's --web aus) also the box's search
    argv += ["--disallowedTools", *OHNE_WEB, *([] if web else [SUCHE])]
    if attachments:
        argv += ["--add-dir", attachments]
    return argv


def read_stream(path: str) -> tuple[dict | None, str | None, str, str]:
    """The result line, the time of the last compaction, the session id, the model that answered."""
    result, compacted, session, model = None, None, "", ""
    try:
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        lines = []
    for line in lines:
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        if not isinstance(msg, dict):
            continue
        session = msg.get("session_id") or session
        if msg.get("type") == "system" and msg.get("subtype") == "init":
            model = str(msg.get("model") or model)
        if msg.get("type") == "system" and msg.get("subtype") == "compact_boundary":
            compacted = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            stamp = msg.get("timestamp")
            if isinstance(stamp, str) and stamp:
                compacted = stamp
        if msg.get("type") == "result":
            result = msg
    return result, compacted, session, model


def verbrauch(result: dict | None) -> dict | None:
    """What the whole run used, from Claude Code's result (its modelUsage, every model of the run summed):
    input with the cache read and written (prompt), output with the thinking in it (antwort), the thinking,
    the cache read, turns, cost. None when the run gave no result: unknown, never 0 (werkstatt modelltest)."""
    usage = (result or {}).get("modelUsage")
    modelle = [m for m in (usage.values() if isinstance(usage, dict) else []) if isinstance(m, dict)
               and isinstance(m.get("outputTokens"), int)]
    if not modelle:   # a result without counts says nothing: not 0
        return None
    n = lambda k: sum(int(m.get(k) or 0) for m in modelle)   # noqa: E731
    denken = [m["thinkingTokens"] for m in modelle if isinstance(m.get("thinkingTokens"), int)]
    return {"prompt": n("inputTokens") + n("cacheReadInputTokens") + n("cacheCreationInputTokens"),
            "antwort": n("outputTokens"), "denken": sum(denken) if denken else None, "cache": n("cacheReadInputTokens"),
            "zuege": result.get("num_turns") if isinstance(result.get("num_turns"), int) else None,
            "kosten_usd": result.get("total_cost_usd") if isinstance(result.get("total_cost_usd"), (int, float)) else None}


def rahmen(cfg: dict, workspace: str) -> dict | None:
    """A model test's card's frame beside its folder (`<folder>.rahmen.json`, werkstatt modelltest agent.py);
    None for a card outside the model test's folder. Only a regular file (the board is the workers' to
    write: a link is not followed); unreadable: {}."""
    if not workspace or not inside(workspace, cfg["roots"][1:]):
        return None
    try:
        fd = os.open(workspace.rstrip("/") + ".rahmen.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return {}
    with os.fdopen(fd, "rb") as f:
        try:
            r = json.loads(f.read(4096) or b"{}") if stat.S_ISREG(os.fstat(f.fileno()).st_mode) else {}
        except ValueError:
            return {}
    return r if isinstance(r, dict) else {}


def rahmen_aufwand(cfg: dict, workspace: str) -> str | None:
    """The thinking level a model test's card names: Claude Code's --effort, only one of AUFWAND; else none."""
    a = (rahmen(cfg, workspace) or {}).get("aufwand")
    return a if a in AUFWAND else None


def rahmen_web(cfg: dict, workspace: str) -> bool:
    """Does this card get the box's web search (laib#1400)? Not without SearXNG; a model test's card only when
    its frame says web: true (`--web an`), so a run without the setting is measured without the web; every
    other card yes."""
    if not cfg.get("suche"):
        return False
    r = rahmen(cfg, workspace)
    return True if r is None else r.get("web") is True


def rahmen_kalibrieren(cfg: dict, workspace: str) -> bool:
    """Does this model test card end with the self-assessment (laib#1509)? Only when its frame says so."""
    return (rahmen(cfg, workspace) or {}).get("kalibrieren") is True


def _route_modul(name: str = "brett_route"):
    """brett_route.py beside this file: the question the lane qwen asks, word for word (laib#1509); or brett_skills.py"""
    spec = importlib.util.spec_from_file_location(name, os.path.join(os.path.dirname(os.path.realpath(__file__)), name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


KALIBRIER_S = 120   # Claude Code's start included; the lane qwen's question has 60 s on a loaded model


def kalibrieren(cfg: dict, card: str, brief: str, workspace: str, model: str | None, run=subprocess.run,
                clock=time.monotonic) -> dict:
    """The model test's self-assessment at the end of a Claude card, as the lane qwen asks it (brett_route
    kalibrier_text): a fresh look of the same model at the brief, the folder's files and the visible check, one
    turn, no tools, no session kept, run in an empty folder: it reads, it writes nothing, so the score stays
    the folder's. {sicher, weitergeben, grund, s, pruefung} or {unbekannt: why}."""
    t0 = clock()
    try:
        R = _route_modul()
        frage, pruefung = R.kalibrier_text(brief, workspace)
    except Exception as e:   # noqa: BLE001 — the card is scored without it
        return {"unbekannt": f"die Frage ließ sich nicht stellen ({type(e).__name__})", "s": 0.0}
    argv = [cfg["claude"], "-p", "--output-format", "json", "--tools", "", "--no-session-persistence",
            "--strict-mcp-config", "--effort", "low"]
    if MODELLE.get(model or ""):
        argv += ["--model", MODELLE[model]]
    with tempfile.TemporaryDirectory(prefix="claudelane-frage-") as leer:
        try:
            p = run(argv, input=frage, cwd=leer, env=claude_env(cfg, card), capture_output=True, text=True,
                    timeout=KALIBRIER_S)
            wort = (json.loads(p.stdout or "{}") or {}).get("result") if p.returncode == 0 else None
        except (OSError, subprocess.SubprocessError, ValueError, AttributeError) as e:
            return {"unbekannt": f"Claude antwortete nicht ({type(e).__name__})", "s": round(clock() - t0, 1)}
    s = round(clock() - t0, 1)
    if not isinstance(wort, str):
        return {"unbekannt": f"Claude antwortete nicht (Code {p.returncode})", "s": s}
    return R.kalibrier_antwort(wort, pruefung, s)


def kontext(result: dict | None, compacted: str | None) -> dict:
    """Tokens in the window at the run's last model call, the window, the compaction."""
    usage = (result or {}).get("usage") or {}
    last = (usage.get("iterations") or [usage])[-1] or {}
    used = sum(int(last.get(k) or 0) for k in
               ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens"))
    windows = [int(m.get("contextWindow") or 0) for m in ((result or {}).get("modelUsage") or {}).values()]
    return {"benutzt": used, "fenster": max(windows, default=0) or None, "verdichtet_um": compacted}


def run_claude(cfg: dict, card: str, run: int, workspace: str, prompt: str, session: str, resume: bool,
               attachments: str | None, budget: float, model: str | None = None,
               stand: Stand | None = None, effort: str | None = None, probe: bool = False,
               web: bool = False, melder=None) -> tuple[dict | None, str | None, str, str, bool, int]:
    """Claude Code in the card's workspace, the heartbeat and the live line beside it, killed when the budget is spent;
    melder: each new check in the folder as a „Zwischenstand“ on the card (werkstatt-fertig, laib#1566)."""
    stand = stand or Stand()
    stand.von_vorn()
    with tempfile.TemporaryDirectory(prefix="claudelane-") as tmp:
        out = os.path.join(tmp, "stream.jsonl")
        with open(out, "w", encoding="utf-8") as sink:
            try:
                p = subprocess.Popen(claude_argv(cfg, session, resume, attachments, model, effort, web), cwd=workspace,
                                     env=claude_env(cfg, card, probe, web, workspace), stdin=subprocess.PIPE, stdout=sink,
                                     stderr=subprocess.DEVNULL, text=True, start_new_session=True)
            except OSError as e:
                jlog("error", "claude did not start", card=card, error=str(e)[:200])
                return None, None, session, "", False, 127
            try:
                p.stdin.write(prompt)
                p.stdin.close()
            except OSError:
                pass
            start, timed_out = time.monotonic(), False
            beat = geschaut = start
            while True:
                left = budget - (time.monotonic() - start)
                if left <= 0:
                    timed_out = True
                    stop(p)
                    break
                try:
                    p.wait(timeout=min(cfg["stand_s"], cfg["watch_s"], cfg["heartbeat_s"], left))
                    break
                except subprocess.TimeoutExpired:
                    pass
                stand.schreiben(cfg, card, run, out)
                zwischen(cfg, card, run, melder)
                if time.monotonic() - geschaut >= cfg["watch_s"]:
                    geschaut = time.monotonic()
                    if not still_mine(cfg, card, run):   # „Anhalten“: back in Besprechung
                        jlog("info", "the card left this run; Claude stopped", card=card, run=run)
                        stop(p)
                        break
                if time.monotonic() - beat >= cfg["heartbeat_s"]:
                    beat = time.monotonic()
                    hermes(cfg, "heartbeat", card, "--note", "Claude arbeitet", card=card, run=run)
        stand.lesen(out)   # what it opened since the last look
        result, compacted, seen, answered = read_stream(out)
    return result, compacted, seen or session, answered, timed_out, p.returncode if p.returncode is not None else -1


def fertig_modul():
    """werkstatt-fertig beside this file (the repo's werkstatt/, the image's /opt/werkstatt); None without it"""
    try:
        spec = importlib.util.spec_from_file_location("werkstatt_fertig", os.path.join(os.path.dirname(os.path.realpath(__file__)), "fertig.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception:   # noqa: BLE001 — without it a card ends as before
        return None


def zwischen(cfg: dict, card: str, run: int, melder) -> None:
    """a new check of the card's folder as a „Zwischenstand“ comment (the runner writes the board, never Claude)"""
    try:
        text = melder.neu() if melder else None
    except Exception:   # noqa: BLE001 — a half-written log: next time
        text = None
    if text:
        hermes(cfg, "comment", card, "--author", LANE, text, card=card, run=run)


def stop(p: subprocess.Popen) -> None:
    for sig, wait in ((signal.SIGTERM, 20), (signal.SIGKILL, 10)):
        try:
            os.killpg(p.pid, sig)
        except OSError:
            pass
        try:
            p.wait(timeout=wait)
            return
        except subprocess.TimeoutExpired:
            continue


def answer(cfg: dict, result: dict | None, timed_out: bool, rc: int) -> tuple[str, str, list[str]]:
    """(ergebnis, German text, choices) from how the run ended."""
    minutes = cfg["max_run_s"] // 60
    if timed_out:
        return ("gescheitert", f"Claude hat länger als {minutes} Minuten gebraucht und wurde angehalten. "
                "Nächster Schritt: auf der Karte schreiben, ob Claude weitermachen soll, oder den Auftrag kleiner fassen.", [])
    if result is None:
        return ("gescheitert", "Claude Code hat keine Antwort geliefert. Nächster Schritt: in der Werkstatt "
                "„claude“ einmal von Hand starten und die Anmeldung prüfen, dann auf der Karte schreiben.", [])
    if result.get("is_error") or result.get("subtype") != "success":
        return ("gescheitert", "Claude Code hat mit einem Fehler aufgehört (Anmeldung, Kontingent oder Abbruch). "
                "Nächster Schritt: auf der Karte schreiben, dann versucht Claude es in derselben Sitzung noch einmal.", [])
    out = result.get("structured_output")
    if not isinstance(out, dict):
        try:
            out = json.loads(result.get("result") or "")
        except ValueError:
            out = None
    if not isinstance(out, dict) or out.get("ergebnis") not in ("fertig", "frage", "gescheitert") \
            or not str(out.get("text") or "").strip():
        return ("gescheitert", "Claude hat aufgehört, ohne zu sagen, ob es fertig ist. "
                "Nächster Schritt: auf der Karte nachfragen, was der Stand ist.", [])
    text = str(out["text"]).strip()
    wahl = [str(w).strip() for w in out.get("wahl") or [] if str(w).strip()][:4]
    denied = sorted({d.get("tool_name", "") for d in result.get("permission_denials") or [] if d.get("tool_name")})
    if denied and out["ergebnis"] != "fertig":
        text += (f" (Ohne Rückfrage durfte Claude nicht: {', '.join(denied)}; die Werkstatt steht auf "
                 "PERMISSION_MODE default.)")
    return out["ergebnis"], text, wahl if out["ergebnis"] == "frage" else []


def anhaenge_aus(result: dict | None) -> list[str]:
    """the files Claude's structured answer names for the owner (at most ANHAENGE_MAX)"""
    out = (result or {}).get("structured_output")
    if not isinstance(out, dict):
        try:
            out = json.loads((result or {}).get("result") or "")
        except ValueError:
            out = None
    names = out.get("anhaenge") if isinstance(out, dict) else None
    return [str(n).strip() for n in names if str(n).strip()][:ANHAENGE_MAX] if isinstance(names, list) else []


def anhaengen(cfg: dict, card: str, run: int, workspace: str, names: list[str]) -> list[str]:
    """Each named file onto the card (laib#1489: the lane could not hand the owner a file; Claude never touches
    the board, the runner does). Only a regular file inside the card's folder, not through a link, at most
    ANHANG_BYTES; what was refused, by name and why, for the card's text."""
    nicht, base = [], os.path.realpath(workspace)
    for name in names:
        pfad = os.path.normpath(os.path.join(base, name))
        kurz = os.path.basename(name) or name
        if not inside(pfad, [base]) or os.path.realpath(pfad) != pfad:   # outside, or through a link
            nicht.append(f"{kurz} (nicht im Ordner der Karte)")
            continue
        try:
            st = os.lstat(pfad)
        except OSError:
            nicht.append(f"{kurz} (gibt es nicht)")
            continue
        if not stat.S_ISREG(st.st_mode):
            nicht.append(f"{kurz} (keine Datei)")
        elif st.st_size > ANHANG_BYTES:
            nicht.append(f"{kurz} (größer als {ANHANG_BYTES >> 20} MB)")
        elif hermes(cfg, "attach", card, pfad, "--author", LANE, card=card, run=run)[0] != 0:
            nicht.append(f"{kurz} (das Brett nimmt sie nicht an)")
    return nicht


# ── one card ─────────────────────────────────────────────────────────────────


def refuse(cfg: dict, card: str, run: int | None, show: dict, path: str, unseen: bool = False) -> None:
    where = f"diese Karte zeigt auf „{path}“" if path and path != "None" else "diese Karte nennt keinen davon"
    text = (f"Claude arbeitet nur in den Arbeitsordnern des Auftragsbretts; {where}. "
            "Nächster Schritt: die Karte ohne eigenen Ordner neu anlegen.")
    if unseen:
        text = (f"Den Ordner dieser Karte („{path}“) sieht die Claude-Spur nicht: dort fehlen die Dateien, mit denen "
                "die Karte angelegt wurde. Nächster Schritt: prüfen, ob die Werkstatt-Vorlage /workspace auch in "
                "die Claude-Spur einhängt, dann die Karte neu anlegen.")
    hermes(cfg, "comment", card, "--author", LANE, text, card=card, run=run)
    kind = block_kind(show, "capability")
    hermes(cfg, "block", card, *(["--kind", kind] if kind else []), "Abgelehnt: Ordner außerhalb des Bretts",
           card=card, run=run)
    jlog("warn", "card refused: workspace outside the board", card=card, path=path)


def prompt_for(cfg: dict, card: str, show: dict, resume: bool, since: int, attachments: str | None) -> str:
    if resume:
        new = [c for c in show.get("comments") or []
               if int(c.get("created_at") or 0) >= since and c.get("author") != LANE]
        messages = "\n\n".join(f"{c.get('author')}: {c.get('body')}" for c in new) or \
            "(none; the card was put back to you without a message)"
        return RESUME.format(brief=(show.get("task") or {}).get("body") or "(none)", messages=messages)
    rc, ctx, err = hermes(cfg, "context", card)
    if rc != 0:
        raise RuntimeError(f"hermes kanban context: {err.strip()[:300]}")
    return ctx.rstrip() + "\n\n" + PROTOCOL.format(attachments=attachments or "(none)") + wissen(cfg)


def skills_geben(cfg: dict, show: dict, workspace: str, resume: bool):
    """(brett_skills, the run's record `skills`, the text for the prompt): the order's skills by the same table as
    the lane qwen's (its words, its kind by brett_route's rules). A resumed session has them already: the record
    then says what its first run was given. A model test's card gets them only when its frame says so."""
    try:
        S, R = _route_modul("brett_skills"), _route_modul()
    except Exception:   # noqa: BLE001 — without the table a card runs as before
        return None, None, ""
    if resume:
        for r in reversed(show.get("runs") or []):
            alt = (r.get("metadata") or {}).get("skills") if isinstance(r.get("metadata"), dict) else None
            if isinstance(alt, dict) and isinstance(alt.get("gegeben"), list):
                return S, {"gegeben": alt["gegeben"], "geoeffnet": []}, ""
        return S, {"gegeben": [], "geoeffnet": []}, ""
    task, r, namen = show.get("task") or {}, rahmen(cfg, workspace), []
    if r is None or r.get("skills_nach_art") is True:
        text = r["auftrag"] if r and isinstance(r.get("auftrag"), str) else f"{task.get('title') or ''}\n{task.get('body') or ''}"
        namen = S.waehlen(text, R.einordnen(text)[0])
    vor = S.vorgabe(namen, "das Werkzeug Skill mit seinem Namen")
    return S, {"gegeben": S.mit_titel([S.IMMER] + namen), "geoeffnet": []}, "\n---\n" + vor if vor else ""


def wissen(cfg: dict) -> str:
    """The Werkstatt's knowledge as the owner confirmed it (laib#1347), read only: the lane's folder is
    read-only, dev's pass applies his „ja“ (laib#1402); "" when it cannot be read."""
    try:
        p = subprocess.run([cfg["wissen"], "text"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return ""
    return "\n---\nThe Werkstatt's knowledge (confirmed by the owner; it holds):\n\n" + p.stdout.strip() + "\n" if p.returncode == 0 and p.stdout.strip() else ""


def gemessen(text: str, run=subprocess.run) -> tuple[bool, str] | None:
    """laib#1563: None when the text claims nothing about the Werkstatt's sessions; else (green, the line) of
    `laib status werkstatt` now (brett_kontext's rule, the lane qwen's gate). Without that file: not green."""
    mod = _schritte_modul()
    if mod is None:
        return (False, "laib status werkstatt: nicht gemessen") if re.search(r"(?i)erreichbar|verbunden", text or "") else None
    if not mod.behauptet_erreichbar(text):
        return None
    return mod.werkstatt_gemessen(run)


def finish(cfg: dict, card: str, run: int, show: dict, ergebnis: str, text: str, wahl: list[str], meta: dict) -> str:
    meta = dict(meta, ergebnis=ergebnis, **({"wahl": wahl} if wahl else {}))
    # „erreichbar“ only on a measurement (laib#1563): quoted when green, else the card stays open, blocked
    messung = gemessen(text) if ergebnis == "fertig" else None
    if messung and messung[0]:
        text = f"{text} Gemessen: {messung[1]}."
    elif messung:
        ergebnis, meta["ergebnis"] = "gescheitert", "gescheitert"
        text = (f"Claude meldet: {text} Die Messung sagt aber etwas anderes ({messung[1]}), darum bleibt die Karte "
                "offen. Nächster Schritt: selbst in der Claude-App nachsehen, oder die Karte mit dem, was fehlt, zurückgeben.")
    if ergebnis == "fertig":
        rc, _, err = hermes(cfg, "complete", card, "--result", text, "--summary", text,
                            "--metadata", json.dumps(meta, ensure_ascii=False), card=card, run=run)
        if rc == 0:
            return "fertig"
        jlog("warn", "the board refused the completion", card=card, error=err.strip()[:300])
        ergebnis, meta["ergebnis"] = "gescheitert", "gescheitert"
        text = (f"Claude meldet: {text} Das Brett nimmt den Abschluss aber nicht an (die Abnahmekriterien "
                "sind nicht belegt). Nächster Schritt: auf der Karte schreiben, was noch fehlt, oder die Kriterien anpassen.")
    if ergebnis == "frage":
        kind = block_kind(show, "needs_input")
        rc, _, err = hermes(cfg, "block", card, *(["--kind", kind] if kind else []), text, card=card, run=run)
    else:
        hermes(cfg, "comment", card, "--author", LANE, text, card=card, run=run)
        kind = block_kind(show, "capability")
        rc, _, err = hermes(cfg, "block", card, *(["--kind", kind] if kind else []),
                            "Gescheitert; der Grund steht im Kommentar davor.", card=card, run=run)
    if rc != 0:
        jlog("error", "the board refused the block", card=card, error=err.strip()[:300])
        return "offen"
    set_run_metadata(cfg, card, run, meta)
    return ergebnis


NACHBESSERN_MIN_S = 300   # less left of the run than this: no further round, the owner is asked


def bis_fertig(cfg: dict, card: str, run: int, workspace: str, brief: str, F, beginn: float, melder, start: float,
               nochmal, lauf: tuple) -> tuple[tuple, tuple | None, str]:
    """Claude says „fertig“: the card's check runs (werkstatt-fertig's entscheiden), and while it is red Claude
    resumes its session with what is missing, within the budget and the run's time; then once more told to ask the
    owner. A „fertig“ after that, or with no time left, becomes the runner's own question; one while a card it filed
    waits in the Inbox becomes the runner's „wartet auf deine Freigabe“, and werkstatt-wecken gives the card back
    after his tap. (the last run, the (ergebnis, text, wahl) that replaces Claude's answer or None, and the closing
    note's proof: the check run once more, or „Nicht gemessen“)"""
    gestoppt = False
    while True:
        result, _, _, _, timed_out, rc = lauf
        if answer(cfg, result, timed_out, rc)[0] != "fertig" or not still_mine(cfg, card, run):
            return lauf, None, ""
        art, text = F.entscheiden(workspace, beginn, brief, "claude")
        zwischen(cfg, card, run, melder)
        if art in F.DURCH:
            return lauf, None, text
        if art == "wartet":
            return lauf, ("frage", F.warten_frage(workspace), []), ""
        if gestoppt or cfg["max_run_s"] - (time.monotonic() - start) < NACHBESSERN_MIN_S:
            return lauf, ("frage", *F.frage(workspace, beginn)), ""
        gestoppt = art == "stopp"
        jlog("info", "the card's check is red; Claude goes on", card=card, art=art)
        lauf = nochmal(text)


def work(cfg: dict, task: dict) -> str:
    card = str(task["id"])
    show = hermes_json(cfg, "show", card)
    if not workspace_allowed(cfg, task):
        refuse(cfg, card, None, show, str(task.get("workspace_path")))
        return "abgelehnt"
    if workspace_unseen(cfg, task):
        refuse(cfg, card, None, show, str(task.get("workspace_path")), unseen=True)
        return "abgelehnt"
    session, since = last_session(show)
    rc, out, err = hermes(cfg, "claim", card, "--ttl", str(cfg["ttl_s"]))
    if rc != 0:
        jlog("info", "card taken by someone else", card=card, error=err.strip()[:200])
        return "vergeben"
    m = re.search(r"(?m)^Workspace:\s*(.+)$", out)
    workspace = m.group(1).strip() if m else ""
    show = hermes_json(cfg, "show", card)
    run = current_run(show)
    if run is None:
        jlog("error", "claimed, but the card has no open run", card=card)
        return "offen"
    if not workspace or not inside(workspace, cfg["roots"]):
        refuse(cfg, card, run, show, workspace)
        return "abgelehnt"
    att = os.path.join(cfg["attachments"], card)
    attachments = att if os.path.isdir(att) else None
    resume = bool(session)
    session = session or str(uuid.uuid4())
    S, skills, vorgabe = skills_geben(cfg, show, workspace, resume)
    if skills:
        merge_run_metadata(cfg, card, run, "skills", skills)
    prompt = prompt_for(cfg, card, show, resume, since, attachments) + vorgabe
    model = (show.get("task") or {}).get("model_override")
    effort, web = rahmen_aufwand(cfg, workspace), rahmen_web(cfg, workspace)
    start, stand = time.monotonic(), Stand(S=S, skills=skills)
    # the loop against „Fertig, wenn“ (laib#1566), not on a model test's card: its measurement compares runs
    F = fertig_modul() if rahmen(cfg, workspace) is None else None
    beginn = time.time()
    melder = F.Melder(workspace, beginn) if F else None
    result, compacted, session, answered, timed_out, rc = run_claude(cfg, card, run, workspace, prompt, session, resume,
                                                                     attachments, cfg["max_run_s"], model, stand, effort,
                                                                     is_probe(show.get("task")), web, melder)
    if resume and not timed_out and (result is None or result.get("subtype") != "success"):
        # the session did not resume (gone with a restored home, or it broke):
        # the card's whole context in a new one, in what is left of the run
        jlog("warn", "the card's session did not resume; starting a new one", card=card, rc=rc)
        session = str(uuid.uuid4())
        _, neu, vorgabe = skills_geben(cfg, show, workspace, False)
        if skills and neu:
            skills["gegeben"] = neu["gegeben"]
        prompt = prompt_for(cfg, card, show, False, 0, attachments) + vorgabe
        result, compacted, session, answered, timed_out, rc = run_claude(
            cfg, card, run, workspace, prompt, session, False, attachments, cfg["max_run_s"] - (time.monotonic() - start), model, stand,
            effort, is_probe(show.get("task")), web, melder)
    ueber, beleg = None, ""
    if F:
        def nochmal(text):
            return run_claude(cfg, card, run, workspace, NACHBESSERN.format(text=text), session, True, attachments,
                              cfg["max_run_s"] - (time.monotonic() - start), model, stand, effort,
                              is_probe(show.get("task")), web, melder)
        (result, compacted, session, answered, timed_out, rc), ueber, beleg = bis_fertig(
            cfg, card, run, workspace, (show.get("task") or {}).get("body") or "", F, beginn, melder, start, nochmal,
            (result, compacted, session, answered, timed_out, rc))
    meta = {"kontext": kontext(result, compacted), "sitzung": session, "arbeiter": LANE, "modell": answered or None,
            "verbrauch": verbrauch(result), "aufwand": effort, "web": web, **({"skills": skills} if skills else {})}
    if rahmen_kalibrieren(cfg, workspace) and still_mine(cfg, card, run):   # a model test's card: how sure (laib#1509)
        meta["kalibrierung"] = kalibrieren(cfg, card, (show.get("task") or {}).get("body") or "", workspace, model)
    if not still_mine(cfg, card, run):
        # „Anhalten“ (or Hermes took the run back): nothing to end; the session stays for the next „Los“
        set_run_metadata(cfg, card, run, dict(meta, ergebnis="angehalten"))
        jlog("info", "card stopped by its owner", card=card, sitzung=session)
        return "angehalten"
    ergebnis, text, wahl = ueber or answer(cfg, result, timed_out, rc)
    if ergebnis == "fertig" and beleg:
        text = f"{text} {beleg}"   # done only with proof: the check's command and what it said just now
    nicht = anhaengen(cfg, card, run, workspace, anhaenge_aus(result))
    if nicht:
        text += f" (Nicht angehängt: {', '.join(nicht)}.)"
    done = finish(cfg, card, run, show, ergebnis, text, wahl, meta)
    jlog("info", "card worked", card=card, ergebnis=done, rc=rc, sitzung=session)
    return done


def wake(cfg: dict) -> list[str]:
    """A blocked claude card the owner wrote on since it blocked goes back to ready."""
    woken = []
    for task in cards(cfg, "blocked"):
        card = str(task["id"])
        show = hermes_json(cfg, "show", card)
        _, blocked_at = last_block(show)
        if any(c.get("author") == cfg["owner"] and int(c.get("created_at") or 0) >= blocked_at
               for c in show.get("comments") or []):
            rc, _, err = hermes(cfg, "unblock", card)
            if rc == 0:
                woken.append(card)
            else:
                jlog("warn", "unblock refused", card=card, error=err.strip()[:200])
    return woken


def release_orphans(cfg: dict) -> list[str]:
    """At start: a running claude card is a run this loop lost (only it runs them)."""
    freed = []
    for task in cards(cfg, "running"):
        card = str(task["id"])
        if hermes(cfg, "reclaim", card, "--reason", "Der Claude-Läufer wurde neu gestartet")[0] == 0:
            freed.append(card)
    return freed


def tick(cfg: dict) -> str | None:
    """Wake answered cards, then work at most one ready card."""
    wake(cfg)
    for task in cards(cfg, "ready"):
        done = work(cfg, task)
        if done != "vergeben":
            return done
    return None


NACH_S, NACH_FENSTER_S = 3, 30   # after a worked card: look every 3 s for 30 s (the next card often follows at once)


def pause(cfg: dict, zuletzt: float | None, jetzt: float) -> float:
    """How long to sleep before the next pass. Right after a worked card the board is often empty for a few
    seconds only (werkstatt modelltest scores and archives one card before it posts the next; owner
    2026-12-06: a 10 s task took a minute), so the lane looks again every NACH_S for NACH_FENSTER_S; idle,
    it keeps the long interval."""
    if zuletzt is not None and jetzt - zuletzt < NACH_FENSTER_S:
        return NACH_S
    return max(cfg["interval_s"], 10)


FAEHIG_S = 3600   # the lane's capabilities, measured once an hour (werkstatt-faehig, laib#1489)


PROXY_WARTEN_S = 120   # how long a measurement waits for dev's proxy to listen, at most


def proxy_bereit(pfad: str, sleep=time.sleep, clock=time.monotonic) -> bool:
    """Wait until dev's proxy accepts on its socket, PROXY_WARTEN_S at most. After a restart of the Werkstatt
    this container is up before dev's listens: the first measurement found the last start's socket file with
    nobody behind it (Errno 111) and five capabilities stayed yellow for an hour (2026-12-22)."""
    ende = clock() + PROXY_WARTEN_S
    while True:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(5)
            try:
                s.connect(pfad)
                return True
            except OSError:
                pass
        if clock() >= ende:
            return False
        sleep(1)


def faehig(cfg: dict, run=subprocess.run) -> bool:
    """The matrix's probes for this lane, run with the environment a card's Claude gets (claude_env: the
    werkstatt suche, the GitHub token, the hand arbeiter), written to the Werkstatt's status folder, where
    dev's status pass reads them. A switched-off lane writes that it is off. Nothing is written when the
    probes could not run: the status then says „nicht gemessen“, never green."""
    if not cfg.get("faehig"):
        return False
    env = dict(claude_env(cfg, "faehig", web=bool(cfg.get("suche"))), WERKSTATT_SPUR="claude", WERKSTATT_ROLE="claudelane")
    # a proxy that stays dead is measured all the same: the probes say so, and the status turns yellow
    if cfg["enabled"] and not proxy_bereit(cfg["proxy"]):
        jlog("warn", "dev's proxy does not answer, measuring without it", waited_s=PROXY_WARTEN_S)
    try:
        if cfg["enabled"]:
            p = run([cfg["faehig"], "pruefen", "--spur", "claude", "--json"], env=env, capture_output=True, text=True,
                    timeout=900, cwd=tempfile.gettempdir())
            json.loads(p.stdout)
            lauf = p.stdout
        else:
            lauf = json.dumps({"aus": True})
        run([cfg["faehig"], "ablegen", "--spur", "claude"], env=env, input=lauf, capture_output=True, text=True, timeout=60, check=True)
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        jlog("warn", "the lane's capabilities were not measured", error=str(e)[:300])
        return False
    return True


def schleife(cfg: dict, tick_fn=None, sleep=time.sleep, clock=time.monotonic, runden: int | None = None, faehig_fn=None):
    """The lane's loop; runden bounds it for a test."""
    tick_fn, faehig_fn = tick_fn or tick, faehig_fn or faehig
    started, zuletzt, n, gemessen = False, None, 0, None
    while runden is None or n < runden:
        n += 1
        if gemessen is None or clock() - gemessen >= FAEHIG_S:
            faehig_fn(cfg)
            gemessen = clock()
        if not cfg["enabled"]:
            jlog("info", "switched off; set CLAUDELANE_ENABLED=true to let Claude work the board's claude cards")
            sleep(max(cfg["interval_s"], 60))
            continue
        try:
            if not started:
                jlog("info", "started", board=cfg["board"], released=release_orphans(cfg))
                started = True
            worked = tick_fn(cfg)
        except Exception as e:  # noqa: BLE001 — a bad card must not end the loop
            jlog("error", "pass failed", error=str(e)[:400])
            worked = None
        if worked:
            zuletzt = clock()
        sleep(pause(cfg, zuletzt, clock()))


def main() -> int:
    schleife(config_from_env())
    return 0

if __name__ == "__main__":
    sys.exit(main())

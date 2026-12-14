#!/usr/bin/env python3
"""werkstatt-sitzungen: the Werkstatt's Claude sessions, for werkstatt-sessions (#383).

  werkstatt-sitzungen importe <checkout>   answer Claude Code's question about
                                           external CLAUDE.md imports (#1419)
  werkstatt-sitzungen stand                measure every expected session and
                                           write laib's status file (#1420)
  werkstatt-sitzungen zeigen <name>        one session's state and its window's
                                           last lines, secrets redacted (#1421)
  werkstatt-sitzungen neu <name>           restart that one session (#1421)
  werkstatt-sitzungen messen               laib's measurement before and after an update:
                                           Remote Control per session, the Claude Code version (#1568)
  werkstatt-sitzungen dienen               the door the Bote asks for the owner (#1421)
  werkstatt-sitzungen arbeiter liste | zeigen <name> | neu <name>
                                           a worker's view and restart, as JSON, through dev's
                                           proxy (werkstatt sitzungen): only an unreachable
                                           session, never one in a conversation (#1565)

**importe** (laib#1419). On 2026-12-06 after the image update every session
stopped at Claude Code's start-up dialog „Allow external CLAUDE.md file
imports? … /werkstatt-wissen/WISSEN.md“: the managed CLAUDE.md (the guide)
imports the Werkstatt's knowledge, which lies outside every checkout. Nobody is
at the window, Remote Control only connects after the dialog, and no session
reached the Claude app all evening.

Claude Code keeps the answer per project in ~/.claude.json
(hasClaudeMdExternalIncludesApproved, …WarningShown): a yes for one checkout
is a yes for every external import of it. So it is written only when the one
external import of the checkout is the Werkstatt's own knowledge: every memory
file Claude Code reads at start for it (the managed CLAUDE.md and its rules,
the user's, each folder's from / down to the checkout, the checkout's
CLAUDE.local.md and .claude/rules), with their imports followed as Claude Code
does (five deep, code spans and blocks skipped), names no existing file outside
the checkout but WISSEN. Anything else outside — `@~/…`, `@../…`, an absolute
path, also one WISSEN.md itself imports — and nothing is approved:

- the question is answered „no“ while it is unanswered, so the session starts
  (without external imports) instead of waiting; the owner's own earlier
  answer is left alone;
- a yes this script gave (its marker in ~/.werkstatt/importe-ja/) is taken
  back once a foreign import appears, so the yes never covers it.

Stdlib only. ~/.claude.json is written only on a change, atomically, its mode
kept; a file that is not JSON is left alone.
"""
import datetime, hmac, json, os, re, subprocess, sys, threading, time
from pathlib import Path

WISSEN = os.environ.get("WERKSTATT_WISSEN", "/werkstatt-wissen/WISSEN.md")
MANAGED = os.environ.get("WERKSTATT_MANAGED_CLAUDE_MD", "/etc/claude-code/CLAUDE.md")
DEPTH = 5   # Claude Code follows imports five levels deep

IMPORT = re.compile(r"(?:^|\s)@((?:[^\s\\]|\\ )+)")
FENCE = re.compile(r"^(`{3,}|~{3,})[^\n]*\n.*?^\1[^\n]*$", re.M | re.S)
SPAN = re.compile(r"(`+)[^`]*?\1")


def home():
    return Path(os.environ.get("HOME", "/home/dev"))


def claude_json():
    return Path(os.environ.get("WERKSTATT_CLAUDE_JSON") or home() / ".claude.json")


def marks():
    return home() / ".werkstatt" / "importe-ja"


def targets(text):
    """the import targets of a memory file, as Claude Code reads them: not in code"""
    text = SPAN.sub("", FENCE.sub("", text))
    for m in IMPORT.finditer(text):
        t = m.group(1).replace("\\ ", " ").split("#", 1)[0]
        if t:
            yield t


def resolve(target, base):
    if target.startswith("~/"):
        p = home() / target[2:]
    elif target.startswith("/"):
        p = Path(target)
    else:
        p = base / target
    return Path(os.path.realpath(p))


def rules(folder):
    d = Path(folder) / ".claude" / "rules"
    return sorted(d.rglob("*.md")) if d.is_dir() else []


def memory_files(checkout):
    """every memory file Claude Code reads at a session's start in checkout"""
    managed = Path(MANAGED)
    out = [managed, *rules(managed.parent), home() / ".claude" / "CLAUDE.md", *rules(home())]
    for d in [*reversed(checkout.parents), checkout]:
        out += [d / "CLAUDE.md", d / "CLAUDE.local.md", d / ".claude" / "CLAUDE.md", *rules(d)]
    return [p for p in out if p.is_file()]


def inside(p, folder):
    return p == folder or folder in p.parents


def external(checkout):
    """the existing files outside checkout its memory files import, followed DEPTH deep"""
    checkout = Path(os.path.realpath(checkout))
    found, seen = set(), set()
    todo = [(Path(os.path.realpath(f)), 0) for f in memory_files(checkout)]
    while todo:
        f, depth = todo.pop()
        if f in seen or depth > DEPTH:
            continue
        seen.add(f)
        try:
            text = f.read_text(errors="replace")
        except OSError:
            continue
        for t in targets(text):
            p = resolve(t, f.parent)
            if not p.is_file():
                continue
            if not inside(p, checkout):
                found.add(str(p))
            todo.append((p, depth + 1))
    return found


def write_json(path, data):
    tmp = path.with_name(path.name + ".werkstatt-%d" % os.getpid())
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    try:
        os.chmod(tmp, path.stat().st_mode & 0o7777)
    except OSError:
        os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def importe(checkout):
    """answers the external imports' question for checkout; the line for the log, or ''"""
    checkout = Path(checkout)
    name = checkout.name
    ext = external(checkout)
    if not ext:
        return ""
    wissen = os.path.realpath(WISSEN)
    path = claude_json()
    try:
        data = json.loads(path.read_text()) if path.exists() and path.stat().st_size else {}
    except (OSError, ValueError):
        return "werkstatt: WARNING: %s is not JSON, left alone; %s may wait on Claude Code's question about external imports" % (path, name)
    if not isinstance(data, dict):
        return "werkstatt: WARNING: %s is not a JSON object, left alone" % path
    proj = data.setdefault("projects", {}).setdefault(str(checkout), {})
    mark = marks() / name
    if ext == {wissen}:
        if proj.get("hasClaudeMdExternalIncludesApproved") is True and proj.get("hasClaudeMdExternalIncludesWarningShown") is True:
            return ""
        proj["hasClaudeMdExternalIncludesApproved"] = proj["hasClaudeMdExternalIncludesWarningShown"] = True
        write_json(path, data)
        mark.parent.mkdir(parents=True, exist_ok=True)
        mark.write_text("")
        return "werkstatt: %s may import the Werkstatt's knowledge (%s)" % (name, WISSEN)
    foreign = sorted(ext - {wissen})
    ours = mark.exists()
    if not ours and proj.get("hasClaudeMdExternalIncludesWarningShown") is True:
        return ""   # the owner answered himself: his answer stands
    proj["hasClaudeMdExternalIncludesApproved"] = False
    proj["hasClaudeMdExternalIncludesWarningShown"] = True
    write_json(path, data)
    if ours:
        mark.unlink()
    return ("werkstatt: WARNING: %s imports files outside the checkout (%s): its external imports stay off; "
            "only %s is approved by the Werkstatt" % (name, ", ".join(foreign), WISSEN))


# --- stand (laib#1420) -------------------------------------------------------
#
# From 21:08 to past 22:00 on 2026-12-06 no session was reachable, and laib
# status showed the Werkstatt green: the status file said only the permission
# mode, written once at start. Now every pass measures each expected session
# (a checkout with a CLAUDE.md, no worktree, not switched off: the same rule as
# werkstatt-sessions) and writes what it saw:
#
# - its window exists and has not ended,
# - a claude process runs in it,
# - Remote Control is connected: the latest line about it in the window and a
#   bit of its history says so (laib#1562, 2026-12-14). Those lines are the
#   footer pill („/rc“, „/rc active“, „/rc failed“, „/rc reconnecting“,
#   „/rc connecting…“), Claude Code's „/remote-control is active · …“ and its
#   „Remote Control disconnected — …“; the latest one wins. The pill alone
#   lied: „✘ Auto-update failed …“ pushed it off the footer, and two sessions
#   reachable from the phone were red for two days. A start-up dialog after
#   the latest such line covers the footer, and its question is what the
#   finding quotes.
# - Claude is logged in: „Not logged in · run /login“, „OAuth token
#   unavailable“ after the latest connected line is its own finding,
#   „Claude-Anmeldung fehlt“, with the login steps and no restart: a restart
#   does not log anybody in, and on 2026-12-13 the Operator restarted the
#   Werkstatt six times for it (laib#1562).
#
# Anything else is „nicht erreichbar“; once it has lasted GRACE (a session
# needs a moment to connect after its start), it is a red finding, one per
# reason with the sessions' names and the window's last lines, secrets
# redacted. Red, not yellow: laib's verdict turns a service red only on a red
# finding of its status file, and a session the owner cannot reach is the
# whole job of this one. No expected session is no finding; tmux that does not
# answer is every session unreachable, never „all fine“.

OFF_DIR = os.environ.get("WERKSTATT_SESSIONS_OFF", "")
TMUX_SESSION = os.environ.get("WERKSTATT_TMUX_SESSION", "claude")
STATUS = os.environ.get("WERKSTATT_STATUS", "/var/lib/werkstatt-status/laib-status.json")
GRACE = int(os.environ.get("WERKSTATT_SITZUNGEN_GNADE", "300"))  # laib's CheckGrace: five minutes (owner 2026-12-07)
CLAUDE_NAME = os.path.basename(os.environ.get("WERKSTATT_CLAUDE", "claude"))
LINES = 12   # a window's last lines in a finding, frames and blank lines dropped
HISTORY = 40   # lines above the visible window read for the latest Remote Control line
PILL = re.compile(r"(?:^|\s)/rc(?: (failed|reconnecting|connecting\S*|active))?\s*$")
RC_ACTIVE = re.compile(r"^\s*/remote-control is active\b")
RC_DOWN = re.compile(r"^\s*(?:[^\w\s/]\s*)?Remote Control (disconnected|failed|reconnecting|connecting)")
LOGIN = re.compile(r"(?:^|\s\s)(?:[^\w\s/]\s*)?(?:Not logged in|OAuth token (?:unavailable|expired|revoked)|Login expired|Please run /login)", re.I)
ANMELDUNG = "Claude-Anmeldung fehlt"
LOGIN_WORDS = re.compile(r"/login|OAuth|logged in|log in", re.I)
DIALOG = ("Do you want", "Allow external CLAUDE.md", "trust this folder", "Enter to confirm", "Esc to cancel",
          "Press Enter", "Yes, I accept", "No, exit")
SECRET = [re.compile(r"(?s)-----BEGIN [A-Z0-9 ]+-----.*?(?:-----END [A-Z0-9 ]+-----|$)"),
          re.compile(r"\b(?:sk-ant-[A-Za-z0-9_-]{8,}|laib_[a-z0-9-]+_[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
                     r"|eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}|[A-Za-z0-9_+/=-]{32,})"),
          re.compile(r"(?i)(?<=bearer )\S{8,}")]
KEYVALUE = re.compile(r"(?i)((?:token|secret|password|passwd|api[_-]?key)[A-Za-z0-9_]*['\"]?\s*[:=]\s*['\"]?)\S+")


def scrub(text):
    """a window's text as a finding may carry it: the container's secret values and token shapes out"""
    for k, v in os.environ.items():
        if len(v) >= 12 and re.search(r"(?i)token|secret|password|key", k):
            text = text.replace(v, "[geschwärzt]")
    text = KEYVALUE.sub(lambda m: m.group(1) + "[geschwärzt]", text)
    for r in SECRET:
        text = r.sub("[geschwärzt]", text)
    return text


def tmux(*args):
    try:
        p = subprocess.run(["tmux", *args], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.stdout if p.returncode == 0 else None


def valid(name):
    return bool(name) and not name.startswith((".", "-")) and "/" not in name and ":" not in name


def off_dir():
    return Path(OFF_DIR) if OFF_DIR else home() / ".werkstatt" / "no-autostart"


def expected():
    """the checkouts werkstatt-sessions keeps a session for"""
    ws = Path(os.environ.get("WERKSTATT_WORKSPACE", "/workspace"))
    out = []
    for d in sorted(ws.iterdir()) if ws.is_dir() else []:
        if (d.is_dir() and valid(d.name) and (d / "CLAUDE.md").is_file() and not (d / ".git").is_file()
                and not (off_dir() / d.name).exists()):
            out.append(d.name)
    return out


def windows():
    """{name: (index, dead, pane pid)} of the tmux session, or None when tmux does not answer"""
    out = tmux("list-windows", "-t", "=" + TMUX_SESSION, "-F", "#{window_index}\t#{window_name}\t#{pane_dead}\t#{pane_pid}")
    if out is None:
        return None
    w = {}
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) == 4:
            w.setdefault(parts[1], (parts[0], parts[2] == "1", parts[3]))
    return w


def processes():
    """{pid: (ppid, argv)} from /proc"""
    out = {}
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            stat = open("/proc/%s/stat" % d).read()
            argv = open("/proc/%s/cmdline" % d, "rb").read().split(b"\0")
        except OSError:
            continue
        out[d] = (stat[stat.rfind(")") + 2:].split()[1], [a.decode(errors="replace") for a in argv if a])
    return out


def claude_runs(pid, procs):
    """whether a claude process runs under the pane's process"""
    todo, seen = [pid], set()
    while todo:
        p = todo.pop()
        if p in seen:
            continue
        seen.add(p)
        argv = procs.get(p, (None, []))[1]
        if any(os.path.basename(a) == CLAUDE_NAME for a in argv[:2]):
            return True
        todo += [c for c, (pp, _) in procs.items() if pp == p]
    return False


def screen(idx, history=0):
    return tmux("capture-pane", "-p", *(["-S", "-%d" % history] if history else []), "-t", "=%s:%s" % (TMUX_SESSION, idx)) or ""


def clean(line):
    return " ".join(line.strip(" │╭╮╰╯─").split())


def events(text, visible):
    """[(index, kind, line)] of the window's lines that say Remote Control's or the login's state, in order;
    kind up, login, dialog, disconnected or a pill's failed|reconnecting|connecting. A dialog counts only on
    the visible screen (the lines from index visible on): one scrolled away has been answered."""
    out = []
    for i, line in enumerate(text.splitlines()):
        r = line.rstrip()
        m = PILL.search(r)
        if m:
            kind = m.group(1) or "active"
            out.append((i, "up" if kind == "active" else kind.rstrip(".…"), clean(r)))
        elif RC_ACTIVE.match(r):
            out.append((i, "up", clean(r)))
        elif RC_DOWN.match(r):
            out.append((i, "login" if LOGIN_WORDS.search(r) else "disconnected", clean(r)))
        elif LOGIN.search(r):
            out.append((i, "login", clean(r)))
        elif i >= visible and any(d in r for d in DIALOG):
            out.append((i, "dialog", clean(r)))
    return out


def look(name, wins, procs):
    """(zustand, why, quote, the window's last lines): zustand erreichbar or nicht erreichbar; quote is the line
    that names the state (laib#1562), or the last lines when none does"""
    if wins is None:
        return "nicht erreichbar", "tmux antwortet nicht", "", ""
    if name not in wins:
        return "nicht erreichbar", "kein Fenster", "", ""
    idx, dead, pid = wins[name]
    text = screen(idx, HISTORY)
    lines = [clean(line) for line in text.splitlines()]
    tail = "\n".join([line for line in lines if line][-LINES:])
    if dead:
        return "nicht erreichbar", "beendet", tail, tail
    if not claude_runs(pid, procs):
        return "nicht erreichbar", "kein claude im Fenster", tail, tail
    visible = len(lines) - len(screen(idx).splitlines())
    ev = events(text, visible)
    if ev and ev[-1][1] == "up":
        return "erreichbar", "", "", tail
    since = [e for e in ev if e[0] > max([e[0] for e in ev if e[1] == "up"], default=-1)]
    login = [e for e in since if e[1] == "login"]
    if login:
        return "nicht erreichbar", ANMELDUNG, login[-1][2], tail
    dialog = [e for e in since if e[1] == "dialog"]
    if dialog:
        first = next((clean(x) for x in text.splitlines()[visible:] if "?" in x), dialog[-1][2])
        return "nicht erreichbar", "wartet auf „%s“" % first, first, tail
    if since:
        kind, line = since[-1][1], since[-1][2]
        return "nicht erreichbar", "Remote Control: " + {"failed": "fehlgeschlagen", "reconnecting": "verbindet neu",
                                                         "disconnected": "getrennt"}.get(kind, "verbindet"), line, tail
    return "nicht erreichbar", "Remote Control nicht verbunden", tail, tail


def mode_line():
    if os.environ.get("WERKSTATT_PERMISSION_MODE", "default") == "bypass":
        return "bypass", "Claude-Sitzungen ohne Rückfragen: jeder Befehl läuft ohne Nachfrage (PERMISSION_MODE bypass)"
    return "default", "Claude-Sitzungen fragen nach, bevor sie etwas ausführen (PERMISSION_MODE default)"


FAEHIG = os.environ.get("WERKSTATT_FAEHIG") or "werkstatt-faehig"


def anmeldung():
    """anmeldung.py (laib#1560, #1561): beside this file in the repo, /opt/werkstatt in the image; None without it"""
    import importlib.util
    for d in (os.path.dirname(os.path.realpath(__file__)), "/opt/werkstatt"):
        f = os.path.join(d, "anmeldung.py")
        if os.path.isfile(f):
            spec = importlib.util.spec_from_file_location("werkstatt_anmeldung", f)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    return None


def faehig_befunde(run=subprocess.run) -> list:
    """what each lane can no longer do of what the matrix promises it (werkstatt-faehig, laib#1489), from
    the lanes' hourly runs beside this status file; a read that fails is said, never green"""
    try:
        p = run([FAEHIG, "befunde", "--ordner", str(Path(STATUS).parent)], capture_output=True, text=True, timeout=30)
        out = json.loads(p.stdout)
        return [f for f in out if isinstance(f, dict) and f.get("detail")]
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        return [{"severity": "gelb", "unmeasured": True, "detail": "Fähigkeiten der Werkstatt: nicht gelesen (werkstatt-faehig befunde)"}]


def gestartet():
    """when the Werkstatt (the container's first process) started, epoch seconds; None when unknown"""
    if os.environ.get("WERKSTATT_GESTARTET"):
        return float(os.environ["WERKSTATT_GESTARTET"])
    try:
        stat = open("/proc/1/stat").read()
        ticks = int(stat[stat.rfind(")") + 2:].split()[19])
        boot = next(float(line.split()[1]) for line in open("/proc/stat") if line.startswith("btime "))
        return boot + ticks / os.sysconf("SC_CLK_TCK")
    except (OSError, ValueError, IndexError, StopIteration):
        return None


def stand(now=None):
    """measures every expected session and writes the status file; the status as written"""
    now = now or time.time()
    names, wins, procs = expected(), windows(), processes()
    memo_path = home() / ".werkstatt" / "sitzungen-stand.json"
    try:
        memo = json.loads(memo_path.read_text())
    except (OSError, ValueError):
        memo = {}
    rows, memo_new, by_why = [], {}, {}
    start = gestartet()
    for name in names:
        zustand, why, quote, _ = look(name, wins, procs)
        row = {"name": name, "zustand": zustand}
        if zustand != "erreichbar":
            was = memo.get(name, {})
            since = was.get("seit", now) if was.get("warum") == why else now
            first = was.get("erst", was.get("seit", now))   # unreachable since, whatever the reason on the way
            memo_new[name] = {"warum": why, "seit": since, "erst": first}
            row.update(warum=why, seit=datetime.datetime.fromtimestamp(since, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
            if now - max(since, start or 0) >= GRACE:   # a session has its grace after every start of the Werkstatt
                by_why.setdefault(why, []).append((name, quote, first))
        rows.append(row)
    memo_path.parent.mkdir(parents=True, exist_ok=True)
    memo_path.write_text(json.dumps(memo_new))
    rueck, mode = mode_line()
    findings = []
    # Every session unreachable past GRACE is the Werkstatt down: then, and only
    # then, its restart is the repair laib offers (owner 2026-12-07); one session
    # down is restarted on its own (werkstatt-sitzungen neu), never all of them.
    # Not for a missing login, which no restart brings back, and not a second
    # time: once the Werkstatt has started while its sessions were already
    # unreachable, a restart did not help (laib#1562: six restarts in a night).
    down = bool(names) and sum(len(v) for v in by_why.values()) == len(names)
    for why, items in by_why.items():
        n = len(items)
        who = ", ".join(i[0] for i in items)
        quote = next((i[1] for i in items if i[1]), "")
        detail = ("Claude-Sitzung %s ist nicht erreichbar: %s" % (who, why) if n == 1 else
                  "%d Claude-Sitzungen sind nicht erreichbar: %s (%s)" % (n, why, who))
        if quote:
            detail += ". Im Fenster: „%s“" % scrub(" ⏎ ".join(quote.splitlines()))[:400]
        finding = {"severity": "rot", "detail": detail,
                   "fix": "laib diag werkstatt; in der Werkstatt: werkstatt-sitzungen zeigen <name>, neu starten mit werkstatt-sitzungen neu <name>"}
        tried = start is not None and all(i[2] < start for i in items)
        if why == ANMELDUNG:
            anm = anmeldung()   # the way from the phone first (laib#1561)
            finding["fix"] = ("Neu anmelden, auch vom Handy: %s; oder per SSH in die Werkstatt, dort claude starten und /login eingeben "
                              "(oder /login in der Sitzung selbst); ein Neustart hilft dabei nicht" % (anm.wo() if anm else "Homes → Box"))
        elif down and not tried:
            finding["repair"] = ["restart", "werkstatt"]
        elif down:
            finding["fix"] = "Die Werkstatt wurde schon neu gestartet, ohne Wirkung; " + finding["fix"]
        findings.append(finding)
    login = ""
    anm = anmeldung()
    if anm:   # the login's end (laib#1560): once it ended, its finding stands for the sessions'
        login, findings = anm.befunde(findings, now)
        anm.warnen(now)
    if rueck == "bypass":
        findings.append({"severity": "info", "detail": mode})   # the owner's choice, named so nobody forgets it is on (#898)
    faehig = faehig_befunde()
    findings += faehig
    ok = sum(r["zustand"] == "erreichbar" for r in rows)
    detail = ("%d von %d Claude-Sitzungen erreichbar · %s" % (ok, len(rows), mode)) if rows else "keine Claude-Sitzung eingerichtet · " + mode
    detail += " · " + version_line(now)
    befund = [f for f in faehig if f.get("severity") != "info"]   # an info (a verb that comes with the next Laib) is no Befund
    detail += (" · " + login if login else "") + " · Fähigkeiten " + ("wie versprochen" if not befund else "mit %d Befund%s" % (len(befund), "" if len(befund) == 1 else "en"))
    status = {"at": datetime.datetime.fromtimestamp(now, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
              "detail": detail, "rueckfragen": rueck, "sitzungen": rows, "findings": findings}
    out = Path(STATUS)
    if out.parent.is_dir():
        tmp = out.with_name(out.name + ".tmp")
        tmp.write_text(json.dumps(status, ensure_ascii=False, indent=1) + "\n")
        os.replace(tmp, out)
    return status


# --- messen, the Claude Code version (laib#1568) -------------------------------
#
# Claude Code is pinned in the image and its own updater is off; a daily CI job
# bumps the pin, the nightly Laib update brings the new image like any other
# (owner 2026-12-14, „Weg C“). Whether a new Claude Code still reaches Remote
# Control is measured by Laib itself (ADR 0037 §9): templates/werkstatt declares
# `measure:`, laib starts werkstatt-messung.service before it restarts the
# Werkstatt and again after, for up to five minutes; a session that was
# reachable before and is not now is a Rückschritt, the apply is red and goes
# back, and the image never applies itself again. This writes that measurement:
# one part per expected session, reachable now or not (no grace: laib's own
# wait is the grace), and the Claude Code version.
#
# The owner hears of it: when the version measured is lower than the one
# measured before, and a session down under the newer one is up again, the
# newer one was taken back. Then a message for him lies in the status folder's
# meldungen/, which the unit hands to laib-notify's eingang (#703): the Bote on
# Signal first, else a mail.

PAKET = os.environ.get("WERKSTATT_CLAUDE_PAKET", "/usr/local/lib/node_modules/@anthropic-ai/claude-code/package.json")
NPM_URL = os.environ.get("WERKSTATT_NPM_URL", "https://registry.npmjs.org/@anthropic-ai/claude-code/latest")


def claude_version():
    """the Claude Code version installed in the image, '' when unknown"""
    try:
        return str(json.loads(Path(PAKET).read_text()).get("version", ""))
    except (OSError, ValueError, AttributeError):
        return ""


def vkey(v):
    return tuple(int(x) if x.isdigit() else 0 for x in re.split(r"[.-]", v or "0"))


def npm_latest(now):
    """npm's latest Claude Code, asked at most once an hour (a cache in the home); '' when unknown"""
    cache = home() / ".werkstatt" / "claude-npm.json"
    try:
        c = json.loads(cache.read_text())
        if now - c["at"] < 3600:
            return c["version"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    import urllib.request
    try:
        with urllib.request.urlopen(NPM_URL, timeout=5) as r:
            v = str(json.loads(r.read().decode()).get("version", ""))
    except (OSError, ValueError, AttributeError):
        v = ""
    if not re.fullmatch(r"\d+\.\d+\.\d+", v):
        v = ""
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"at": now, "version": v}))
    return v


def version_line(now):
    v = claude_version()
    if not v:
        return "Claude Code: Version unbekannt"
    latest = npm_latest(now)
    if latest and vkey(latest) > vkey(v):
        return "Claude Code %s, auf npm %s" % (v, latest)
    return "Claude Code %s" % v + (" (aktuell)" if latest else "")


def write_atomic(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".neu")
    tmp.write_text(text)
    os.replace(tmp, path)


def messen(now=None):
    """laib's measurement (ADR 0037 §9): {at, version, teile}, written beside the status file"""
    now = now or time.time()
    names, wins, procs = expected(), windows(), processes()
    version = claude_version()
    teile, up, down = {}, [], []
    for name in names:
        zustand, why, quote, _ = look(name, wins, procs)
        teil = {"name": "Claude-Sitzung %s (Remote Control)" % name, "gesamt": 1, "kaputt": 0 if zustand == "erreichbar" else 1}
        if zustand != "erreichbar":
            teil["beispiel"] = scrub(why + (": " + quote.splitlines()[-1] if quote else ""))[:200]
        teile[name] = teil
        (up if zustand == "erreichbar" else down).append(name)
    at = datetime.datetime.fromtimestamp(now, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    m = {"at": at, "version": "Claude Code " + (version or "unbekannt"), "teile": teile}
    folder = Path(STATUS).parent
    write_atomic(folder / "messung.json", json.dumps(m, ensure_ascii=False, indent=1) + "\n")
    verlauf = folder / "messung-verlauf.json"
    try:
        before = json.loads(verlauf.read_text())
    except (OSError, ValueError):
        before = {}
    was = str(before.get("version", ""))
    back = [n for n in before.get("unten", []) if n in up]
    if version and was and vkey(version) < vkey(was) and back:
        wer = ", ".join(back)
        write_atomic(folder / "meldungen" / ("claude-code-%d.json" % now), json.dumps({
            "an": "", "at": int(now),
            "betreff": "Werkstatt: Claude Code %s zurückgenommen" % was,
            "text": ("Das neue Claude Code %s kam nicht in die Claude-App: deine Werkstatt-Sitzung%s %s %s damit nicht erreichbar. "
                     "Laib hat die Werkstatt zurückgestellt, sie läuft wieder mit %s und ist erreichbar. "
                     "Du musst nichts tun; eine neuere Version probiert Laib wieder von selbst."
                     % (was, "en" if len(back) > 1 else "", wer, "waren" if len(back) > 1 else "war", version))},
            ensure_ascii=False) + "\n")
    write_atomic(verlauf, json.dumps({"at": at, "version": version, "oben": up, "unten": down}) + "\n")
    return m


# --- zeigen, neu, dienen (laib#1421) -------------------------------------------
#
# On 2026-12-06 the owner, away from a computer, asked the Bote on Signal to
# restart the Werkstatt's sessions; it could not, tried laib_propose more than
# ten times and filed a wish for the admins — for him. Restarting a session
# inside the Werkstatt changes nothing on the box, so it goes not through Laib
# but through this narrow door, as the Werkstatt asks the Bote's Automat
# (laib#1358): one bearer (WERKSTATT_SITZUNGEN_TOKEN, generated by laib add
# werkstatt, held by the Bote and nobody else), three routes, a name only from
# the expected sessions, matched exactly (never tmux's prefix match: a target
# „hom“ must not restart „homes“). The Bote's plugin laib-werkstatt-sitzung decides who
# may ask (LLDAP's admins, by code); this door only answers.
#
#   GET  /sitzungen               every expected session's state
#   GET  /sitzungen/<name>        its state and window's last lines, redacted
#   POST /sitzungen/<name>/neu    restart it: tmux respawns its pane (the same
#                                 claude --continue --remote-control, the same
#                                 environment); no window: a pass starts it
#
# A restart of the same session is refused for RUHE seconds, so a repeated
# message cannot keep it from connecting. No answer to a dialog: what a
# Signal message may type into a session that runs every tool without asking
# is the owner's decision (laib#1421), not this door's.

RUHE = int(os.environ.get("WERKSTATT_SITZUNGEN_RUHE", "120"))
_last_restart = {}
_lock = threading.Lock()
_login_lock = threading.Lock()   # one login at a time (laib#1561)


def zeigen(name):
    """{name, zustand, warum, fenster} of one expected session, or None"""
    if name not in expected():
        return None
    zustand, why, _, tail = look(name, windows(), processes())
    return {"name": name, "zustand": zustand, "warum": why, "fenster": scrub(tail)}


def neu(name, now=None):
    """(ok, sentence): restarts one expected session"""
    now = now or time.time()
    if name not in expected():
        return False, "Eine Werkstatt-Sitzung „%s“ gibt es nicht (oder sie ist abgeschaltet)." % name
    with _lock:
        if now - _last_restart.get(name, 0) < RUHE:
            return False, "%s startet gerade neu; frag in zwei Minuten nach, wie es ihr geht." % name
        _last_restart[name] = now
    wins = windows() or {}
    if name in wins:
        if tmux("respawn-pane", "-k", "-t", "=%s:%s" % (TMUX_SESSION, wins[name][0])) is None:
            return False, "%s ließ sich nicht neu starten: tmux antwortet nicht." % name
        return True, "%s startet neu und verbindet sich in ein, zwei Minuten mit der Claude-App." % name
    cmd = os.environ.get("WERKSTATT_SESSIONS_CMD", "werkstatt-sessions")
    try:
        ok = subprocess.run([cmd], capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        ok = False
    if not ok:
        return False, "%s hatte kein Fenster, und die Werkstatt konnte es nicht starten." % name
    return True, "%s hatte kein Fenster; die Werkstatt hat es gestartet, es verbindet sich in ein, zwei Minuten." % name


# --- a worker's restart (laib#1565) -------------------------------------------
#
# The owner on laib#1565, „1 ja“: a worker of the Auftragsbrett may see a session
# and restart it, but only an unreachable one, never one in a conversation, and
# every restart is written on its card. It asks through dev's proxy (`werkstatt
# sitzungen`, werkstattctl), which runs `werkstatt-sitzungen arbeiter …`; the
# Bote's door above stays as it is. A restart goes through only when the
# measurement says it can help and nobody is talking to the session:
# - look() (laib#1562's reading of the window) says „nicht erreichbar“, and not
#   for a missing login (a restart logs nobody in), a question in the window
#   (the owner's to answer, #1421) or a tmux that does not answer;
# - the passes' measurement (stand's memo) has had it unreachable for GRACE at
#   least, so a session that is still connecting is left alone;
# - the window does not show Claude at work („esc to interrupt“: a turn runs).

BUSY = re.compile(r"esc to interrupt", re.I)


def minuten(sekunden):
    m = int(sekunden // 60)
    return "einer Minute" if m <= 1 else "%d Minuten" % m


def neu_fuer_arbeiter(name, now=None):
    """(ok, sentence): restarts one session for a worker, only when the measurement allows it"""
    now = now or time.time()
    if name not in expected():
        return False, "Eine Werkstatt-Sitzung „%s“ gibt es nicht (oder sie ist abgeschaltet)." % name
    wins = windows()
    zustand, why, _, _ = look(name, wins, processes())
    nichts = " Nichts getan."
    if zustand == "erreichbar":
        return False, "%s ist mit der Claude-App verbunden; ein Neustart bräche ein Gespräch ab.%s" % (name, nichts)
    if why == ANMELDUNG:
        return False, "%s ist nicht angemeldet; ein Neustart meldet niemanden an (Homes → Box → „Claude neu anmelden“).%s" % (name, nichts)
    if why.startswith("wartet auf"):
        return False, "%s %s: diese Frage beantwortet der Besitzer.%s" % (name, why, nichts)
    if wins is None:
        return False, "tmux antwortet nicht; ob %s arbeitet, ist nicht zu sehen.%s" % (name, nichts)
    if name in wins and BUSY.search(screen(wins[name][0])):
        return False, "%s arbeitet gerade (im Fenster: „esc to interrupt“); ein Neustart bräche das ab.%s" % (name, nichts)
    try:
        seit = json.loads((home() / ".werkstatt" / "sitzungen-stand.json").read_text()).get(name, {}).get("erst")
    except (OSError, ValueError, AttributeError):
        seit = None
    if seit is None:
        return False, "%s ist noch nicht als nicht erreichbar gemessen; die nächste Messung kommt mit dem nächsten Durchgang.%s" % (name, nichts)
    if now - seit < GRACE:
        return False, "%s ist erst seit %s nicht erreichbar (%s); sie hat %s Zeit, sich zu verbinden.%s" % (
            name, minuten(now - seit), why, minuten(GRACE), nichts)
    ok, satz = neu(name, now)
    return ok, "%s war seit %s nicht erreichbar (%s). %s" % (name, minuten(now - seit), why, satz)


def arbeiter(argv):
    """`werkstatt-sitzungen arbeiter …` for dev's proxy: one JSON answer"""
    if argv == ["liste"]:
        wins, procs = windows(), processes()
        out = []
        for name in expected():
            zustand, why, _, _ = look(name, wins, procs)
            out.append({"name": name, "zustand": zustand, "warum": why})
        return {"ok": True, "sitzungen": out}
    if len(argv) == 2 and argv[0] in ("zeigen", "neu") and valid(argv[1]):
        if argv[0] == "zeigen":
            z = zeigen(argv[1])
            return dict(z, ok=True) if z else {"ok": False, "satz": "Eine Werkstatt-Sitzung „%s“ gibt es nicht (oder sie ist abgeschaltet)." % argv[1]}
        ok, satz = neu_fuer_arbeiter(argv[1])
        return {"ok": ok, "satz": satz, "name": argv[1]}
    return {"ok": False, "satz": "werkstatt sitzungen [zeigen <name> | neu <name>]"}


def door(token, login_token=""):
    """the door: token for the Bote's /sitzungen, login_token for Homes' /anmeldung (laib#1561), each only its own"""
    from http.server import BaseHTTPRequestHandler

    class Door(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def answer(self, code, body):
            b = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def route(self, method):
            got = self.headers.get("Authorization", "")
            if login_token and hmac.compare_digest(got.encode(), ("Bearer " + login_token).encode()):
                return self.anmeldung(method)
            if not token or not hmac.compare_digest(got.encode(), ("Bearer " + token).encode()):
                return self.answer(401, {"fehler": "Nicht berechtigt."})
            parts = self.path.split("?", 1)[0].strip("/").split("/")
            if parts[0] != "sitzungen" or len(parts) > 3:
                return self.answer(404, {"fehler": "Unbekannt."})
            if len(parts) == 1 and method == "GET":
                st = stand()
                return self.answer(200, {"detail": st["detail"], "sitzungen": st["sitzungen"]})
            name = parts[1] if len(parts) > 1 else ""
            if not valid(name):
                return self.answer(404, {"fehler": "Unbekannte Sitzung."})
            if len(parts) == 2 and method == "GET":
                z = zeigen(name)
                return self.answer(200, z) if z else self.answer(404, {"fehler": "Eine Werkstatt-Sitzung „%s“ gibt es nicht (oder sie ist abgeschaltet)." % name})
            if len(parts) == 3 and parts[2] == "neu" and method == "POST":
                ok, satz = neu(name)
                return self.answer(200 if ok else 409, {"name": name, "ok": ok, "satz": satz})
            return self.answer(405, {"fehler": "Nicht erlaubt."})

        def anmeldung(self, method):
            """Homes' three routes (laib#1561): nothing of the link or the code is logged or kept"""
            path = self.path.split("?", 1)[0].rstrip("/")
            anm = anmeldung()
            if anm is None or path not in ("/anmeldung", "/anmeldung/code"):
                return self.answer(404, {"fehler": "Unbekannt."})
            if path == "/anmeldung" and method == "GET":
                z = anm.zustand()
                st = stand()
                z.update(erreichbar=sum(r["zustand"] == "erreichbar" for r in st["sitzungen"]), sitzungen=len(st["sitzungen"]))
                return self.answer(200, z)
            if method != "POST":
                return self.answer(405, {"fehler": "Nicht erlaubt."})
            if path == "/anmeldung":
                with _login_lock:
                    ok, out = anm.starten()
                return self.answer(200, {"ok": True, "link": out}) if ok else self.answer(503, {"ok": False, "satz": out})
            n = int(self.headers.get("Content-Length") or 0)
            try:
                c = json.loads(self.rfile.read(n) if 0 < n <= 8192 else b"{}").get("code")
            except (ValueError, AttributeError):
                c = None
            with _login_lock:
                ok, satz, bis = anm.code(c if isinstance(c, str) else "", lambda: [neu(x) for x in expected()])
            return self.answer(200 if ok else 409, {"ok": ok, "satz": satz, "bis": bis})

        def do_GET(self):
            self.route("GET")

        def do_POST(self):
            self.route("POST")

    return Door


def dienen():
    from http.server import ThreadingHTTPServer
    tokens = []
    files = (os.environ.get("WERKSTATT_SITZUNGEN_TOKEN_FILE", "/run/laib/sitzungen-token"),
             os.environ.get("WERKSTATT_ANMELDUNG_TOKEN_FILE", "/run/laib/anmeldung-token"))
    for f in files:
        try:
            tokens.append(open(f).read().strip())
        except OSError:
            tokens.append("")
    if not any(tokens):
        print("werkstatt-sitzungen: no token (%s): the door stays shut" % ", ".join(files), file=sys.stderr)
        return 1
    host, _, port = os.environ.get("WERKSTATT_SITZUNGEN_LISTEN", "0.0.0.0:8792").rpartition(":")
    ThreadingHTTPServer((host, int(port)), door(*tokens)).serve_forever()
    return 0


def main(argv):
    if len(argv) == 2 and argv[0] == "importe":
        line = importe(argv[1])
        if line:
            print(line, file=sys.stderr if "WARNING" in line else sys.stdout)
        return 0
    if argv == ["stand"]:
        st = stand()
        print(st["detail"])
        for f in st["findings"]:
            print("  %s: %s" % (f["severity"], f["detail"]))
        return 0
    if len(argv) == 2 and argv[0] == "zeigen":
        z = zeigen(argv[1])
        if not z:
            print("keine Sitzung %s" % argv[1], file=sys.stderr)
            return 1
        print("%s: %s%s" % (z["name"], z["zustand"], ": " + z["warum"] if z["warum"] else ""))
        print(z["fenster"])
        return 0
    if len(argv) == 2 and argv[0] == "neu" and valid(argv[1]):
        ok, satz = neu(argv[1])
        print(satz, file=sys.stdout if ok else sys.stderr)
        return 0 if ok else 1
    if argv == ["messen"]:
        m = messen()
        print("%s: %d von %d Sitzungen erreichbar" % (m["version"], sum(t["kaputt"] == 0 for t in m["teile"].values()), len(m["teile"])))
        return 0
    if argv == ["dienen"]:
        return dienen()
    if argv[:1] == ["arbeiter"]:
        out = arbeiter(argv[1:])
        print(json.dumps(out, ensure_ascii=False))
        return 0 if out.get("ok") else 1
    print("usage: werkstatt-sitzungen importe <checkout> | stand | messen | zeigen <name> | neu <name> | dienen", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

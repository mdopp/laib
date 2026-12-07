#!/usr/bin/env python3
"""werkstatt-sitzungen: the Werkstatt's Claude sessions, for werkstatt-sessions (#383).

  werkstatt-sitzungen importe <checkout>   answer Claude Code's question about
                                           external CLAUDE.md imports (#1419)
  werkstatt-sitzungen stand                measure every expected session and
                                           write laib's status file (#1420)
  werkstatt-sitzungen zeigen <name>        one session's state and its window's
                                           last lines, secrets redacted (#1421)
  werkstatt-sitzungen neu <name>           restart that one session (#1421)
  werkstatt-sitzungen dienen               the door the Bote asks for the owner (#1421)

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
# - Remote Control is connected: Claude Code's footer pill reads „/rc“ (its
#   „/rc active“), not „/rc failed“, „/rc reconnecting“, „/rc connecting…“,
#   and not missing — a start-up dialog covers the footer, and its text is what
#   the finding quotes.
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
PILL = re.compile(r"(?:^|\s)/rc(?: (failed|reconnecting|connecting\S*|active))?\s*$")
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


def screen(idx):
    return tmux("capture-pane", "-p", "-t", "=%s:%s" % (TMUX_SESSION, idx)) or ""


def look(name, wins, procs):
    """(zustand, why, the window's last lines): zustand erreichbar or nicht erreichbar"""
    if wins is None:
        return "nicht erreichbar", "tmux antwortet nicht", ""
    if name not in wins:
        return "nicht erreichbar", "kein Fenster", ""
    idx, dead, pid = wins[name]
    text = screen(idx)
    lines = [" ".join(line.strip(" │╭╮╰╯─").split()) for line in text.splitlines()]
    tail = "\n".join([line for line in lines if line][-LINES:])
    if dead:
        return "nicht erreichbar", "beendet", tail
    if not claude_runs(pid, procs):
        return "nicht erreichbar", "kein claude im Fenster", tail
    pill = None
    for line in text.splitlines():
        m = PILL.search(line.rstrip())
        if m:
            pill = m.group(1) or "active"
    if pill == "active":
        return "erreichbar", "", tail
    for line in text.splitlines():
        if any(d in line for d in DIALOG):
            first = next((x.strip(" │╭╮╰╯─") for x in text.splitlines() if "?" in x), line.strip(" │╭╮╰╯─"))
            return "nicht erreichbar", "wartet auf „%s“" % first.strip(), tail
    if pill:
        return "nicht erreichbar", "Remote Control: " + {"failed": "fehlgeschlagen", "reconnecting": "verbindet neu"}.get(pill, "verbindet"), tail
    return "nicht erreichbar", "Remote Control nicht verbunden", tail


def mode_line():
    if os.environ.get("WERKSTATT_PERMISSION_MODE", "default") == "bypass":
        return "bypass", "Claude-Sitzungen ohne Rückfragen: jeder Befehl läuft ohne Nachfrage (PERMISSION_MODE bypass)"
    return "default", "Claude-Sitzungen fragen nach, bevor sie etwas ausführen (PERMISSION_MODE default)"


FAEHIG = os.environ.get("WERKSTATT_FAEHIG") or "werkstatt-faehig"


def faehig_befunde(run=subprocess.run) -> list:
    """what each lane can no longer do of what the matrix promises it (werkstatt-faehig, laib#1489), from
    the lanes' hourly runs beside this status file; a read that fails is said, never green"""
    try:
        p = run([FAEHIG, "befunde", "--ordner", str(Path(STATUS).parent)], capture_output=True, text=True, timeout=30)
        out = json.loads(p.stdout)
        return [f for f in out if isinstance(f, dict) and f.get("detail")]
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        return [{"severity": "gelb", "unmeasured": True, "detail": "Fähigkeiten der Werkstatt: nicht gelesen (werkstatt-faehig befunde)"}]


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
    for name in names:
        zustand, why, tail = look(name, wins, procs)
        row = {"name": name, "zustand": zustand}
        if zustand != "erreichbar":
            since = memo.get(name, {}).get("seit", now) if memo.get(name, {}).get("warum") == why else now
            memo_new[name] = {"warum": why, "seit": since}
            row.update(warum=why, seit=datetime.datetime.fromtimestamp(since, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
            if now - since >= GRACE:
                by_why.setdefault(why, []).append((name, tail))
        rows.append(row)
    memo_path.parent.mkdir(parents=True, exist_ok=True)
    memo_path.write_text(json.dumps(memo_new))
    rueck, mode = mode_line()
    findings = []
    # Every session unreachable past GRACE is the Werkstatt down: then, and only
    # then, its restart is the repair laib offers (owner 2026-12-07); one session
    # down is restarted on its own (werkstatt-sitzungen neu), never all of them.
    down = bool(names) and sum(len(v) for v in by_why.values()) == len(names)
    for why, items in by_why.items():
        n = len(items)
        who = ", ".join(n_ for n_, _ in items)
        tail = next((t for _, t in items if t), "")
        detail = ("Claude-Sitzung %s ist nicht erreichbar: %s" % (who, why) if n == 1 else
                  "%d Claude-Sitzungen sind nicht erreichbar: %s (%s)" % (n, why, who))
        if tail:
            detail += ". Im Fenster: „%s“" % scrub(" ⏎ ".join(tail.splitlines()))[:400]
        finding = {"severity": "rot", "detail": detail,
                   "fix": "laib diag werkstatt; in der Werkstatt: werkstatt-sitzungen zeigen <name>, neu starten mit werkstatt-sitzungen neu <name>"}
        if down:
            finding["repair"] = ["restart", "werkstatt"]
        findings.append(finding)
    if rueck == "bypass":
        findings.append({"severity": "info", "detail": mode})   # the owner's choice, named so nobody forgets it is on (#898)
    faehig = faehig_befunde()
    findings += faehig
    ok = sum(r["zustand"] == "erreichbar" for r in rows)
    detail = ("%d von %d Claude-Sitzungen erreichbar · %s" % (ok, len(rows), mode)) if rows else "keine Claude-Sitzung eingerichtet · " + mode
    detail += " · Fähigkeiten " + ("wie versprochen" if not faehig else "mit %d Befund%s" % (len(faehig), "" if len(faehig) == 1 else "en"))
    status = {"at": datetime.datetime.fromtimestamp(now, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
              "detail": detail, "rueckfragen": rueck, "sitzungen": rows, "findings": findings}
    out = Path(STATUS)
    if out.parent.is_dir():
        tmp = out.with_name(out.name + ".tmp")
        tmp.write_text(json.dumps(status, ensure_ascii=False, indent=1) + "\n")
        os.replace(tmp, out)
    return status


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


def zeigen(name):
    """{name, zustand, warum, fenster} of one expected session, or None"""
    if name not in expected():
        return None
    zustand, why, tail = look(name, windows(), processes())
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


def door(token):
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

        def do_GET(self):
            self.route("GET")

        def do_POST(self):
            self.route("POST")

    return Door


def dienen():
    from http.server import ThreadingHTTPServer
    token = ""
    f = os.environ.get("WERKSTATT_SITZUNGEN_TOKEN_FILE", "/run/laib/sitzungen-token")
    try:
        token = open(f).read().strip()
    except OSError:
        pass
    if not token:
        print("werkstatt-sitzungen: no token (%s): the door stays shut" % f, file=sys.stderr)
        return 1
    host, _, port = os.environ.get("WERKSTATT_SITZUNGEN_LISTEN", "0.0.0.0:8792").rpartition(":")
    ThreadingHTTPServer((host, int(port)), door(token)).serve_forever()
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
    if argv == ["dienen"]:
        return dienen()
    print("usage: werkstatt-sitzungen importe <checkout> | stand | zeigen <name> | neu <name> | dienen", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

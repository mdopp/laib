#!/usr/bin/env python3
"""werkstatt-sitzungen: the Werkstatt's Claude sessions, for werkstatt-sessions (#383).

  werkstatt-sitzungen importe <checkout>   answer Claude Code's question about
                                           external CLAUDE.md imports (#1419)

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
import json, os, re, sys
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


def main(argv):
    if len(argv) == 2 and argv[0] == "importe":
        line = importe(argv[1])
        if line:
            print(line, file=sys.stderr if "WARNING" in line else sys.stdout)
        return 0
    print("usage: werkstatt-sitzungen importe <checkout>", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

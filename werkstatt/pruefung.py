#!/usr/bin/env python3
"""werkstatt-laib-pruefung (laib#1357): a Laib review card per release and per PR into the kernel.

The owner, 2026-12-04: „Können wir solche Prüfungen als Teil der Pipeline
durchführen? Am besten hinterher in der Werkstatt.“ CI holds the mechanical
guards on every PR (cmd/laib/minimal1368_test.go); this is the second layer,
after the merge, not blocking: for every new release of mdopp/laib and every
merged PR that touches cmd/laib/ or haushalt/, one card on the Auftragsbrett
for the Claude lane, which runs the skill does-this-belong-in-laib against
that diff (attached to the card). It ends complete (nothing found) or files
one issue per finding and blocks for the owner. It never moves code and
never changes the box.

Runs once an hour in the Werkstatt (the entrypoint's boxcheck pass), as dev
with gh's login. Its memory is one file (~/.local/state/werkstatt/
laib-pruefung.json): the first pass remembers what is there and files
nothing, so a new Werkstatt does not review the whole history. Each card
has an idempotency key (laib-pruefung:<tag> or :pr<N>), so a pass that died
halfway files nothing twice.
"""
import json, os, subprocess, sys, tempfile
from pathlib import Path

REPO = os.environ.get("PRUEFUNG_REPO") or "mdopp/laib"
PFADE = ("cmd/laib/", "haushalt/")
STATE = Path(os.environ.get("PRUEFUNG_STATE") or Path.home() / ".local/state/werkstatt/laib-pruefung.json")
HERMES = os.environ.get("BRETT_HERMES") or "/usr/local/bin/hermes"
BRETT = os.environ.get("HERMES_KANBAN_HOME") or "/auftragsbrett"
LANE = "claude"

AUFGABE = """Prüfe {was} nach dem Skill does-this-belong-in-laib (laib#1357): gehört jede neue Funktion in Laib, und ist sie sicher?

Die Änderung hängt an der Karte ({datei}){quelle}. Lies zuerst den Skill, dann die Änderung; wichtig sind cmd/laib/, haushalt/, internal/policy und neue Verben, Hände, Programme und Verbindungen.

- Nichts gefunden: schließ die Karte mit einem Satz ab.
- Für jeden Befund ein Issue in {repo}: gh issue create --repo {repo} --title "Laib-Prüfung: …" mit Datei, Stelle, warum es nicht in Laib gehört oder nicht sicher ist, und deinem Vorschlag. Dann halte die Karte an und nenne dem Besitzer die Issues.
- Du änderst keinen Code, öffnest keinen Pull Request und änderst die Box nicht.
"""


def gh(*args, run=subprocess.run):
    p = run(["gh", *args], capture_output=True, text=True, timeout=300)
    if p.returncode != 0:
        raise RuntimeError("gh %s: %s" % (args[0], (p.stderr or p.stdout).strip()[-300:]))
    return p.stdout


def neues(gh=gh):
    """(releases newest last as [tag, previous tag], merged PRs touching the kernel as [number, title])."""
    tags = [r["tagName"] for r in json.loads(gh("release", "list", "--repo", REPO, "--limit", "10", "--json", "tagName,publishedAt"))]
    tags.reverse()   # gh lists the newest first
    releases = [[t, tags[i - 1]] for i, t in enumerate(tags) if i > 0]
    prs = json.loads(gh("pr", "list", "--repo", REPO, "--state", "merged", "--limit", "30", "--json", "number,title,files"))
    kern = [[p["number"], p["title"]] for p in prs if any(f.get("path", "").startswith(PFADE) for f in p.get("files") or [])]
    return releases, sorted(kern)


def diff(art, ziel, gh=gh):
    if art == "release":
        return gh("api", "repos/%s/compare/%s...%s" % (REPO, ziel[1], ziel[0]), "-H", "Accept: application/vnd.github.diff")
    return gh("pr", "diff", str(ziel[0]), "--repo", REPO)


def hermes(*args, run=subprocess.run):
    env = dict(os.environ, HERMES_KANBAN_HOME=BRETT)   # by name: the hourly pass is a login shell (env -i, laib#1375)
    p = run([HERMES, "kanban", "--board", "haus", *args], capture_output=True, text=True, env=env, timeout=120)
    if p.returncode != 0:
        raise RuntimeError("hermes kanban %s: %s" % (args[0], (p.stderr or p.stdout).strip()[-300:]))
    return p.stdout


def karte(art, ziel, patch, hermes=hermes):
    """One card for the Claude lane with the diff attached; its id."""
    if art == "release":
        titel, was, key = "Laib-Prüfung: Release %s" % ziel[0], "Laib %s (seit %s)" % tuple(ziel), "laib-pruefung:%s" % ziel[0]
        quelle = "; die Pull Requests darin, die cmd/laib oder haushalt ändern, haben eigene Karten: hier zählt, was zusammen entsteht"
    else:
        titel, was, key = "Laib-Prüfung: PR #%d %s" % tuple(ziel), "den Pull Request #%d „%s“" % tuple(ziel), "laib-pruefung:pr%d" % ziel[0]
        quelle = ""
    datei = "laib-%s.diff" % (ziel[0] if art == "release" else "pr%d" % ziel[0])
    body = AUFGABE.format(was=was, datei=datei, quelle=quelle, repo=REPO)
    task = json.loads(hermes("create", titel, "--body", body, "--assignee", LANE, "--idempotency-key", key,
                             "--created-by", "werkstatt", "--json"))
    if not any(a.get("filename") == datei for a in json.loads(hermes("attachments", task["id"], "--json") or "[]")):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / datei
            f.write_text(patch)
            hermes("attach", task["id"], str(f), "--author", "werkstatt")
    return task["id"]


def durchgang(gh=gh, hermes=hermes):
    """One pass: the new releases and kernel PRs, one card each. What it filed."""
    releases, prs = neues(gh)
    try:
        st = json.loads(STATE.read_text())
    except (OSError, ValueError):
        st = None
    if st is None:   # the first pass: remember, file nothing
        st, out = {"releases": [r[0] for r in releases], "prs": [p[0] for p in prs]}, []
    else:
        out = []
        for art, items, seen, kennung in (("release", releases, st["releases"], lambda z: z[0]), ("pr", prs, st["prs"], lambda z: z[0])):
            for z in items:
                if kennung(z) in seen:
                    continue
                out.append(karte(art, z, diff(art, z, gh), hermes))
                seen.append(kennung(z))   # after the card: a pass that died before files it again, once (the key)
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_name(STATE.name + ".tmp")
    tmp.write_text(json.dumps(st))
    os.replace(tmp, STATE)
    return out


def main():
    try:
        print(json.dumps({"karten": durchgang()}))
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as e:
        print("werkstatt-laib-pruefung: %s" % e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

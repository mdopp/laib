#!/usr/bin/env python3
"""werkstatt-laib-pruefung (laib#1357): at most one Laib review card a day, for all that is new.

The owner, 2026-12-04: „Können wir solche Prüfungen als Teil der Pipeline
durchführen? Am besten hinterher in der Werkstatt.“ CI holds the mechanical
guards on every PR (cmd/laib/minimal1368_test.go); this is the second layer,
after the merge, not blocking: when mdopp/laib has new releases or merged PRs
that touch cmd/laib/ or haushalt/, one card on the Auftragsbrett for the
Claude lane, which runs the skill does-this-belong-in-laib against the one
diff since the last review (attached to the card). It never moves code and
never changes the box.

The owner, 2026-12-07, on seven blocked review cards in a day of ten
releases: „Warum jede Version?“ So: at most one card a day (the house's
date), covering every release and kernel PR since the last review in one
range. Findings stay GitHub issues. The card blocks only when the owner must
decide, one question at a time with chips (skill fuehre-mich); otherwise it
completes and links the issues. A review card still waiting (not running,
not done) when the next one is filed is covered by it: its range starts
where the waiting card's did, and the older card is archived with a line
naming its successor. Cards filed before this routine kept their ranges are
not touched.

Runs once an hour in the Werkstatt (the entrypoint's boxcheck pass), as dev
with gh's login. Its memory is one file (~/.local/state/werkstatt/
laib-pruefung.json): the first pass remembers what is there and files
nothing, so a new Werkstatt does not review the whole history. Each card has
the idempotency key laib-pruefung:<date>, so a pass that died halfway files
nothing twice.
"""
import json, os, subprocess, sys, tempfile, time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

REPO = os.environ.get("PRUEFUNG_REPO") or "mdopp/laib"
PFADE = ("cmd/laib/", "haushalt/")
STATE = Path(os.environ.get("PRUEFUNG_STATE") or Path.home() / ".local/state/werkstatt/laib-pruefung.json")
HERMES = os.environ.get("BRETT_HERMES") or "/usr/local/bin/hermes"
BRETT = os.environ.get("HERMES_KANBAN_HOME") or "/auftragsbrett"
TZ = ZoneInfo(os.environ.get("TZ_HAUS") or "Europe/Berlin")
LANE = "claude"
WARTET = ("todo", "ready", "blocked", "triage")   # a review nobody works on now: the next one covers it

AUFGABE = """Prüfe, was seit der letzten Prüfung neu in Laib ist, nach dem Skill does-this-belong-in-laib (laib#1357): gehört jede neue Funktion in Laib, und ist sie sicher?

Neu seit {von}: {neu}.{abgeloest}
Die ganze Änderung {von}…{bis} hängt an der Karte ({datei}); in einem Klon: git diff {von} {bis}. Lies zuerst den Skill, dann die Änderung; wichtig sind cmd/laib/, haushalt/, internal/policy und neue Verben, Hände, Programme und Verbindungen.

- Für jeden Befund ein Issue in {repo}: gh issue create --repo {repo} --title "Laib-Prüfung: …" mit Datei, Stelle, warum es nicht in Laib gehört oder nicht sicher ist, und deinem Vorschlag. Sieh vorher nach (gh issue list --repo {repo} --state open --search "Laib-Prüfung in:title"): hat ein Befund schon ein Issue, legst du keins dazu und nennst das vorhandene.
- Muss der Besitzer nichts entscheiden (nichts gefunden, oder jeder Befund ist Arbeit für einen Entwickler): schließ die Karte ab, mit einem Satz und je Issue einer Zeile mit Link.
- Nur wenn der Besitzer entscheiden muss: führ ihn nach dem Skill fuehre-mich, eine Frage auf einmal, mit kanban_block und der wahl in den Metadaten (zwei bis vier kurze Antworten, die empfohlene zuerst). Jede Frage so, dass eine Chefin oder ein Technikchef sie in einer halben Minute entscheidet: was ansteht, was jede Antwort im Haus ändert, ohne Fachbegriffe, das Issue als Link dazu. Nach der letzten Antwort schließ die Karte ab.
- Du änderst keinen Code, öffnest keinen Pull Request und änderst die Box nicht.
"""


def gh(*args, run=subprocess.run):
    p = run(["gh", *args], capture_output=True, text=True, timeout=300)
    if p.returncode != 0:
        raise RuntimeError("gh %s: %s" % (args[0], (p.stderr or p.stdout).strip()[-300:]))
    return p.stdout


def neues(gh=gh):
    """(the release tags, oldest first; merged PRs touching the kernel as [number, title])."""
    tags = [r["tagName"] for r in json.loads(gh("release", "list", "--repo", REPO, "--limit", "30", "--json", "tagName,publishedAt"))]
    tags.reverse()   # gh lists the newest first
    prs = json.loads(gh("pr", "list", "--repo", REPO, "--state", "merged", "--limit", "50", "--json", "number,title,files"))
    kern = [[p["number"], p["title"]] for p in prs if any(f.get("path", "").startswith(PFADE) for f in p.get("files") or [])]
    return tags, sorted(kern)


def hermes(*args, run=subprocess.run):
    env = dict(os.environ, HERMES_KANBAN_HOME=BRETT)   # by name: the hourly pass is a login shell (env -i, laib#1375)
    p = run([HERMES, "kanban", "--board", "haus", *args], capture_output=True, text=True, env=env, timeout=120)
    if p.returncode != 0:
        raise RuntimeError("hermes kanban %s: %s" % (args[0], (p.stderr or p.stdout).strip()[-300:]))
    return p.stdout


def stand(tid, hermes=hermes):
    """A card's status; None when the board does not have it."""
    try:
        return (json.loads(hermes("show", tid, "--json")).get("task") or {}).get("status")
    except (RuntimeError, ValueError):
        return None


def karte(tag, von, bis, tags, prs, patch, hermes=hermes, abgeloest=()):
    """The day's card for the Claude lane, the diff attached; its id."""
    teile = []
    if tags:
        teile.append("Release " + tags[0] if len(tags) == 1 else "Releases %s–%s" % (tags[0], tags[-1]))
    if prs:
        teile.append("PR #%d" % prs[0][0] if len(prs) == 1 else "%d PRs in den Kern" % len(prs))
    titel = "Laib-Prüfung: %s · %s" % (tag, ", ".join(teile))
    neu = "; ".join((["die Releases " + ", ".join(tags)] if tags else []) +
                    (["die Pull Requests in den Kern " + ", ".join("#%d „%s“" % tuple(p) for p in prs)] if prs else []))
    datei = "laib-%s.diff" % tag
    alt = ("\nDiese Prüfung löst %s ab: was dort noch auf den Besitzer wartete, fragst du hier mit, ihre Issues stehen schon."
           % ", ".join(abgeloest)) if abgeloest else ""
    body = AUFGABE.format(von=von, bis=bis[:12], neu=neu, abgeloest=alt, datei=datei, repo=REPO)
    task = json.loads(hermes("create", titel, "--body", body, "--assignee", LANE, "--idempotency-key", "laib-pruefung:" + tag,
                             "--created-by", "werkstatt", "--json"))
    if not any(a.get("filename") == datei for a in json.loads(hermes("attachments", task["id"], "--json") or "[]")):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / datei
            f.write_text(patch)
            hermes("attach", task["id"], str(f), "--author", "werkstatt")
    return task["id"]


def speichern(st):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_name(STATE.name + ".tmp")
    tmp.write_text(json.dumps(st))
    os.replace(tmp, STATE)


def durchgang(gh=gh, hermes=hermes, jetzt=time.time):
    """One pass: at most one card a day for the new releases and kernel PRs. What it filed."""
    tags, prs = neues(gh)
    try:
        st = json.loads(STATE.read_text())
    except (OSError, ValueError):
        st = None
    if st is None:   # the first pass: remember, file nothing
        speichern({"releases": tags, "prs": [p[0] for p in prs], "bis": tags[-1] if tags else None, "tag": None, "offen": []})
        return []
    st.setdefault("bis", st["releases"][-1] if st["releases"] else None)   # a state of the card per release (until 2026-12-07)
    st.setdefault("tag", None)
    st.setdefault("offen", [])
    neue_tags = [t for t in tags if t not in st["releases"]]
    neue_prs = [p for p in prs if p[0] not in st["prs"]]
    heute = datetime.fromtimestamp(jetzt(), TZ).strftime("%Y-%m-%d")
    if not (neue_tags or neue_prs) or st["tag"] == heute or not st["bis"]:
        return []   # nothing new, or today's card is filed: tomorrow's covers the rest
    bis = json.loads(gh("api", "repos/%s/commits/main" % REPO))["sha"]
    offen = [(o, stand(o["id"], hermes)) for o in st["offen"]]
    gedeckt = [o for o, s in offen if s in WARTET]
    von = gedeckt[0]["von"] if gedeckt else st["bis"]
    try:
        patch = gh("api", "repos/%s/compare/%s...%s" % (REPO, von, bis), "-H", "Accept: application/vnd.github.diff")
    except RuntimeError as e:   # GitHub refuses a diff that is too large: the card says how to get it
        patch = "GitHub gab den Diff nicht heraus (%s).\nIm Klon: git diff %s %s\n" % (e, von, bis)
    tid = karte(heute, von, bis, neue_tags, neue_prs, patch, hermes, [o["id"] for o in gedeckt])
    for o in gedeckt:
        if o["id"] != tid:
            hermes("comment", o["id"], "Abgelöst durch %s, die Laib-Prüfung vom %s: sie umfasst alles seit %s. "
                   "Die Issues dieser Karte bleiben offen." % (tid, heute, o["von"]), "--author", "werkstatt")
            hermes("archive", o["id"])
    st["offen"] = [o for o, s in offen if s == "running"] + [{"id": tid, "von": von}]
    st["releases"] += neue_tags
    st["prs"] += [p[0] for p in neue_prs]
    st["bis"], st["tag"] = bis, heute
    speichern(st)
    return [tid]


def main():
    try:
        print(json.dumps({"karten": durchgang()}))
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as e:
        print("werkstatt-laib-pruefung: %s" % e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

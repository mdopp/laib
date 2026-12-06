#!/usr/bin/env python3
"""werkstatt-wissen (laib#1347): the Werkstatt's knowledge, one place every worker reads.

What the workers learned about the owner and this box: short lines in
WISSEN.md, a git repository on its own data path (/werkstatt-wissen,
${DATA_DIR}/werkstatt/wissen), mounted in the Werkstatt and the Claude lane.
Decisions stay in the ADRs; nothing of the family's goes here (ADR 0032).

  werkstatt-wissen text                  the knowledge as committed (every worker's context)
  werkstatt-wissen vorschlagen ZEILE [--statt ALT] [--box] [--karte ID]
  werkstatt-wissen streichen ALT [--karte ID]
                                         a proposed change, a comment on the card „Wissen“
  werkstatt-wissen entscheiden           the owner's „ja 3“ / „nein 3“ / „ja alle“ on that card, applied
  werkstatt-wissen karte                 the standing card „Wissen“ on the board, its text the knowledge
  werkstatt-wissen aus-claude            Claude's memory entries, once, as proposals

**Nobody writes it silently.** A worker proposes; only `entscheiden` changes
WISSEN.md, and only for a proposal a comment by „du“ (the owner, through the
Bote's door from the Homes app) answered with ja. Every change is a commit
naming the proposal and the owner's words. What a worker reads is the
committed file (`text` puts back an edit nobody committed).

**Only dev writes the repository** (laib#1402): the board's workers run as
arbeiter, the Claude lane in its own container with the folder read-only;
a hook or a config they wrote into it would run when dev commits. So a
worker's `vorschlagen` without write access posts the proposal as a marked
comment on the card (VORSCHLAG), and dev's `entscheiden` (the entrypoint's
pass every few minutes) checks it again, numbers it and says it there.
Limits: a worker with a shell could write a comment as „du“ with Hermes'
CLI; the history shows each change with the comment it came from.
"""
import argparse, fcntl, json, os, re, subprocess, sys, time, urllib.request
from pathlib import Path

DIR = Path(os.environ.get("WERKSTATT_WISSEN") or "/werkstatt-wissen")
BRETT = os.environ.get("HERMES_KANBAN_HOME") or "/auftragsbrett"
BOARD = os.environ.get("HERMES_KANBAN_BOARD") or "haus"
HERMES = os.environ.get("BRETT_HERMES") or "/usr/local/bin/hermes"
KEY = "werkstatt-wissen"          # the standing card's idempotency key
AUTHOR = "werkstatt"
OWNER = "du"                      # the Bote's door writes the owner's messages as „du“ (ADR 0038 §4)
VORSCHLAG = "Vorschlag eines Arbeiters für das Wissen: "   # a worker's proposal, dev numbers it (laib#1402)
ABSCHNITTE = {False: "## Wie der Besitzer arbeitet", True: "## Was wir über diese Box wissen"}
SEED = """# Wissen der Werkstatt

Was die Werkstatt über den Besitzer und diese Box gelernt hat. Jeder Arbeiter liest es, bevor er eine Karte anfängt; geändert wird es nur mit dem Ja des Besitzers auf der Karte „Wissen“ (laib#1347). Keine Daten der Familie (ADR 0032); Entscheidungen stehen in den ADRs.

## Wie der Besitzer arbeitet

## Was wir über diese Box wissen
"""
# what is the family's, not a working rule: an address, a number, an account
PRIVAT = [re.compile(p) for p in (r"[\w.+-]+@[\w-]+\.[\w.]+", r"\+\d[\d /-]{7,}", r"\b0\d{3,}[ /-]?\d{4,}", r"\b[A-Z]{2}\d{2}(?: ?\d{4}){4}")]


def schreibt():
    """Whether this user may write the repository: dev may, a worker may not (laib#1402)."""
    return os.access(DIR if DIR.exists() else DIR.parent, os.W_OK)


def git(*args, check=True):
    return subprocess.run(["git", "-C", str(DIR), *args], capture_output=True, text=True, check=check).stdout


def anlegen():
    """The repository with its seed, once."""
    DIR.mkdir(parents=True, exist_ok=True)
    if not (DIR / ".git").exists():
        git("init", "-q")
        git("config", "user.name", "werkstatt-wissen")
        git("config", "user.email", "werkstatt@localhost")
        (DIR / ".gitignore").write_text("stand.json\n.lock\n")
        (DIR / "WISSEN.md").write_text(SEED)
        git("add", "WISSEN.md", ".gitignore")
        git("commit", "-qm", "Wissen: angelegt (laib#1347)")


class Stand:
    """stand.json under a lock: the open proposals, the next number, how many of the card's comments were read."""

    def __enter__(self):
        anlegen()
        self.lock = open(DIR / ".lock", "w")
        fcntl.flock(self.lock, fcntl.LOCK_EX)
        try:
            self.d = json.loads((DIR / "stand.json").read_text())
        except (OSError, ValueError):
            self.d = {}
        self.d.setdefault("naechste", 1)
        self.d.setdefault("offen", [])
        self.d.setdefault("gelesen", 0)
        return self

    def __exit__(self, *exc):
        if exc[0] is None:
            tmp = DIR / "stand.json.tmp"
            tmp.write_text(json.dumps(self.d, ensure_ascii=False, indent=1))
            os.replace(tmp, DIR / "stand.json")
        self.lock.close()


def text():
    """The committed knowledge; an edit nobody committed is put back first."""
    if not (DIR / ".git").exists():
        return ""
    if schreibt() and git("status", "--porcelain", "WISSEN.md").strip():
        git("checkout", "--", "WISSEN.md")
        print("werkstatt-wissen: WISSEN.md war ohne Zustimmung geändert; der bestätigte Stand gilt", file=sys.stderr)
    return git("show", "HEAD:WISSEN.md")


def zeilen(t):
    return [l[2:].strip() for l in t.splitlines() if l.startswith("- ")]


def pruefen(zeile):
    """None when the line may be proposed, else the German reason."""
    if not zeile.strip() or "\n" in zeile or len(zeile) > 300:
        return "Ein Vorschlag ist eine Zeile, höchstens 300 Zeichen."
    if any(p.search(zeile) for p in PRIVAT):
        return "Das sieht nach Daten einer Person aus (Adresse, Nummer, Konto): die gehören nicht ins Wissen der Werkstatt."
    return None


def anwenden(t, v):
    """The knowledge with proposal v applied, or None when it no longer fits."""
    lines = t.splitlines()
    if v["art"] == "neu":
        if v["zeile"] in zeilen(t):
            return t
        head = ABSCHNITTE[bool(v.get("box"))]
        i = lines.index(head) if head in lines else len(lines)
        j = i + 1
        while j < len(lines) and not lines[j].startswith("## "):
            j += 1
        while j > i + 1 and not lines[j - 1].strip():
            j -= 1
        lines.insert(j, "- " + v["zeile"])
        return "\n".join(lines) + "\n"
    alt = "- " + v["alt"]
    if alt not in lines:
        return None
    if v["art"] == "streichen":
        lines.remove(alt)
    else:
        lines[lines.index(alt)] = "- " + v["zeile"]
    return "\n".join(lines) + "\n"


def beschreiben(v):
    was = {"neu": "neu: „%(zeile)s“", "streichen": "streichen: „%(alt)s“", "ersetzen": "„%(alt)s“ wird „%(zeile)s“"}[v["art"]] % v
    return "%d. %s%s" % (v["n"], was, " — " + v["quelle"] if v.get("quelle") else "")


def hermes(*args, run=subprocess.run):
    env = dict(os.environ, HERMES_KANBAN_HOME=BRETT)   # by name: a login shell (env -i) has none (laib#1375)
    p = run([HERMES, "kanban", "--board", BOARD, *args], capture_output=True, text=True, env=env, timeout=60)
    if p.returncode != 0:
        raise RuntimeError("hermes kanban %s: %s" % (args[0], (p.stderr or p.stdout).strip()[-300:]))
    return p.stdout


def koerper(t, offen):
    body = t.split("\n## ", 1)
    wissen = "## " + body[1] if len(body) == 2 else t
    out = ("Das weiß die Werkstatt über dich und diese Box. Jeder Arbeiter liest es, bevor er eine Karte anfängt; "
           "geändert wird nur, was du hier bestätigst.\n\nFrag hier („Was weißt du über mich?“), sag, was nicht mehr "
           "stimmt („Streich das mit …“), oder antworte auf einen Vorschlag mit „ja 3“, „nein 3“ oder „ja alle“.\n\n" + wissen.strip())
    if offen:
        out += "\n\nOffene Vorschläge:\n" + "\n".join(beschreiben(v) for v in offen)
    return out


def modell():
    """The household's model from llama's list: chatting about the knowledge takes no GPU window."""
    env = dict(os.environ)
    try:
        for line in open(os.environ.get("BRETT_ENV") or "/run/laib/brett.env"):
            k, _, v = line.rstrip("\n").partition("=")
            env.setdefault(k, v)
    except OSError:
        pass
    url = (env.get("MODEL_URL") or "http://host.containers.internal:11435/v1").rstrip("/") + "/models"
    try:
        req = urllib.request.Request(url, headers={"Authorization": "Bearer " + (env.get("MODEL_KEY") or "llama")})
        with urllib.request.urlopen(req, timeout=10) as r:
            return next((m["id"] for m in json.load(r).get("data") or [] if isinstance(m, dict) and m.get("household")), None)
    except (OSError, ValueError, KeyError):
        return None


def karte(st, hermes=hermes, modell=modell):
    """The standing card „Wissen“: made when it is missing, made new when a worker completed it (a
    standing card never ends), its text the knowledge and the open proposals. Its id."""
    task = None
    if st.d.get("karte"):
        try:
            task = json.loads(hermes("show", st.d["karte"], "--json"))["task"]
        except (RuntimeError, ValueError, KeyError):
            task = None
    if task and task.get("status") in ("done", "archived"):
        if task["status"] == "done":
            hermes("archive", task["id"])
        task = None
    if task is None:
        args = ["create", "Wissen", "--assignee", "qwen", "--idempotency-key", KEY, "--created-by", AUTHOR,
                "--initial-status", "blocked", "--json"]
        m = modell()
        if m:
            args += ["--model", m]
        task = json.loads(hermes(*args))
        st.d["karte"], st.d["gelesen"] = task["id"], 0
    body = koerper(text(), st.d["offen"])
    if task.get("body") != body:
        hermes("edit", task["id"], "--body", body)
    return task["id"]


def gepruefter(art, zeile, alt, box, quelle):
    """A proposal's fields, checked against the committed knowledge; ValueError with the German reason."""
    if art not in ("neu", "ersetzen", "streichen") or (art != "streichen" and not isinstance(zeile, str)) \
            or (art != "neu" and not isinstance(alt, str)):
        raise ValueError("Ein Vorschlag ist neu, ersetzen oder streichen, mit seiner Zeile.")
    for z in (zeile, alt):
        if z is not None and pruefen(z):
            raise ValueError(pruefen(z))
    if alt is not None and alt not in zeilen(text()):
        raise ValueError("Diese Zeile steht nicht im Wissen: „%s“" % alt)
    return {"art": art, "zeile": zeile if art != "streichen" else None, "alt": alt if art != "neu" else None,
            "box": bool(box), "quelle": str(quelle or "")[:100]}


def aufnehmen(st, v, kid, hermes):
    """v numbered, open and said on the card."""
    v = dict(v, n=st.d["naechste"], at=int(time.time()))
    st.d["naechste"] += 1
    st.d["offen"].append(v)
    hermes("comment", kid, "Vorschlag " + beschreiben(v) + "\nAntworte „ja %d“ oder „nein %d“." % (v["n"], v["n"]), "--author", AUTHOR)
    return v["n"]


def vorschlagen(art, zeile=None, alt=None, box=False, quelle="", hermes=hermes):
    """A proposal: checked, numbered, said on the card; its number. A worker that may not write the
    repository (laib#1402) posts it as a marked comment for dev's next pass instead: None."""
    v = gepruefter(art, zeile, alt, box, quelle)
    if not schreibt():
        try:
            kid = json.loads((DIR / "stand.json").read_text())["karte"]
        except (OSError, ValueError, KeyError):
            raise ValueError("Die Karte „Wissen“ gibt es noch nicht; die Werkstatt legt sie beim nächsten Durchgang an.")
        hermes("comment", kid, VORSCHLAG + json.dumps(v, ensure_ascii=False), "--author", AUTHOR)
        return None
    with Stand() as st:
        n = aufnehmen(st, v, karte(st, hermes), hermes)
        karte(st, hermes)   # the card's text with it
        return n


ENTSCHEIDUNG = re.compile(r"\b(ja|nein)\b[\s,:]*((?:alle\b)|(?:\d+(?:\s*(?:-|bis)\s*\d+)?(?:\s*(?:,|und)\s*\d+(?:\s*(?:-|bis)\s*\d+)?)*))?", re.I)


def lesen(nachricht, offen):
    """{number: True|False} the owner decided in one message; a bare ja/nein only with one open proposal."""
    nummern, out = [v["n"] for v in offen], {}
    for m in ENTSCHEIDUNG.finditer(nachricht):
        ja, was = m.group(1).lower() == "ja", (m.group(2) or "").lower()
        if was == "alle":
            gemeint = nummern
        elif was:
            gemeint = []
            for teil in re.split(r"\s*(?:,|und)\s*", was.strip()):
                r = re.match(r"(\d+)(?:\s*(?:-|bis)\s*(\d+))?$", teil)
                if r:
                    gemeint += range(int(r.group(1)), int(r.group(2) or r.group(1)) + 1)
        else:
            gemeint = nummern if len(nummern) == 1 else []
        out.update({n: ja for n in gemeint if n in nummern})
    return out


def entscheiden(hermes=hermes):
    """The card's new comments: a worker's proposal numbered (checked again), the owner's answers
    applied, one commit per accepted proposal. dev's alone (laib#1402)."""
    angenommen, verworfen, passt_nicht, aufgenommen = [], [], [], []
    with Stand() as st:
        kid = karte(st, hermes)
        comments = json.loads(hermes("show", kid, "--json")).get("comments") or []
        for c in comments[st.d["gelesen"]:]:
            body = c.get("body") or ""
            if body.startswith(VORSCHLAG) and c.get("author") != OWNER:   # a worker's, checked again here
                try:
                    w = json.loads(body[len(VORSCHLAG):])
                    aufgenommen.append(aufnehmen(st, gepruefter(w.get("art"), w.get("zeile"), w.get("alt"), w.get("box"), w.get("quelle")), kid, hermes))
                except (ValueError, AttributeError) as e:
                    hermes("comment", kid, "Vorschlag eines Arbeiters nicht aufgenommen: %s" % e, "--author", AUTHOR)
                continue
            if c.get("author") != OWNER:
                continue
            for n, ja in sorted(lesen(c.get("body") or "", st.d["offen"]).items()):
                v = next(v for v in st.d["offen"] if v["n"] == n)
                st.d["offen"].remove(v)
                if not ja:
                    verworfen.append(n)
                    continue
                neu = anwenden(text(), v)
                if neu is None:
                    passt_nicht.append(n)
                    continue
                (DIR / "WISSEN.md").write_text(neu)
                git("add", "WISSEN.md")
                git("commit", "-qm", "Wissen: Vorschlag %s\n\nJa des Besitzers auf der Karte %s: „%s“" % (beschreiben(v), kid, (c.get("body") or "")[:200]), check=False)
                angenommen.append(n)
        st.d["gelesen"] = len(comments)
        satz = "; ".join(s for s in (
            "übernommen: " + ", ".join(map(str, angenommen)) if angenommen else "",
            "verworfen: " + ", ".join(map(str, verworfen)) if verworfen else "",
            "passt nicht mehr zum Wissen und ist verworfen: " + ", ".join(map(str, passt_nicht)) if passt_nicht else "") if s)
        if satz:
            hermes("comment", kid, "Vorschläge " + satz + ".", "--author", AUTHOR)
        if satz or aufgenommen:
            karte(st, hermes)
    return {"angenommen": angenommen, "verworfen": verworfen, "passt_nicht": passt_nicht, "aufgenommen": aufgenommen}


def aus_claude(projects=Path.home() / ".claude" / "projects", hermes=hermes):
    """Claude's memory entries (one truth, laib#1347), once: each entry's description as one proposal,
    said in one comment. Claude's own memory is off in the Werkstatt (profile.d, the Claude lane)."""
    with Stand() as st:
        if st.d.get("claude"):
            return []
        neu, uebersprungen = [], 0
        for f in sorted(projects.glob("*/memory/*.md")):
            if f.name == "MEMORY.md":
                continue
            m = re.search(r"(?m)^description:\s*\"?(.+?)\"?\s*$", f.read_text(errors="replace"))
            zeile = m.group(1).strip() if m else ""
            if not zeile or pruefen(zeile) or zeile in zeilen(text()):
                uebersprungen += 1
                continue
            v = {"n": st.d["naechste"], "art": "neu", "zeile": zeile, "alt": None, "box": "project" in f.name,
                 "quelle": "Claudes Gedächtnis (%s)" % f.parent.parent.name.strip("-"), "at": int(time.time())}
            st.d["naechste"] += 1
            neu.append(v)
        st.d["offen"] += neu
        st.d["claude"] = True
        if neu:
            kid = karte(st, hermes)
            hermes("comment", kid, "Aus Claudes Gedächtnis, damit es nur noch ein Wissen gibt (%d Einträge%s):\n%s\n"
                   "Antworte „ja alle“, „ja 3, 5-9“ oder „nein 4“." % (len(neu), ", %d ohne Beschreibung oder mit Daten einer Person ausgelassen" % uebersprungen if uebersprungen else "",
                                                                    "\n".join(beschreiben(v) for v in neu)), "--author", AUTHOR)
        return [v["n"] for v in neu]


def gesagt(n):
    print("Vorschlag %d steht auf der Karte „Wissen“; der Besitzer entscheidet dort." % n if n else
          "Der Vorschlag steht auf der Karte „Wissen“; die Werkstatt nummeriert ihn in ein paar Minuten, dann entscheidet der Besitzer.")


def main(argv):
    a = argparse.ArgumentParser(prog="werkstatt-wissen")
    sub = a.add_subparsers(dest="cmd", required=True)
    sub.add_parser("text")
    p = sub.add_parser("vorschlagen")
    p.add_argument("zeile")
    p.add_argument("--statt")
    p.add_argument("--box", action="store_true", help="etwas über die Box, nicht über den Besitzer")
    p.add_argument("--karte", default="")
    p = sub.add_parser("streichen")
    p.add_argument("alt")
    p.add_argument("--karte", default="")
    for c in ("entscheiden", "karte", "aus-claude"):
        sub.add_parser(c)
    o = a.parse_args(argv)
    try:
        if o.cmd == "text":
            sys.stdout.write(text())
        elif o.cmd == "vorschlagen":
            gesagt(vorschlagen("ersetzen" if o.statt else "neu", o.zeile, o.statt, o.box, "aus Auftrag " + o.karte if o.karte else ""))
        elif o.cmd == "streichen":
            gesagt(vorschlagen("streichen", None, o.alt, False, "aus Auftrag " + o.karte if o.karte else ""))
        elif o.cmd == "entscheiden":
            print(json.dumps(entscheiden(), ensure_ascii=False))
        elif o.cmd == "karte":
            with Stand() as st:
                print(karte(st))
        else:
            print(json.dumps({"vorschlaege": aus_claude()}))
    except (ValueError, RuntimeError, OSError, subprocess.CalledProcessError) as e:
        print("werkstatt-wissen: %s" % e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

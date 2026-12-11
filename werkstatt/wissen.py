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
  werkstatt-wissen entscheiden           the owner's answers on that card applied, the next topic asked
  werkstatt-wissen karte                 the standing card „Wissen“ on the board, its text the knowledge
  werkstatt-wissen aus-claude            Claude's memory entries, once, raw, for the card's worker to order
  werkstatt-wissen roh                   those raw entries and the rules, for the worker
  werkstatt-wissen ordnen < datei.json   the worker's ordering: checked, handed to dev's pass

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

**Asked, not dumped** (owner 2026-12-06 on 55 raw lines in one comment: „das
ließt sich kein mensch durch“; he wants to be guided, the skill fuehre-mich).
One question open at a time: one proposal, or a group the worker marked as
safe together, with a progress line („3 von 25“) and chips in a last line
`wahl: [...]` (Homes shows them): „Übernehmen“, „Weglassen“, „Ändern …“ (he
writes the line in his own words), „Später weiter“ (the card keeps its
place until „weiter“). Each answer is said in one line before the next
question; at the end, what is now in WISSEN.md. A batch (Claude's memory) is
not asked raw: the card's own worker (the lane qwen on the household model,
the existing path) reads it with `roh`, merges, drops what is stale or names
the family, phrases each line as a short German sentence and hands its
ordering in with `ordnen`. That is judgement, so it is the worker's; the
script holds the shape: at most THEMEN topics of ZEILEN lines, every raw
entry used or dropped exactly once with a reason, no English line, no
person's data, checked by the worker's `ordnen` and again by dev's pass. The
ordering travels as an attachment that dev's pass takes off the card, never
as a comment the owner would read. dev's pass unblocks the card for the
worker, VERSUCHE times at most, then says so. A „Bearbeiten“ card changes
the knowledge the same way: `vorschlagen NEU --statt ALT`, `streichen ALT`.
"""
import argparse, fcntl, json, os, re, subprocess, sys, tempfile, time, urllib.request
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
ORDNUNG = "wissen-ordnung.json"   # the worker's ordering, an attachment until dev's pass took it
NEU = "Neu gelernt"               # the topic of a single proposal from a card
THEMEN, ZEILEN, LAENGE, VERSUCHE = 5, 5, 160, 3
# the chips of a question (the skill fuehre-mich: the recommended answer first, „Später weiter“ always)
EINE = ["Übernehmen", "Weglassen", "Ändern …", "Später weiter"]
STREICHEN = ["Ja, streichen", "Nein, behalten", "Später weiter"]
GRUPPE = ["Alle übernehmen", "Einzeln", "Keine", "Später weiter"]
AENDERN = ["Doch so übernehmen", "Später weiter"]
WEITER_WAHL = ["Weiter", "Später weiter"]   # paused: the open proposals still wait for him (two to five chips, the app)
# a line is English when these outweigh the German ones (the owner reads German, laib CLAUDE.md)
EN = frozenset("a no the and or is are be to of for with without not never before after when from that this it its only must "
               "should wants owner can do does don't on at by as into than them they which how each every first then".split())
DE = frozenset("der die das und oder ist sind nicht nie niemals mit ohne wenn vor nach nur ein eine einen den dem des zu zum "
               "zur im auf für sich er du dich dir wird werden immer kein keine erst dann als wie was auch bei von aus über "
               "jede jeder jedes alles".split())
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
    """stand.json under a lock: the open proposals, the next number, how many of the card's comments were read;
    the raw entries waiting for the worker (roh, roh_weg: what the floor dropped, versuche), the one question
    open (gefragt: its numbers, aendern while the owner rewords), pause („Später weiter“) and the round's counts."""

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
        for k, v in (("roh", []), ("roh_weg", {}), ("versuche", 0), ("gefragt", None), ("runde", {})):
            self.d.setdefault(k, v)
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


def koerper(t, d):
    body = t.split("\n## ", 1)
    wissen = "## " + body[1] if len(body) == 2 else t
    out = ("Das weiß die Werkstatt über dich und diese Box. Jeder Arbeiter liest es, bevor er eine Karte anfängt; "
           "geändert wird nur, was du hier bestätigst.\n\nFrag hier („Was weißt du über mich?“), sag, was nicht mehr "
           "stimmt („Streich das mit …“). Neues fragt die Werkstatt dich unten eins nach dem anderen: tipp die Antwort "
           "an oder schreib sie.\n\n" + wissen.strip())
    if d["roh"]:
        out += ("\n\n%d Einträge aus Claudes Gedächtnis warten darauf, dass ein Arbeiter sie zu wenigen Themen ordnet; "
                "dann fragt die Werkstatt dich hier eins nach dem anderen.\nFür den Arbeiter: „werkstatt-wissen roh“ zeigt sie "
                "und die Regeln, „werkstatt-wissen ordnen < datei.json“ gibt die Ordnung ab." % len(d["roh"]))
    if d["offen"]:
        n, t = len(d["offen"]), len({v.get("thema") or NEU for v in d["offen"]})
        out += "\n\nOffen: %d %s in %d %s; %s" % (
            n, "Vorschlag" if n == 1 else "Vorschläge", t, "Thema" if t == 1 else "Themen",
            "du hast „Später weiter“ gesagt, „weiter“ setzt fort." if d.get("pause") else "die Werkstatt fragt dich unten eins nach dem anderen.")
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
    standing card never ends), its text the knowledge and the open proposals. Its id.

    It stays blocked, so he can talk to it at any time; it asks him something exactly while the Werkstatt's
    newest line on it ends with chips (`wahl: [...]`), and only then Homes counts it as waiting for him
    (homes internal/warten, homes#489): fragen and melden keep that so."""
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
    body = koerper(text(), st.d)
    if task.get("body") != body:
        hermes("edit", task["id"], "--body", body)
    return task["id"]


# what someone who listens for the first time cannot follow (owner 2026-12-06, skill fuehre-mich): an issue or card
# number, a path or a file name, a code name; a line that needs one explains it in words instead
UNKLAR = re.compile(r"(?:^|[\s(])#\d+|\b[\w-]+#\d+|\bt_[0-9a-f]+\b|\b[\w.-]+/[\w.-]+/[\w./-]+|"
                    r"\b[\w-]+\.(?:py|go|md|json|ya?ml|sh|txt|kt)\b|\b[a-z]+_[a-z_]+\b|`")


def unklar(zeile):
    """The German reason when a line asked to the owner needs project knowledge to understand, else None."""
    m = UNKLAR.search(zeile)
    return m and ("Das versteht nicht jeder, der heute zum ersten Mal zuhört („%s“: eine Nummer, ein Pfad oder ein "
                  "Name aus dem Code); sag es in Alltagsworten." % m.group(0).strip())


def gepruefter(art, zeile, alt, box, quelle):
    """A proposal's fields, checked against the committed knowledge; ValueError with the German reason."""
    if art not in ("neu", "ersetzen", "streichen") or (art != "streichen" and not isinstance(zeile, str)) \
            or (art != "neu" and not isinstance(alt, str)):
        raise ValueError("Ein Vorschlag ist neu, ersetzen oder streichen, mit seiner Zeile.")
    for z in (zeile, alt):
        if z is not None and pruefen(z):
            raise ValueError(pruefen(z))
    if zeile is not None and unklar(zeile):
        raise ValueError(unklar(zeile))
    if alt is not None and alt not in zeilen(text()):
        raise ValueError("Diese Zeile steht nicht im Wissen: „%s“" % alt)
    return {"art": art, "zeile": zeile if art != "streichen" else None, "alt": alt if art != "neu" else None,
            "box": bool(box), "quelle": str(quelle or "")[:100]}


def aufnehmen(st, v, thema=NEU, zusammen=False):
    """v numbered and open under its topic; asked in its turn (fragen). zusammen: its topic may be asked as one group."""
    v = dict(v, n=st.d["naechste"], at=int(time.time()), thema=thema, zusammen=zusammen)
    st.d["naechste"] += 1
    st.d["runde"]["gesamt"] = st.d["runde"].get("gesamt", 0) + 1
    st.d["offen"].append(v)
    return v["n"]


def vorschlagen(art, zeile=None, alt=None, box=False, quelle="", hermes=hermes):
    """A proposal: checked, numbered, asked on the card in its turn; its number. A worker that may not write the
    repository (laib#1402) posts it as a marked comment for dev's next pass instead: None."""
    v = gepruefter(art, zeile, alt, box, quelle)
    if not schreibt():
        hermes("comment", worker_karte(), VORSCHLAG + json.dumps(v, ensure_ascii=False), "--author", AUTHOR)
        return None
    with Stand() as st:
        kid = karte(st, hermes)
        n = aufnehmen(st, v)
        fragen(st, kid, hermes)
        karte(st, hermes)   # the card's text with it
        return n


def worker_karte():
    try:
        return json.loads((DIR / "stand.json").read_text())["karte"]
    except (OSError, ValueError, KeyError):
        raise ValueError("Die Karte „Wissen“ gibt es noch nicht; die Werkstatt legt sie beim nächsten Durchgang an.")


def englisch(zeile):
    """Whether a line reads as English (laib CLAUDE.md: what the owner reads is German)."""
    w = [re.sub(r"'s$", "", x) for x in re.findall(r"[a-zäöüß']+", zeile.lower())]
    en, de = sum(x in EN for x in w), sum(x in DE for x in w) + bool(re.search(r"[äöüß]", zeile.lower()))
    return en > de


def gleich(z):
    return re.sub(r"\W+", " ", z.lower()).strip()


def roh_aufnehmen(st, eintraege):
    """A batch to be ordered by the card's worker: the floor first (a person's data, no text, a duplicate), deterministic."""
    bekannt = {gleich(z) for z in zeilen(text())} | {gleich(e["zeile"]) for e in st.d["roh"]}
    weg = st.d["roh_weg"]
    for e in eintraege:
        z = (e.get("zeile") or "").strip()
        grund = "ohne Text oder mit Daten einer Person" if not z or pruefen(z) else "doppelt" if gleich(z) in bekannt else None
        if grund:
            weg[grund] = weg.get(grund, 0) + 1
            continue
        bekannt.add(gleich(z))
        st.d["roh"].append({"r": max((x["r"] for x in st.d["roh"]), default=0) + 1, "zeile": z, "box": bool(e.get("box"))})
    st.d["versuche"], st.d["aufgegeben"] = 0, False


REGELN = """Ordne sie für den Besitzer, der sie auf dem Telefon liest:
- höchstens %d Themen (etwa „Wie du arbeitest“, „Freigaben und Ablauf“, „Code und Prüfungen“, „Die Box“), je höchstens %d Zeilen;
- jede Zeile ein kurzer deutscher Satz (höchstens %d Zeichen); Doppeltes und fast Gleiches wird eine Zeile, mit allen Nummern unter "aus";
- weglassen, mit einem kurzen Grund: was veraltet ist (eine spätere Entscheidung in derselben Liste, oder es steht schon in den Regeln der Werkstatt oder den ADRs), was nur eine alte Sitzung betraf, und alles, was ein Familienmitglied oder seine Daten nennt (ADR 0032, Grund „Daten der Familie“);
- jede Nummer genau einmal: in einer Zeile oder unter "weggelassen"; "box": true für etwas über die Box, nicht über den Besitzer;
- "zusammen": true an einem Thema, dessen Zeilen er ohne Bedenken auf einmal übernehmen kann (alle zu einer Sache, keine ändert eine Regel, die er selbst gesetzt hat); sonst fragt die Werkstatt jede Zeile einzeln.
Gib das ab mit: werkstatt-wissen ordnen < datei.json (es prüft und sagt, was nicht passt), dann beende den Lauf mit kanban_block.
{"themen": [{"titel": "Wie du arbeitest", "zusammen": false, "zeilen": [{"zeile": "Erst die Entscheidung, dann die Erklärung.", "aus": [12, 30], "box": false}]}],
 "weggelassen": [{"grund": "veraltet", "aus": [3, 6]}]}""" % (THEMEN, ZEILEN, LAENGE)


def roh_text(d):
    if not d["roh"]:
        return "Es warten keine rohen Einträge.\n"
    return "%d Einträge aus Claudes Gedächtnis, roh:\n%s\n\n%s\n" % (
        len(d["roh"]), "\n".join("%d: %s%s" % (e["r"], e["zeile"], " (Box)" if e["box"] else "") for e in d["roh"]), REGELN)


def ordnung_pruefen(o, roh):
    """The worker's ordering checked against the raw entries: ([(topic, [{zeile, box}], zusammen)], {reason: count}); ValueError
    with the German reason the worker reads."""
    if not isinstance(o, dict) or not isinstance(o.get("themen"), list) or not isinstance(o.get("weggelassen", []), list):
        raise ValueError('Die Ordnung ist ein JSON-Objekt {"themen": [...], "weggelassen": [...]}.')
    if not 1 <= len(o["themen"]) <= THEMEN:
        raise ValueError("Es sind %d Themen; erlaubt sind 1 bis %d." % (len(o["themen"]), THEMEN))
    ids, gesehen, themen, weg = {e["r"] for e in roh}, [], [], {}

    def nummern(x):
        if not isinstance(x, list) or not x or not all(isinstance(n, int) and not isinstance(n, bool) for n in x):
            raise ValueError("„aus“ ist eine Liste von Nummern der rohen Einträge.")
        gesehen.extend(x)

    def satz(z, was, laenge):
        if not isinstance(z, str) or not z.strip() or len(z) > laenge or "\n" in z:
            raise ValueError("%s ist eine Zeile, höchstens %d Zeichen: „%s“" % (was, laenge, str(z)[:80]))
        if pruefen(z) or englisch(z) or unklar(z):
            raise ValueError(pruefen(z) or ("Das ist nicht deutsch: „%s“" % z[:80] if englisch(z) else unklar(z)))
        return z.strip()
    for t in o["themen"]:
        t = t if isinstance(t, dict) else {}
        titel, zs = satz(t.get("titel"), "Ein Titel", 40), t.get("zeilen")
        if not isinstance(zs, list) or not 1 <= len(zs) <= ZEILEN:
            raise ValueError("Das Thema „%s“ hat 1 bis %d Zeilen." % (titel, ZEILEN))
        if titel in (x[0] for x in themen):
            raise ValueError("Das Thema „%s“ steht zweimal da." % titel)
        out = []
        for z in zs:
            z = z if isinstance(z, dict) else {}
            out.append({"zeile": satz(z.get("zeile"), "Eine Zeile", LAENGE), "box": bool(z.get("box"))})
            nummern(z.get("aus"))
        themen.append((titel, out, bool(t.get("zusammen"))))
    for w in o.get("weggelassen") or []:
        w = w if isinstance(w, dict) else {}
        grund = satz(w.get("grund"), "Ein Grund", 60)
        nummern(w.get("aus"))
        weg[grund] = weg.get(grund, 0) + len(w["aus"])
    for name, ns in (("zweimal", {n for n in gesehen if gesehen.count(n) > 1}), ("nirgends", ids - set(gesehen)),
                     ("ohne rohen Eintrag", set(gesehen) - ids)):
        if ns:
            raise ValueError("Diese Nummern stehen %s: %s. Jede Nummer steht genau einmal, in einer Zeile oder unter "
                             "„weggelassen“." % (name, ", ".join(map(str, sorted(ns)))))
    return themen, weg


def uebernehmen(st, themen, weg):
    """The ordering: its lines numbered and open by topic, the raw entries gone, one line on what was dropped and why."""
    if not st.d["offen"]:
        st.d["naechste"] = 1   # a new round: the owner's numbers start at 1 again
    anzahl = len(st.d["roh"]) + sum(st.d["roh_weg"].values())
    for grund, n in st.d["roh_weg"].items():
        weg[grund] = weg.get(grund, 0) + n
    for titel, zs, zusammen in themen:
        for z in zs:
            aufnehmen(st, {"art": "neu", "zeile": z["zeile"], "alt": None, "box": z["box"], "quelle": ""}, titel, zusammen)
    st.d["vorspann"] = "Aus Claudes Gedächtnis: %d Einträge, zusammengefasst zu %d Zeilen in %d Themen%s. " \
        "Was du übernimmst, liest jeder Arbeiter vor jedem Auftrag; was du weglässt, vergisst die Werkstatt." % (
        anzahl, sum(len(t[1]) for t in themen), len(themen),
        "; %d weggelassen (%s)" % (sum(weg.values()), ", ".join("%d %s" % (n, g) for g, n in sorted(weg.items(), key=lambda x: -x[1])))
        if weg else "")
    st.d["roh"], st.d["roh_weg"], st.d["versuche"] = [], {}, 0


def ordnen(o, hermes=hermes):
    """The worker's ordering: checked here (the worker reads the reason), then an attachment on the card for dev's
    pass (laib#1402: a worker never writes the repository); dev itself takes it at once."""
    try:
        d = json.loads((DIR / "stand.json").read_text())
    except (OSError, ValueError):
        d = {}
    ordnung_pruefen(o, d.get("roh") or [])
    if not d.get("roh"):
        raise ValueError("Es warten keine rohen Einträge.")
    if schreibt():
        with Stand() as st:
            kid = karte(st, hermes)
            uebernehmen(st, *ordnung_pruefen(o, st.d["roh"]))
            fragen(st, kid, hermes)
            karte(st, hermes)
        return "Die Ordnung ist übernommen; die erste Frage steht auf der Karte „Wissen“."
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / ORDNUNG
        f.write_text(json.dumps(o, ensure_ascii=False))
        hermes("attach", worker_karte(), str(f), "--name", ORDNUNG, "--author", AUTHOR)
    return ("Die Ordnung passt und liegt an der Karte; die Werkstatt fragt den Besitzer in ein paar Minuten eins nach "
            "dem anderen. Beende den Lauf jetzt mit kanban_block.")


def abholen(st, kid, hermes):
    """The worker's ordering from the card's attachments, checked again and taken off the card."""
    try:
        atts = json.loads(hermes("attachments", kid, "--json") or "[]")
    except (RuntimeError, ValueError):
        return
    for a in atts if isinstance(atts, list) else []:
        if not str(a.get("filename") or "").startswith(ORDNUNG.split(".")[0]):
            continue
        try:
            f = Path(str(a.get("stored_path"))).resolve()
            if Path(BRETT).resolve() not in f.parents or not f.is_file() or f.stat().st_size > 262144:
                raise ValueError("die Datei liegt nicht im Auftragsbrett")   # a forged path never reads dev's files
            if st.d["roh"]:
                uebernehmen(st, *ordnung_pruefen(json.loads(f.read_text()), st.d["roh"]))
        except (OSError, ValueError) as e:
            melden(st, kid, hermes, "Die Ordnung eines Arbeiters passt nicht und ist verworfen: %s" % e)
        hermes("attach-rm", str(a.get("id")))


def anstossen(st, task, kid, hermes):
    """Raw entries wait and the card's worker is not at them: the card back to work, VERSUCHE times, then said once."""
    if not st.d["roh"] or task.get("status") != "blocked":
        return
    if st.d["versuche"] < VERSUCHE:
        hermes("unblock", kid)
        st.d["versuche"] += 1
    elif not st.d.get("aufgegeben"):
        st.d["aufgegeben"] = True
        melden(st, kid, hermes, "Ein Arbeiter hat die %d Einträge aus Claudes Gedächtnis %d-mal nicht zu Themen geordnet; "
               "sie warten. Schreib „ordnen“, dann versucht er es noch einmal." % (len(st.d["roh"]), VERSUCHE))


def umordnen(st, kid, hermes):
    """Open proposals from before the topics: Claude's raw entries go to the worker to be ordered, the rest to NEU."""
    alt = [v for v in st.d["offen"] if "thema" not in v]
    if not alt:
        return
    roh = [v for v in alt if v["art"] == "neu" and str(v.get("quelle") or "").startswith("Claudes Gedächtnis")]
    for v in alt:
        v["thema"] = NEU
    st.d["offen"] = [v for v in st.d["offen"] if v not in roh]
    st.d["runde"]["gesamt"] = st.d["runde"].get("gesamt", 0) + len(alt) - len(roh)
    if roh:
        roh_aufnehmen(st, roh)
        hermes("comment", kid, "Die %d Einträge aus Claudes Gedächtnis waren zu viele auf einmal und ihre Nummern gelten "
               "nicht mehr. Ein Arbeiter fasst sie jetzt zu wenigen Themen zusammen; dann frage ich dich eins nach dem anderen."
               % len(roh), "--author", AUTHOR)


def naechste(offen):
    """The next question's proposals: the first open one, or its topic's group when the worker marked it safe together."""
    if not offen:
        return []
    vs = [v for v in offen if v.get("thema") == offen[0].get("thema") and v.get("zusammen") and not v.get("einzeln")]
    return vs[:ZEILEN] if len(vs) > 1 and vs[0] is offen[0] else offen[:1]


def kurz(z, n=70):
    return z if len(z) <= n else z[:n - 1].rstrip() + "…"


def wahl(ws):
    return "wahl: " + json.dumps(ws, ensure_ascii=False)


def frage(st, vs):
    """One question (skill fuehre-mich): where we are and the topic, the question in one sentence, its chips."""
    r, v = st.d["runde"], vs[0]
    k = r.get("entschieden", 0) + 1
    wo = "%s von %d · %s%s" % ("%d" % k if len(vs) == 1 else "%d–%d" % (k, k + len(vs) - 1), r.get("gesamt", len(vs)),
                               v.get("thema") or NEU, " (aus einem Auftrag)" if v.get("quelle") and len(vs) == 1 else "")
    if len(vs) > 1:
        return [wo, "Diese %d zu „%s“ gehören zusammen: soll sich jeder Arbeiter alle merken?" % (len(vs), v["thema"])] + \
            ["– " + x["zeile"] for x in vs] + [wahl(GRUPPE)]
    if v["art"] == "streichen":
        return [wo, "Soll jeder Arbeiter das vergessen: „%s“?" % v["alt"], wahl(STREICHEN)]
    if v["art"] == "ersetzen":
        return [wo, "Soll sich jeder Arbeiter künftig „%s“ merken statt „%s“?" % (v["zeile"], kurz(v["alt"])), wahl(EINE)]
    return [wo, "Soll sich jeder Arbeiter das merken: „%s“?" % v["zeile"], wahl(EINE)]


def schluss(t, r):
    """The end of a round, in at most three lines: what is in WISSEN.md now."""
    ueber, _, box = t.partition(ABSCHNITTE[True])
    n, b = len(zeilen(t)), len(zeilen(box))
    return "Fertig, es ist nichts mehr offen. Im Wissen stehen jetzt %d Zeilen: %d über dich, %d über die Box.\n" \
           "In dieser Runde: %d übernommen, %d weggelassen." % (n, n - b, b, r.get("dazu", 0), r.get("weg", 0))


def fragen(st, kid, hermes, vorweg="", wieder=False):
    """The one open question on the card (skill fuehre-mich): the next once the last is answered; wieder: the open one
    again (after „weiter“ or a part of a group answered). vorweg: the line saying what the last answer changed, said
    above the question, so the newest line still asks (karte)."""
    offen = {v["n"] for v in st.d["offen"]}
    g = st.d["gefragt"] or {}
    rest = [n for n in g.get("nummern", []) if n in offen]
    sagen = [vorweg] if vorweg else []
    if st.d.get("pause"):
        if sagen:
            hermes("comment", kid, "\n".join(sagen + [wahl(WEITER_WAHL)]), "--author", AUTHOR)
        return
    if rest and not wieder and not sagen:
        return
    if not offen:
        if g:
            sagen.append(schluss(text(), st.d["runde"]))
        if sagen:
            hermes("comment", kid, "\n".join(sagen), "--author", AUTHOR)
        st.d["gefragt"], st.d["runde"] = None, {}
        return
    vs = [v for v in st.d["offen"] if v["n"] in rest] if rest else naechste(st.d["offen"])
    st.d["gefragt"] = {"nummern": [v["n"] for v in vs]}
    kopf = sagen + [x for x in (st.d.pop("vorspann", None),) if x]
    hermes("comment", kid, "\n".join(kopf + frage(st, vs)), "--author", AUTHOR)


ENTSCHEIDUNG = re.compile(r"\b(ja|nein)\b[\s,:]*((?:alle\b)|(?:\d+(?:\s*(?:-|bis)\s*\d+)?(?:\s*(?:,|und)\s*\d+(?:\s*(?:-|bis)\s*\d+)?)*))?", re.I)
UEBERNEHMEN = re.compile(r"^\s*(?:alle\s+|doch\s+so\s+)?übernehmen\s*[.!]?\s*$", re.I)
WEGLASSEN = re.compile(r"^\s*(?:keine(?:\s+(?:davon|übernehmen))?|weglassen)\s*[.!]?\s*$", re.I)
EINZELN = re.compile(r"^\s*einzeln\s*[.!]?\s*$", re.I)
AENDERN_WORT = re.compile(r"^\s*ändern\b\s*…?\s*$", re.I)
SPAETER = re.compile(r"^\s*später(?:\s+weiter)?\s*[.!]?\s*$", re.I)
WEITER = re.compile(r"^\s*weiter\s*[.!]?\s*$", re.I)


def lesen(nachricht, offen, aktuell=()):
    """{number: True|False} the owner decided in one message. A chip („Übernehmen“, „Alle übernehmen“, „Weglassen“,
    „Keine“), a bare ja/nein and „ja alle“ mean the question open (aktuell); with none open, „ja alle“ is every
    open proposal and a bare ja/nein only the one open proposal; „ja 3, nein 4“ the numbers."""
    nummern = [v["n"] for v in offen]
    aktuell = [n for n in aktuell if n in nummern]
    if WEGLASSEN.match(nachricht):
        return {n: False for n in aktuell}
    if UEBERNEHMEN.match(nachricht):
        return {n: True for n in aktuell}
    out = {}
    for m in ENTSCHEIDUNG.finditer(nachricht):
        ja, was = m.group(1).lower() == "ja", (m.group(2) or "").lower()
        if was == "alle":
            gemeint = aktuell or nummern
        elif was:
            gemeint = []
            for teil in re.split(r"\s*(?:,|und)\s*", was.strip()):
                r = re.match(r"(\d+)(?:\s*(?:-|bis)\s*(\d+))?$", teil)
                if r:
                    gemeint += range(int(r.group(1)), int(r.group(2) or r.group(1)) + 1)
        else:
            gemeint = aktuell or (nummern if len(nummern) == 1 else [])
        out.update({n: ja for n in gemeint if n in nummern})
    return out


def gesagt_was(st, angenommen, verworfen, passt_nicht, eigen):
    """What the answers changed, in one line."""
    if eigen:
        return "Übernommen in deinen Worten: „%s“." % kurz(eigen)
    if len(angenommen) == 1 and not verworfen and not passt_nicht:
        v = st.d["zuletzt"]
        return "Übernommen: „%s“." % kurz(v["zeile"] or v["alt"])
    return "; ".join(s for s in (
        "Übernommen: %d %s" % (len(angenommen), "Zeile" if len(angenommen) == 1 else "Zeilen") if angenommen else "",
        ("weggelassen: %d" % len(verworfen) if len(verworfen) > 1 or angenommen else "Weggelassen") if verworfen else "",
        "passt nicht mehr zum Wissen: %d" % len(passt_nicht) if passt_nicht else "") if s) + "."


def steuern(st, body, kid, hermes):
    """The owner's word that moves the questioning, not a decision: „Später weiter“, „weiter“, „Einzeln“, „Ändern …“.
    True when it was one (wieder: ask the open question again)."""
    g = st.d["gefragt"] or {}
    if SPAETER.match(body):
        st.d["pause"] = True
        hermes("comment", kid, "Gut, ich warte hier. Tipp „Weiter“ an, dann geht es an derselben Stelle weiter.\n" + wahl(WEITER_WAHL),
               "--author", AUTHOR)
        return True
    st.d["pause"] = False
    if WEITER.match(body):
        st.d["wieder"] = True
        return True
    if EINZELN.match(body) and len(g.get("nummern", [])) > 1:
        for v in st.d["offen"]:
            v["einzeln"] = v.get("einzeln") or v["n"] in g["nummern"]
        st.d["gefragt"], st.d["wieder"] = None, False
        return True
    if AENDERN_WORT.match(body) and len(g.get("nummern", [])) == 1:
        g["aendern"] = True
        hermes("comment", kid, "Wie soll die Zeile heißen? Schreib sie einfach hin.\n" + wahl(AENDERN), "--author", AUTHOR)
        return True
    return False


def melden(st, kid, hermes, zeile):
    """A line that asks nothing. While a question is open it is asked again below it (while he paused, the line
    carries „Weiter“), so the Werkstatt's newest line on the card still asks him (karte)."""
    if st.d.get("pause") and st.d["offen"]:
        zeile += "\n" + wahl(WEITER_WAHL)
    elif st.d["gefragt"]:
        st.d["wieder"] = True
    hermes("comment", kid, zeile, "--author", AUTHOR)


def entscheiden(hermes=hermes):
    """The card's new comments: a worker's proposal numbered (checked again), the worker's ordering taken, the owner's
    answers applied, one commit per accepted proposal, then the next question. dev's alone (laib#1402)."""
    angenommen, verworfen, passt_nicht, aufgenommen, eigen = [], [], [], [], ""
    with Stand() as st:
        st.d["wieder"] = False
        kid = karte(st, hermes)
        umordnen(st, kid, hermes)
        abholen(st, kid, hermes)
        show = json.loads(hermes("show", kid, "--json"))
        comments = show.get("comments") or []
        for c in comments[st.d["gelesen"]:]:
            body = (c.get("body") or "").strip()
            if body.startswith(VORSCHLAG) and c.get("author") != OWNER:   # a worker's, checked again here
                try:
                    w = json.loads(body[len(VORSCHLAG):])
                    aufgenommen.append(aufnehmen(st, gepruefter(w.get("art"), w.get("zeile"), w.get("alt"), w.get("box"), w.get("quelle"))))
                except (ValueError, AttributeError) as e:
                    melden(st, kid, hermes, "Vorschlag eines Arbeiters nicht aufgenommen: %s" % e)
                continue
            if c.get("author") != OWNER or steuern(st, body, kid, hermes):
                continue
            if st.d["roh"] and re.search(r"\bordnen\b", body, re.I):
                st.d["versuche"], st.d["aufgegeben"] = 0, False
            g = st.d["gefragt"] or {}
            aktuell = g.get("nummern", [])
            entschieden = lesen(body, st.d["offen"], aktuell)
            if g.get("aendern") and not entschieden and not body.endswith("?"):   # his own words for the line (a question is for the worker)
                grund = pruefen(body)
                if grund:
                    hermes("comment", kid, grund + " Schreib die Zeile noch einmal.\n" + wahl(AENDERN), "--author", AUTHOR)
                    continue
                v = next(v for v in st.d["offen"] if v["n"] == aktuell[0])
                v["zeile"], v["art"], eigen = body, "neu" if v["art"] == "neu" else "ersetzen", body
                entschieden = {v["n"]: True}
            for n, ja in sorted(entschieden.items()):
                v = next(v for v in st.d["offen"] if v["n"] == n)
                st.d["offen"].remove(v)
                st.d["runde"]["entschieden"] = st.d["runde"].get("entschieden", 0) + 1
                if not ja:
                    verworfen.append(n)
                    st.d["runde"]["weg"] = st.d["runde"].get("weg", 0) + 1
                    continue
                neu = anwenden(text(), v)
                if neu is None:
                    passt_nicht.append(n)
                    continue
                (DIR / "WISSEN.md").write_text(neu)
                git("add", "WISSEN.md")
                git("commit", "-qm", "Wissen: Vorschlag %s\n\nJa des Besitzers auf der Karte %s: „%s“" % (beschreiben(v), kid, body[:200]), check=False)
                angenommen.append(n)
                st.d["zuletzt"] = v
                st.d["runde"]["dazu"] = st.d["runde"].get("dazu", 0) + 1
            if entschieden and any(n in aktuell for n in entschieden):
                st.d["wieder"] = True
        st.d["gelesen"] = len(comments)
        satz = gesagt_was(st, angenommen, verworfen, passt_nicht, eigen) if angenommen or verworfen or passt_nicht else ""
        anstossen(st, show.get("task") or {}, kid, hermes)
        fragen(st, kid, hermes, vorweg=satz, wieder=st.d.pop("wieder", False))
        st.d.pop("zuletzt", None)
        karte(st, hermes)
    return {"angenommen": angenommen, "verworfen": verworfen, "passt_nicht": passt_nicht, "aufgenommen": aufgenommen}


def aus_claude(projects=Path.home() / ".claude" / "projects", hermes=hermes):
    """Claude's memory entries (one truth, laib#1347), once: each entry's description, raw, for the card's worker
    to order into topics (never said raw on the card). Claude's own memory is off in the Werkstatt."""
    with Stand() as st:
        if st.d.get("claude"):
            return []
        eintraege = []
        for f in sorted(projects.glob("*/memory/*.md")):
            if f.name == "MEMORY.md":
                continue
            m = re.search(r"(?m)^description:\s*\"?(.+?)\"?\s*$", f.read_text(errors="replace"))
            eintraege.append({"zeile": m.group(1).strip() if m else "", "box": "project" in f.name})
        vorher = len(st.d["roh"])
        roh_aufnehmen(st, eintraege)
        st.d["claude"] = True
        neu = [e["r"] for e in st.d["roh"][vorher:]]
        if neu:
            kid = karte(st, hermes)
            hermes("comment", kid, "Aus Claudes Gedächtnis kommen %d Einträge. Ein Arbeiter fasst sie zu wenigen Themen "
                   "zusammen; dann frage ich dich hier eins nach dem anderen." % len(eintraege), "--author", AUTHOR)
        return neu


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
    for c in ("entscheiden", "karte", "aus-claude", "roh", "ordnen"):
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
        elif o.cmd == "roh":
            try:
                sys.stdout.write(roh_text(json.loads((DIR / "stand.json").read_text())))
            except (OSError, ValueError):
                sys.stdout.write("Es warten keine rohen Einträge.\n")
        elif o.cmd == "ordnen":
            try:
                o = json.loads(sys.stdin.read())
            except ValueError as e:
                raise ValueError("Das ist kein JSON: %s" % e)
            print(ordnen(o))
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

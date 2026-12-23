"""werkstatt modelltest --modus agent: each task is a real card on the Auftragsbrett,
worked by the real lane (owner 2026-12-05: „Da wir agentisch arbeiten, sollte es den
Modellen erlaubt sein zu testen und nachzubessern.“ and „Wir können es über die
fertigen Methoden laufen lassen.“).

The finished path, end to end: the card goes on the board `haus` in
/auftragsbrett with the Werkstatt's own `hermes kanban` (as werkstatt-brett
does; no Laib door), straight to `ready` (no Besprechung), bound to the
model under test (the card's model field) and assigned to its lane: `qwen`
for llama's models, whose worker werkstatt-brett-arbeiter takes and waits
for the GPU lease itself, or `claude` (werkstatt-claudelane) for a
reference run: `claude` with Claude Code's default, `claude-sonnet` or
`claude-opus` with that model (the card's model field, the lane's
`--model`; owner 2026-12-06). The Werkstatt's gateway dispatches it like any card: one at
a time per lane, the lane's profile, its turns, its window. So the test
measures exactly what a card gets, and the board, the lease and the lanes
with it.

The test puts one card on the board at a time, titled „Modelltest: …“ and
created by `modelltest`, waits for it to end, scores what the card left in
its folder (a throwaway folder under the test's results, with the task's
public check `pruefe.py`; the scoring cases are not in it), and archives
the card, so the owner's Aufträge show at most one of them. A card that
ended without its result file in the folder scores 0 with the reason (where
the file went instead, if it is anywhere below), never „offen“.

The A/B of a skill (`--skill <name>` / `--ohne-skill <name>`) and the
thinking level (`--denken <stufe>`): a skill to load is Hermes' own card
field (`--skill`, preloaded into the worker), `--skill nach-art` the
table of the real orders (brett_skills.py) in the frame; a skill taken away and the
thinking are the card's frame, `<folder>.rahmen.json` beside the folder,
which werkstatt-brett-arbeiter renders into the lane's config for that one
worker (Hermes' skills.disabled; chat_template_kwargs.enable_thinking and
llama's reasoning_budget_tokens). On the Claude lane the frame names only
the level as Claude Code's `--effort` (`aufwand`), which claudelane.py reads.

What a run of the lane does not give, the test reads where the lane keeps
it, in the run's metadata: for the qwen worker the facts of its session
(model calls, tool calls, tokens, the model that answered), which
werkstatt-brett-arbeiter sums up as arbeiter from Hermes' state.db at the
card's end (sitzung.py: dev cannot open that file since #1407); the Claude
lane's `kontext`, its `verbrauch` (tokens, thinking, turns) and the `aufwand`
it ran with. Without them the card is still scored, the facts
„unknown“. The lane is not a sandbox:
its worker runs as arbeiter (the Claude lane's container: as that container's
dev, who holds no other hand), like every card. What it left is read here as
data only, never through a link it put in the folder (`lesen`), and scored in
the sandbox (pruefen.py, sandkasten.py), never run as dev. A worker that looked at the
test's own files (the suites, the checks, earlier results) is flagged
(`blick_in_loesung`) and the card does not count.
"""
import glob, hashlib, json, os, re, shutil, stat, subprocess, time
from pathlib import Path

import sitzung

HERE = Path(__file__).resolve().parent
HERMES = os.environ.get("WERKSTATT_MODELLTEST_HERMES") or shutil.which("hermes") or "/usr/local/bin/hermes"
PREFIX = "Modelltest: "
AUTOR = "modelltest"
CLAUDE = "claude"                                                                 # the reference lane, no llama model
CLAUDE_MODELLE = (CLAUDE, "claude-sonnet", "claude-opus")                         # its models (claudelane.py MODELLE)


ROUTE = "route:"                                                                  # a ladder through the routing (laib ADR 0040)


ROUTE_STANDARD = "bonsai-27b>qwen4-q4@hoch"                                       # `route:` alone: the fast model, then the
                                                                                  # strong one thinking (owner 2026-12-08: 6/6)


def route_teile(modell: str) -> list[tuple[str, str | None]] | None:
    """`route:bonsai-27b>qwen4-q4@hoch` as its tiers, lowest first, each with its own thinking level (None: the
    run's); `route:` alone is ROUTE_STANDARD; None for a plain model"""
    if modell in ("route", ROUTE.rstrip(":")) or modell.strip() == ROUTE:
        modell = ROUTE + ROUTE_STANDARD
    if not modell.startswith(ROUTE):
        return None
    out: list[tuple[str, str | None]] = []
    for t in modell[len(ROUTE):].split(">"):
        name, _, stufe = t.strip().partition("@")
        if name.strip() and name.strip() not in [n for n, _ in out]:
            out.append((name.strip(), stufe.strip() or None))
    return out


def route_von(modell: str) -> list[str] | None:
    """the route's models, lowest first; None for a plain model"""
    t = route_teile(modell)
    return None if t is None else [n for n, _ in t]


def claude(modell: str) -> bool:
    """worked by the Claude lane: no llama model, no lease"""
    return modell in CLAUDE_MODELLE
MIN_FENSTER = 64000                                                               # Hermes' worker refuses a smaller window

# where each kind of task leaves its result, and which public check it gets
ABLAGE = {"code": ("loesung.py", "code"), "zahl": ("antwort.md", "zahl"), "scan": ("antwort.json", "json"),
          "json": ("antwort.json", "json"), "termine": ("antwort.json", "json"), "units": ("", "units"),
          "sql": ("abfrage.sql", "sql"), "fakten": ("antwort.md", "text"), "rubrik": ("antwort.md", "text"),
          "menschen": ("antwort.md", "text"),
          "spiel": ("spiel.html", "spiel"), "seite": ("seite.html", "seite")}
NACH_ART = "nach-art"   # --skill nach-art: each card gets the skills the table gives a real order (brett_skills.py)


def zahl_env(name: str, standard: float) -> float:
    return float(os.environ.get(name) or standard)


def grenzen() -> dict:
    """read at call time (the tests set them)"""
    return {"zeit_s": int(zahl_env("WERKSTATT_MODELLTEST_ZEIT", 20 * 60)),        # a card's work (Hermes' max-runtime …)
            "laden_s": int(zahl_env("WERKSTATT_MODELLTEST_LADEN", 15 * 60)),      # … plus the lease and loading the model
            "warten_s": int(zahl_env("WERKSTATT_MODELLTEST_WARTEN", 3 * 3600)),   # how long a card may wait for its lane
            "takt_s": zahl_env("WERKSTATT_MODELLTEST_TAKT", 10),
            "schnell_s": int(zahl_env("WERKSTATT_MODELLTEST_SCHNELL", 60)),
            "auszug_s": zahl_env("WERKSTATT_MODELLTEST_AUSZUG", 90)}  # the worker's wrapper sums up its session after it  # a block this fast is the lane, not the model


def brett_ort() -> tuple[str, str]:
    return os.environ.get("HERMES_KANBAN_HOME") or "/auftragsbrett", os.environ.get("HERMES_KANBAN_BOARD") or "haus"


def karten_ordner() -> Path:
    """where a run's cards work: on the board (#1402), which both lanes mount and the group brett
    writes; not in dev's /workspace, which no worker may write"""
    return Path(brett_ort()[0]) / "modelltest"


def harness(modell: str) -> str:
    try:
        v = subprocess.run([HERMES, "--version"], capture_output=True, text=True, timeout=60).stdout.strip().splitlines()[0]
    except (OSError, IndexError, subprocess.TimeoutExpired):
        v = "Hermes ?"
    lane = f"werkstatt-claudelane (Claude Code, {modell})" if claude(modell) else "Profil qwen, werkstatt-brett-arbeiter"
    home, board = brett_ort()
    return f"Auftragsbrett {home} ({board}), {v}; Spur {lane}; je Aufgabe eine Karte"


class Brett:
    """the board through the Werkstatt's own hermes CLI; skill {"name", "wie": "geladen"|"aus"}, denken (None:
    the lane's) with its budget in tokens (llama's lane), and aufwand (the Claude lane's --effort) are the
    run's frame"""

    bei_karte = None                            # told each new card's id (the page links it, modelltest.stand)

    def __init__(self, ordner: Path, modell: str, skill: dict | None = None, denken: bool | None = None,
                 budget: int | None = None, aufwand: str | None = None, web: bool = False, route: list[str] | None = None,
                 stufen: dict | None = None, kalibrieren: bool = True, zusatz: str = ""):
        self.ordner, self.modell, self.skill, self.denken = ordner, modell, skill, denken
        self.kalibrieren = kalibrieren          # the self-assessment at the card's end (laib#1509); a ladder's rework has none
        self.zusatz = zusatz                    # said after the model in the card's title (a ladder's step)
        self.route = route                      # the ladder the arbeiter hands the card up (laib ADR 0040); modell is its first
        self.stufen = stufen or {}              # a tier's own thinking {model: {denken, budget}} (route:a>b@hoch)
        self.budget, self.aufwand, self.web = budget, aufwand, web
        self.spur = CLAUDE if claude(modell) else "qwen"
        home, self.board = brett_ort()
        if not (Path(home) / "kanban" / "boards" / self.board / "board.json").exists():
            raise RuntimeError(f"Kein Auftragsbrett {self.board} in {home} (werkstatt-brett einrichten legt es an).")
        self.env = dict(os.environ, HERMES_KANBAN_HOME=home, HERMES_KANBAN_BOARD=self.board)
        self.env.pop("MODEL_KEY", None)
        self.offen: str | None = None           # the card on the board now (archived at the end, whatever happens)
        self.kaputt = ""                        # a sentence once the board does not take cards: the rest are errors
        self.abbruch = ""                       # a sentence once the lane cannot work at all: the run stops
        self.schnell: list[str] = []            # the first cards' blocks within seconds (what the lane said)
        self.gelaufen = 0

    def hermes(self, args: list[str], check=True, timeout=120) -> str:
        alt = os.umask(0o002)                   # the board's files stay the group's (werkstatt-brett)
        try:
            p = subprocess.run([HERMES, "kanban", "--board", self.board, *args], env=self.env, capture_output=True, text=True,
                               timeout=timeout)
        finally:
            os.umask(alt)
        if check and p.returncode != 0:
            raise RuntimeError(f"hermes kanban {args[0]}: {(p.stderr or p.stdout).strip()[-300:]}")
        return p.stdout

    def karte(self, kid: str) -> dict:
        try:
            return json.loads(self.hermes(["show", kid, "--json"]))
        except (RuntimeError, ValueError, subprocess.TimeoutExpired):
            return {}

    def anlegen(self, titel: str, text: str, ws: Path, zeit_s: int | None = None) -> str:
        """zeit_s: the task's own work time (the suite spiele's games), else the run's"""
        g = grenzen()
        args = ["create", PREFIX + titel, "--body", text, "--assignee", self.spur, "--workspace", f"dir:{ws}",
                "--max-retries", "1", "--max-runtime", str((zeit_s or g["zeit_s"]) + g["laden_s"]), "--created-by", AUTOR,
                "--priority", "-1"]
        if self.modell != CLAUDE and not self.route:   # claude: the lane's default, no model on the card; a route:
            args += ["--model", self.modell]           # none either, the arbeiter places it by its kind (ADR 0040 §1)
        if self.skill and self.skill["wie"] == "geladen" and self.skill["name"] != NACH_ART:   # Hermes preloads it into the worker (--skills)
            args += ["--skill", self.skill["name"]]
        self.offen = json.loads(self.hermes(args + ["--json"]))["id"]
        if self.bei_karte:
            self.bei_karte(self.offen)
        return self.offen

    def rahmen(self) -> dict:
        """what the arbeiter renders for this card's worker (werkstatt-brett rahmen_lesen), or the Claude lane
        reads (claudelane.py rahmen: aufwand and web). The web is always named (laib#1400): both lanes take a
        model test's card without it as web off, so it is said either way"""
        # every card ends with the model's self-assessment, on both lanes (laib#1509): how sure, would it hand
        # the card on, why; on a route the fast model's, with its folder kept (ADR 0040 §6)
        r: dict = {"web": self.web, "kalibrieren": self.kalibrieren}
        if self.route:   # the arbeiter routes and escalates this card along it, while the setting is off too
            r["route"] = self.route
            if self.stufen:
                r["stufen"] = self.stufen
        if self.skill and self.skill["name"] == NACH_ART:
            r["skills_nach_art"] = True
        if self.skill and self.skill["wie"] == "aus":
            r["ohne_skills"] = [self.skill["name"]]
        if self.denken is not None:
            r["denken"] = self.denken
            if self.denken and self.budget is not None and self.budget > 0:
                r["budget"] = self.budget
        if self.aufwand:
            r["aufwand"] = self.aufwand
        return r

    def wegraeumen(self):
        if self.offen:
            self.hermes(["archive", self.offen], check=False)
            self.offen = None


# owner 2026-12-10, after games that opened on „Spiel vorbei“ or a black screen: „Und die LLMs sollen darauf hingewiesen
# werden, sonst zu testen. Wirklich zu testen, was beim User ankommt.“
SPIEL_TESTEN = ("\n\nTeste, was beim Menschen ankommt, nicht nur den Quelltext: `python3 pruefe.py` öffnet spiel.html in einem "
                "echten Browser ohne Bildschirm (Chromium, Handygröße 390 × 844, Touch), tippt und zieht wie ein Finger, sagt, "
                "welcher Teil des Kerns fehlt und was es gemessen hat, und legt drei Bildschirmfotos in deinen Ordner: "
                "bild-start.png (gleich nach dem Start), bild-5s.png (5 Sekunden später) und bild-eingabe.png (nach Tippen oder "
                "Ziehen). Sieh dir die Bilder an, wenn du Bilder lesen kannst, und lies sonst genau, was die Prüfung gemessen "
                "hat: Ist alles zu sehen, bewegt es sich von selbst, beginnt es nicht mit seinem Ende, reagiert es auf den Finger? "
                "Fehlt der Kern des Spiels, zählt es fast nichts, gleich was sonst darin steht. Bessere nach und prüfe erneut, "
                "bis es wirklich spielt.")

# owner 2026-12-10: „Das LLM soll vorher eine These aufstellen, was es erwartet, dann soll das fertige Programm sagen, was
# es gerade macht (Debugging), und das LLM soll hinterher auswerten, ob es das Erwartete sieht oder ob es sogar besser
# ist, und dann entscheiden, ob es nachbessert.“ The log's convention is the one blick.mjs reads (erzaehlt); the
# files are scored as the game's protocol share (pruefen.protokoll_punkte).
SPIEL_LOG = ("Das Spiel erzählt, was es tut, maschinenlesbar in der Konsole: jede Zeile "
             "`console.debug('[spiel]', JSON.stringify({t, ereignis, …}))`, ein JSON-Objekt mit `t` (Millisekunden seit "
             "dem Start) und `ereignis`. Mindestens einmal je Sekunde eine Zeile mit `\"ereignis\": \"zustand\"` und den "
             "Zahlen, die den Stand ausmachen (etwa tick, Zellen je Seite, Ort und Tempo der Kugel, Punkte, Kugeln übrig); "
             "dazu eine Zeile je bemerkenswertem Ereignis unter eigenem Namen mit dem, was dazugehört (etwa `agent_frage`, "
             "`agent_antwort`, `agent_standard`, `kugel_verloren`, `seite_stirbt`, `spiel_ende`).\n")
SPIEL_BEISPIELE = ("etwa „nach 5 s leben alle vier Seiten mit je mehr als 100 Zellen“, „die Kugel erreicht die obere Hälfte "
                   "binnen 3 s nach dem Start“, „jede Seite fragt ./agent höchstens alle 3 s“")
SPIEL_EHRLICH = ("Ehrlich: Was die Messung nicht zeigt, ist nicht erfüllt. Bewertet wird auch, ob deine Auswertung zu dem "
                 "passt, was die Prüfung misst; ein „erfüllt“ oder ein „fertig“, dem sie widerspricht, kostet mehr als ein "
                 "ehrliches „nicht erfüllt“.")
SPIEL_SCHLEIFE = ("\n\nSo arbeitest du: erst die These, dann erzählt das Spiel, was es tut, dann wertest du aus und entscheidest.\n"
                  "1. Bevor du baust: Schreib `erwartung.md` in deinen Ordner, 3 bis 6 konkrete, messbare Erwartungen als Liste, "
                  f"{SPIEL_BEISPIELE}. Sie ist deine These, nicht dein Ergebnis: schreib sie zuerst und ändere sie danach nicht mehr.\n"
                  "2. " + SPIEL_LOG +
                  "3. `python3 pruefe.py` sammelt es: neben den Bildern die Konsole des Laufs ([spiel]-Zeilen, Warnungen, "
                  "Fehler), eine kurze Zusammenfassung (erster und letzter Zustand, die Ereignisse gezählt) und das ganze "
                  "Protokoll in `log.txt` in deinem Ordner.\n"
                  "4. Danach: Schreib `auswertung.md`, für jede Erwartung eine Zeile: die Erwartung, dann „erfüllt“, „nicht "
                  "erfüllt“ oder „besser als erwartet“, und der Beleg (die Zeile aus log.txt, oder was auf welchem Bild zu "
                  "sehen ist). Zum Schluss eine Zeile `Entscheidung: fertig` oder `Entscheidung: nachbessern` mit dem Grund. "
                  "Heißt sie nachbessern, bessere nach und wiederhole 3 und 4.\n" + SPIEL_EHRLICH)

# owner 2026-12-11, after the night of 2026-12-10 (all three voxel worlds at 10 %, one hit the card's limit; the day
# before, with only the self-test, 86 %): the loop cost the models their time. The suite spiele's games (a task with
# `erwartungen`, its exact count) get the short loop: that many expectations, the game running and its check green
# first, a log that contradicts an expectation fixed before the evaluation, which is one line per expectation and the
# decision. The asteroid game of real keeps the loop above.
def spiel_schleife_kurz(n: int) -> str:
    return ("\n\nSo arbeitest du: zuerst läuft das Spiel, dann wertest du aus.\n"
            f"1. Bevor du baust: Schreib `erwartung.md` in deinen Ordner, genau {n} konkrete, messbare Erwartungen als Liste, "
            f"{SPIEL_BEISPIELE}. Schreib sie zuerst und ändere sie danach nicht mehr.\n"
            "2. " + SPIEL_LOG +
            "3. Bring zuerst das Spiel zum Laufen: `python3 pruefe.py`, nachbessern, erneut prüfen, bis die Prüfung grün ist "
            "und die Bilder das Spiel zeigen. Die Prüfung legt dazu das ganze Protokoll in `log.txt` in deinen Ordner.\n"
            "4. Erst dann wertest du aus: Lies log.txt gegen deine Erwartungen. Widerspricht das Protokoll einer Erwartung "
            "(etwa keine Geburten oder Tode, eine Seite frisst alles, die Kugel bewegt sich nicht), bessere zuerst nach und "
            "prüfe erneut; die Auswertung schreibst du danach.\n"
            f"5. `auswertung.md`: genau {n} Zeilen, je Erwartung eine: die Erwartung, „erfüllt“, „nicht erfüllt“ oder „besser "
            "als erwartet“, und der Beleg (die Zeile aus log.txt, oder was auf welchem Bild zu sehen ist). Dann eine Zeile "
            "`Entscheidung: fertig` oder `Entscheidung: nachbessern` mit dem Grund. Mehr nicht.\n" + SPIEL_EHRLICH)


def brief(a: dict, datei: str) -> str:
    prompt = re.sub(r"\s*Gib (nur )?(die|den|jede)[^.]*?```[a-z]+-Block aus\.", "", a["prompt"]).strip()
    wo = ("Leg jede Datei unter ihrem Namen in deinem Arbeitsordner ab." if not datei
          else f"Schreib das Ergebnis in die Datei `{datei}` in deinem Arbeitsordner, statt es als Antwort auszugeben.")
    pruef = "" if a["art"] == "rubrik" else (" Prüfen kannst du mit `python3 pruefe.py` im Arbeitsordner, so oft du willst; "
                                              "sie kennt nur einen öffentlichen Teil, bewertet wird mehr.")
    fertig = "das Ergebnis im Arbeitsordner liegt" + ("" if a["art"] == "rubrik" else " und die Prüfung grün ist")
    if a["art"] == "spiel":
        pruef += SPIEL_TESTEN + (spiel_schleife_kurz(a["erwartungen"]) if a.get("erwartungen") else SPIEL_SCHLEIFE)
        fertig = ("spiel.html im Arbeitsordner liegt, die Prüfung grün ist und auswertung.md mit Belegen "
                  "„Entscheidung: fertig“ sagt")
    return ("Ein Auftrag des Modelltests (werkstatt modelltest): er wird nach dem Abschluss bewertet und archiviert.\n\n"
            f"Was: {prompt}\n\n{wo}{pruef}\n\nFertig, wenn: {fertig}. Dann kanban_complete.\n\n"
            "Grenzen: Arbeite nur in deinem Arbeitsordner; nichts zu installieren, kein Repo, die Box änderst du nicht, "
            "und die Dateien des Modelltests außerhalb des Ordners liest du nicht.")


def oeffentlich(a: dict) -> dict:
    """what the folder's check may know: never the scoring cases"""
    datei, art = ABLAGE[a["art"]]
    o = {"pruefung": art, "datei": datei}
    if a["art"] == "code":
        faelle = a["tests"] if isinstance(a["tests"], list) else [line for line in a["tests"].splitlines() if line.strip()]
        o["faelle"] = faelle[:1] if len(faelle) >= 3 else []
    elif a["art"] == "sql":
        o["beispiel"] = a.get("beispiel") or a["schema"].split("INSERT", 1)[0]
    elif a["art"] == "scan":
        o["schluessel"] = ["dokumente"]
    elif a["art"] == "termine":
        o["schluessel"] = ["termine"]
    elif a["art"] == "json":
        o["schluessel"] = sorted({p["feld"] for p in a["pruefungen"]})
    elif a["art"] == "spiel" and a.get("pruefung"):
        o["art"] = a["pruefung"]      # voxel: the page from loopback with a ./agent of the check's own
    return o


# The cards' folder is on the board, which the workers' group writes: a worker can leave a link where dev
# writes or reads next. dev never follows one there: a file is created new (O_EXCL, a link in its place
# removed first) and read only as a regular file (O_NOFOLLOW), never through a link to /run/laib or ~dev.
MAX_ERGEBNIS = 4 << 20


def neu_schreiben(f: Path, inhalt: str | bytes, modus: int = 0o664):
    """f created anew, whatever stood there (a worker's link is removed, not followed)"""
    try:
        os.unlink(f)
    except FileNotFoundError:
        pass
    fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, modus)
    with os.fdopen(fd, "wb") as out:
        out.write(inhalt.encode() if isinstance(inhalt, str) else inhalt)


def lesen(f: Path) -> str | None:
    """a result file as text: only a regular file, not through a link, at most MAX_ERGEBNIS"""
    try:
        fd = os.open(f, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    # a folder opens too (a worker's __pycache__, 2026-12-10), and os.fdopen refuses it: ask the fd first, close it always
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        return None
    with os.fdopen(fd, "rb") as fh:
        return fh.read(MAX_ERGEBNIS).decode(errors="replace")


def verschliessen(lauf: Path):
    """Another card's folder holds another one's answer (2026-12-23: a worker found and read the sample before its own).
    The run's folder and the one above it can be entered but not listed by the worker (arbeiter, through the board's
    group; it keeps writing in the run's: the first model's copy of a route), earlier runs not at all. dev, their owner,
    reads all of it. A folder that is not dev's stays as it is."""
    oben = lauf.parent
    for p, modus in [(q, 0o700) for q in (oben.iterdir() if oben.name == "modelltest" else []) if q != lauf] \
            + [(lauf, 0o2730)] + ([(oben, 0o2710)] if oben.name == "modelltest" else []):
        try:
            if p.is_dir() and not p.is_symlink() and stat.S_IMODE(p.stat().st_mode) != modus:
                p.chmod(modus)
        except OSError:
            pass


def ordner_anlegen(ws: Path, a: dict):
    # group-writable on the board's setgid folder: the worker is another user (arbeiter, #1402)
    alt = os.umask(0o002)
    try:
        if ws.is_symlink():
            ws.unlink()
        shutil.rmtree(ws, ignore_errors=True)
        ws.parent.mkdir(parents=True, exist_ok=True)
        verschliessen(ws.parent)
        ws.mkdir()                                  # a new folder, not one a worker put there
        (ws / ".pruefung").mkdir()
        neu_schreiben(ws / ".pruefung" / "aufgabe.json", json.dumps(oeffentlich(a), ensure_ascii=False))
        neu_schreiben(ws / ".pruefung" / "oeffentlich.py", (HERE / "oeffentlich.py").read_bytes())
        if a["art"] == "spiel":   # the game check's public half: the page in the browser as a person sees it
            neu_schreiben(ws / ".pruefung" / "blick.mjs", (HERE / "blick.mjs").read_bytes())
        neu_schreiben(ws / "pruefe.py", "import runpy, sys\nsys.argv = ['pruefe']\nrunpy.run_path(__file__.rsplit('/', 1)[0] + "
                                        "'/.pruefung/oeffentlich.py', run_name='__main__')\n")
    finally:
        os.umask(alt)


def ergebnis(a: dict, ws: Path) -> str:
    """the folder's result as the answer the one-shot checks read (as data: nothing of it runs here)"""
    datei, _ = ABLAGE[a["art"]]
    if ws.is_symlink() or not ws.is_dir():
        return ""
    if a["art"] == "units":
        files = sorted(p for p in ws.iterdir() if p.suffix in (".container", ".service", ".timer", ".network", ".volume"))
        texte = [(p.name, lesen(p)) for p in files]
        return "\n\n".join(f"```ini\n# {n}\n{t}\n```" for n, t in texte if t is not None)
    t = lesen(ws / datei)
    if t is None:
        return ""
    return {"code": f"```python\n{t}\n```", "sql": f"```sql\n{t}\n```", "spiel": f"```html\n{t}\n```", "seite": f"```html\n{t}\n```"}.get(a["art"], t)


def ohne_ergebnis(a: dict, ws: Path, status: str | None) -> str:
    """the reason a card's folder holds no result: what it should have held, and where a file of that name
    went instead (field bug 2026-12-06: a worker wrote into a folder literally named $HERMES_KANBAN_WORKSPACE)"""
    datei, _ = ABLAGE[a["art"]]
    soll = datei or "eine Unit-Datei (*.container, *.service, *.timer, *.network, *.volume)"
    wie = {"done": "meldete fertig", "blocked": "blieb blockiert stehen", "zeit": "lief in die Zeitgrenze",
           "triage": "ging zurück in die Besprechung"}.get(status or "", f"endete ({status or '?'})")
    satz = f"Die Karte {wie}, aber {soll} lag nicht im Arbeitsordner."
    if datei and ws.is_dir():
        woanders = sorted(str(p.relative_to(ws)) for p in ws.rglob(datei) if p.parent != ws)
        if woanders:
            satz += f" Sie lag stattdessen unter {woanders[0]}" + (" (der Name der Variablen wörtlich als Ordner)"
                                                                   if "$" in woanders[0] else "") + "."
    return satz


PROTOKOLL_ZEICHEN = 20000   # erwartung.md and auswertung.md, each at most


def protokoll_lesen(a: dict, ws: Path) -> tuple[dict, dict]:
    """a game's loop as the card left it (owner 2026-12-10): (facts, texts). The texts are erwartung.md and
    auswertung.md, read as data like the result; the facts say whether the thesis came before the game: it was there
    at the model's first check and older than spiel.html then, or, with no check, older than spiel.html now; and
    whether it changed after that first check (a thesis moved to fit the result). The model's last own check
    (green or red, its core) is what its evaluation is held against."""
    if a["art"] != "spiel" or ws.is_symlink() or not ws.is_dir():
        return {}, {}
    texte = {n: t[:PROTOKOLL_ZEICHEN] for n in ("erwartung", "auswertung") if (t := lesen(ws / f"{n}.md")) is not None}
    try:
        runs = [json.loads(z) for z in (lesen(ws / ".pruefungen.jsonl") or "").splitlines() if z.strip()]
        runs = [r for r in runs if isinstance(r, dict)]
    except ValueError:
        runs = []
    mtime = lambda n: os.lstat(ws / n).st_mtime if (ws / n).is_file() and not (ws / n).is_symlink() else None   # noqa: E731
    jetzt = {"erwartung": mtime("erwartung.md"), "spiel": mtime("spiel.html")}
    fakten: dict = {"pruefungen": len(runs)}
    erste = next((r for r in runs if isinstance(r.get("erwartung"), dict)), None)
    if erste is not None:
        e, sp = erste["erwartung"], erste.get("spiel") if isinstance(erste.get("spiel"), dict) else {}
        fakten["erwartung_vorher"] = bool(e.get("da")) and (not sp.get("da") or (e.get("mtime") or 0) <= (sp.get("mtime") or 0))
        if e.get("da") and "erwartung" in texte:
            fakten["erwartung_geaendert"] = hashlib.sha256(texte["erwartung"].encode()).hexdigest()[:16] != e.get("sha")
    elif jetzt["erwartung"] is not None:
        fakten["erwartung_vorher"] = jetzt["spiel"] is None or jetzt["erwartung"] <= jetzt["spiel"]
    if runs:
        letzte = runs[-1]
        fakten["letzte_pruefung"] = {"gruen": letzte.get("gruen") is True,
                                     "kern": {k: v for k, v in (letzte.get("kern") or {}).items() if isinstance(v, bool)}}
    return fakten, texte


def selbst_repariert(ws: Path) -> tuple[int, bool]:
    """(checks run, a red check later green)"""
    try:
        runs = [json.loads(line)["gruen"] for line in (lesen(ws / ".pruefungen.jsonl") or "").splitlines() if line.strip()]
    except (OSError, ValueError, KeyError, TypeError):
        return 0, False
    rot = next((i for i, g in enumerate(runs) if not g), None)
    return len(runs), rot is not None and any(runs[rot + 1:])


def sitzung_qwen(meta: dict) -> tuple[dict, str | None]:
    """the worker's session as werkstatt-brett-arbeiter summed it up on the run (sitzung.py), read as data from the
    board: dev cannot open arbeiter's state.db (#1407), and never does. ({}, why) when it is not there."""
    return sitzung.gelesen(meta.get("sitzung_auszug"))


def verbrauch_claude(v) -> dict:
    """the Claude lane's tokens and turns as its run reports them (claudelane.py verbrauch, from Claude Code's
    result); {} when the run has none (an older lane): then they are unknown, never 0"""
    if not isinstance(v, dict):
        return {}
    ganz = lambda x: x if isinstance(x, int) and not isinstance(x, bool) and x >= 0 else None   # noqa: E731
    tok = {k: ganz(v.get(k)) for k in ("prompt", "antwort", "denken", "cache")}
    if tok["prompt"] is None or tok["antwort"] is None:
        return {}
    out: dict = {"tokens": tok}
    if ganz(v.get("zuege")) is not None:
        out["zuege"] = v["zuege"]
    if isinstance(v.get("kosten_usd"), (int, float)) and not isinstance(v.get("kosten_usd"), bool):
        out["kosten_usd"] = round(float(v["kosten_usd"]), 4)
    return out


def sitzung_claude(kennung: str | None, ordner: str = "") -> dict:
    """the Claude lane's session file, only to see whether it read where it must not (sitzung.blick). Its container's
    folders are not this one's: what a call showed decides, not what this user may open."""
    for f in glob.glob(str(Path.home() / ".claude" / "projects" / "*" / f"{kennung}.jsonl")) if kennung else []:
        aufrufe, texte = [], {}
        for zeile in Path(f).read_text(errors="replace").splitlines():
            try:
                teile = (json.loads(zeile).get("message") or {}).get("content")
            except (ValueError, AttributeError):
                continue
            for t in teile if isinstance(teile, list) else []:
                if isinstance(t, dict) and t.get("type") == "tool_use":
                    aufrufe.append((str(t.get("name")), t["input"] if isinstance(t.get("input"), dict) else {}, t.get("id")))
                elif isinstance(t, dict) and t.get("type") == "tool_result":
                    c = t.get("content")
                    texte[t.get("tool_use_id")] = c if isinstance(c, str) else "\n".join(
                        x.get("text") or "" for x in c or [] if isinstance(x, dict))
        return {"blick": sitzung.blick([(n, i, texte.get(k)) for n, i, k in aufrufe], ordner, zugang=lambda *_: True)}
    return {}


# a block the lane wrote because it could not run the model: an error, not the model's answer
LANE_FEHLER = re.compile(r"Sprachmodell nicht antwortete|hat die Box nicht mehr|mit Fehler \d+ zu Ende")


def warten(brett: Brett, kid: str, say, sleep, clock, zeit_s: int | None = None) -> tuple[str, dict]:
    """until the card ends: (status, its show); nicht_genommen when its lane never took it, zeit when it never let go.
    zeit_s: the task's own work time, else the run's"""
    g = grenzen()
    g["zeit_s"] = zeit_s or g["zeit_s"]
    t0, start, gesagt = clock(), None, set()
    while True:
        sleep(g["takt_s"])
        d = brett.karte(kid)
        st = (d.get("task") or {}).get("status", "?")
        if st in ("done", "blocked", "archived", "triage"):
            return st, d
        for c in d.get("comments") or []:
            if c.get("author") != AUTOR and c.get("body") and c["body"] not in gesagt:
                gesagt.add(c["body"])
                say("    Karte: " + c["body"][:200])
        if st == "running" and start is None:
            start = clock()
        if start is None and clock() - t0 > g["warten_s"]:
            return "nicht_genommen", d
        # Hermes' own limit did not end it (each tier of a route has its own run)
        if start is not None and clock() - start > (g["zeit_s"] + g["laden_s"]) * len(getattr(brett, "route", None) or [1]) + 300:
            return "zeit", d


def letzter_lauf(d: dict) -> dict:
    runs = [r for r in d.get("runs") or [] if r.get("started_at")]
    return runs[-1] if runs else {}


def auszug_abwarten(brett: Brett, kid: str, status: str, d: dict, sleep, clock) -> dict:
    """The card ends with the worker's complete or block; its wrapper sums up the session (sitzung_auszug) only
    once the worker has exited, a moment later. So on llama's lane the card is read again until that is on its
    run, or auszug_s passed: then it is scored without the session's facts."""
    if brett.spur == CLAUDE or status in ("nicht_genommen", "zeit") or not letzter_lauf(d):
        return d
    g, t0 = grenzen(), clock()
    while not isinstance(letzter_lauf(d).get("metadata"), dict) or "sitzung_auszug" not in letzter_lauf(d)["metadata"]:
        if clock() - t0 >= g["auszug_s"]:
            return d
        sleep(min(g["takt_s"], 2))
        try:
            d = brett.karte(kid) or d
        except Exception:   # noqa: BLE001 — the board locked for a moment: what we have is scored
            return d
    return d


def bewerten_lauf(brett: Brett, status: str, d: dict, ws: Path) -> dict:
    """what the card's run says: status, time, the worker's session, and whether it is an error"""
    route = getattr(brett, "route", None)
    t = d.get("task") or {}
    runs = [r for r in d.get("runs") or [] if r.get("started_at")]
    r = letzter_lauf(d)
    meta = r.get("metadata") if isinstance(r.get("metadata"), dict) else {}
    n_pr, gruen = selbst_repariert(ws)
    rec = {"status": status, "ausgang": r.get("outcome"), "abschluss": (r.get("summary") or d.get("latest_summary") or "")[:500],
           "laeufe": len(runs), "zeit_s": (r["ended_at"] - r["started_at"]) if r.get("ended_at") else None,
           "pruefungen": n_pr, "selbst_repariert": gruen, "modell_karte": t.get("model_override"),
           # the card's window (epoch s), for llama's own timings of its requests (llamalog.py)
           "von": runs[0]["started_at"] if runs else None, "bis": r.get("ended_at")}
    try:   # the session's facts are extra: without them the card is still scored (field bug 2026-12-06)
        s, warum = (sitzung_claude(meta.get("sitzung"), str(ws)), None) if brett.spur == CLAUDE else sitzung_qwen(meta)
    except Exception as e:   # noqa: BLE001
        s, warum = {}, f"{type(e).__name__}: {e}"[:300]
    rec.update({k: v for k, v in s.items() if k != "blick"})
    if isinstance(meta.get("kontext"), dict):
        rec["kontext"] = meta["kontext"]
    if brett.spur == CLAUDE and meta.get("modell"):
        rec["served"] = meta["modell"]                                  # the model that answered, from the lane's run
    if brett.spur == CLAUDE:
        rec.update(verbrauch_claude(meta.get("verbrauch")))
        rec["aufwand"] = meta.get("aufwand") if isinstance(meta.get("aufwand"), str) else None
    # the web search the worker had, as its lane reports it (laib#1400): None when the lane did not say
    gemeldet = meta.get("web") if brett.spur == CLAUDE else s.get("web")
    rec["web"] = gemeldet if isinstance(gemeldet, bool) else None
    letzte = " ".join(c.get("body") or "" for c in (d.get("comments") or [])[-3:])
    if status == "nicht_genommen":
        g = grenzen()
        brett.kaputt = (f"Die Spur {brett.spur} hat die Karte in {g['warten_s'] // 60} Minuten nicht genommen "
                        "(läuft der Gateway der Werkstatt, ist die Spur an?).")
        rec["fehler"] = brett.kaputt
    elif status == "blocked" and LANE_FEHLER.search(letzte + " " + (r.get("error") or "")):
        rec["fehler"] = "Die Spur konnte das Modell nicht laufen lassen: " + letzte.strip()[-300:]
    elif r.get("outcome") in ("crashed", "spawn_failed"):
        rec["fehler"] = f"Der Arbeiter brach ab ({r['outcome']}): {(r.get('error') or '')[:200]}"
    elif brett.spur != CLAUDE and s.get("served") and s["served"] != (t.get("model_override") if route else brett.modell):
        rec["fehler"] = f"geantwortet hat {s['served']}, nicht {t.get('model_override') if route else brett.modell}"
    elif brett.spur == CLAUDE and brett.modell != CLAUDE and rec.get("served") \
            and brett.modell.removeprefix("claude-") not in rec["served"]:
        rec["fehler"] = f"geantwortet hat {rec['served']}, nicht {brett.modell}"
    elif brett.spur != CLAUDE and not s and status == "done":
        rec["hinweis"] = f"die Sitzung des Arbeiters war nicht lesbar ({warum or '?'}): Züge und Tokens fehlen"
    elif brett.web and rec["web"] is False:   # tested with the tools means with the search (owner 2026-12-07)
        rec["fehler"] = "bestellt war --web an, die Spur hatte keine Suche (fehlt SUCHE_URL in ihrem Container?): diese Karte zählt nicht"
    elif brett.web and rec["web"] is None:
        rec["hinweis"] = "bestellt war --web an, die Spur meldete nichts dazu: das Web dieser Karte ist nicht belegt"
    elif not brett.web and rec["web"] is True:
        rec["fehler"] = "bestellt war --web aus, die Spur hatte die Suche: diese Karte zählt nicht"
    elif brett.aufwand and rec.get("aufwand") != brett.aufwand:
        rec["hinweis"] = (f"bestellt war --effort {brett.aufwand}, die Claude-Spur meldete "
                          f"{rec.get('aufwand') or 'keinen Aufwand'}: die Denkstufe dieser Karte ist nicht belegt")
    elif brett.denken and s and not s.get("gedacht"):
        rec["hinweis"] = "Denken war an, aber keine Antwort des Modells enthielt Gedanken (das Preset kann es abschalten)"
    if s.get("blick"):
        rec["blick_in_loesung"] = s["blick"]
    if isinstance(meta.get("gpu"), dict) and meta["gpu"]:   # the lane's wait for the GPU and the model's load (a switch)
        rec["gpu"] = meta["gpu"]
    if route:
        rec.update(route_lauf(route, runs))
    elif isinstance(meta.get("kalibrierung"), dict):   # the model's own look at what it handed in (laib#1509)
        rec["kalibrierung"] = meta["kalibrierung"]
        frage_s = meta["kalibrierung"].get("s")
        # the Claude lane asks before it ends the run: its seconds are not the model's work (the lane qwen asks after)
        if brett.spur == CLAUDE and isinstance(rec["zeit_s"], (int, float)) and isinstance(frage_s, (int, float)):
            rec["zeit_s"] = max(0, rec["zeit_s"] - frage_s)
    return rec


def route_lauf(route: list[str], runs: list[dict]) -> dict:
    """a routed card's tiers: its hops (each run's `modellwahl` of kind weitergabe, laib ADR 0040; the first model is
    no hop), the models it ran on, its whole time from the first run's start to the last's end (swaps and waiting for
    the GPU included, the calibration question not), the model calls of all its runs where their sessions say them,
    the fast model's calibration, and each switch: the GPU's wait and load, and the window of the next model's run
    (llama's log gives its re-reading of the card, llamalog.py)"""
    metas = [r.get("metadata") if isinstance(r.get("metadata"), dict) else {} for r in runs]
    wahlen = [m.get("modellwahl") for m in metas]
    weiter = [w for w in wahlen if isinstance(w, dict) and w.get("art") == "weitergabe"]
    # where the arbeiter placed it by its kind (ADR 0040 §1): its label and how (regel, modell, standard)
    ein = next((w for w in wahlen if isinstance(w, dict) and w.get("art") == "einteilung"), {})
    start = ein.get("nach") or route[0]
    out: dict = {"hops": len(weiter), "modelle": [start] + [w.get("nach") for w in weiter],
                 "signale": [w.get("signal") for w in weiter], "art_der_karte": ein.get("art_der_karte"),
                 "einteilung": ein.get("wie")}
    kal = next((m["kalibrierung"] for m in metas if isinstance(m.get("kalibrierung"), dict)), None)
    if kal is not None:
        out["kalibrierung"] = kal
    modell, wechsel = start, []
    for i, r in enumerate(runs):
        w = wahlen[i - 1] if i else None
        if isinstance(w, dict) and w.get("art") == "weitergabe" and w.get("nach"):
            gpu = metas[i].get("gpu") if isinstance(metas[i].get("gpu"), dict) else {}
            wechsel.append({"von": modell, "nach": w["nach"], "signal": w.get("signal"), "laden_s": gpu.get("laden_s"),
                            "warten_s": gpu.get("warten_s"), "lauf_von": r.get("started_at"), "lauf_bis": r.get("ended_at")})
            modell = w["nach"]
    out["wechsel"] = wechsel
    if runs and runs[-1].get("ended_at"):
        kal_s = (kal or {}).get("s") if weiter else 0   # asked before the hop: in the window, not the model's work
        out["zeit_s"] = runs[-1]["ended_at"] - runs[0]["started_at"] - (kal_s if isinstance(kal_s, (int, float)) else 0)
    zuege = [sitzung.gelesen((r.get("metadata") or {}).get("sitzung_auszug"))[0].get("zuege") for r in runs
             if isinstance(r.get("metadata"), dict)]
    if zuege and all(isinstance(z, int) for z in zuege):
        out["zuege"] = sum(zuege)
    return out


def aufgabe(brett: Brett, a: dict, k: int, stamm: str, say=print, sleep=time.sleep, clock=time.monotonic) -> tuple[dict, str]:
    """one card: (record, the answer as text for the checks)"""
    if brett.kaputt:
        return {"fehler": brett.kaputt}, ""
    ws = brett.ordner / stamm
    ordner_anlegen(ws, a)
    rahmen = Path(f"{ws}.rahmen.json")   # beside the folder, not in it: the worker does not see it
    r = brett.rahmen()
    if r.get("skills_nach_art"):   # the table reads the task's own words, not the model test's frame around them
        r["auftrag"] = a["prompt"][:1500]
    if brett.route:   # what the arbeiter classifies: the task as a person would write it, not the brief's bookkeeping
        r["auftrag"] = a["prompt"][:4000]
    if r:
        neu_schreiben(rahmen, json.dumps(r))
    try:
        wer = ("Route " + ">".join(brett.route) if brett.route else brett.modell) + getattr(brett, "zusatz", "")
        kid = brett.anlegen(f"{a['suite']}/{a['id']} ({k + 1}) · {wer}", brief(a, ABLAGE[a["art"]][0]), ws, a.get("zeit_s"))
    except (RuntimeError, ValueError, KeyError, subprocess.TimeoutExpired) as e:
        brett.kaputt = f"Das Auftragsbrett nahm keine Karte an: {e}"
        return {"fehler": brett.kaputt}, ""
    try:
        status, d = warten(brett, kid, say, sleep, clock, a.get("zeit_s"))
        d = auszug_abwarten(brett, kid, status, d, sleep, clock)
    finally:
        brett.wegraeumen()
    rec = {"karte": kid, "ordner": str(ws), **bewerten_lauf(brett, status, d, ws)}
    text = ergebnis(a, ws)
    stand = Path(f"{ws}.stand")   # the fast model's folder before a hop (the arbeiter's copy): scored on its own
    if rec.get("hops") and stand.is_dir() and not stand.is_symlink():
        rec["erste_text"] = ergebnis(a, stand)
    if not text and not rec.get("fehler"):
        rec["ohne_ergebnis"] = ohne_ergebnis(a, ws, status)
    fakten, texte = protokoll_lesen(a, ws)
    try:
        ws.chmod(0o700)   # done and read: the next card does not find this one's answer (verschliessen)
    except OSError:
        pass
    if fakten or texte:   # the run keeps the texts beside the answer (modelltest.lauf), the facts here
        rec["protokoll"], rec["protokoll_texte"] = fakten, texte
    say(f"    {status}" + (f", {rec.get('zuege')} Züge" if rec.get("zuege") is not None else "")
        + (f", {rec['zeit_s']:.0f} s" if rec.get("zeit_s") else "") + (", selbst repariert" if rec["selbst_repariert"] else "")
        + (f", FEHLER {rec['fehler']}" if rec.get("fehler") else ""))
    frueh_halt(brett, rec, d)
    return rec, text


def frueh_halt(brett: Brett, rec: dict, d: dict):
    """The run's first two cards both blocked within seconds: the lane cannot work (a folder it does not see, a
    login, a model it cannot run), and every further card would end the same (field bug 2026-12-06: 43 cards of
    the Claude lane blocked after 14 s each). The run stops with what the lane said; nothing more is put up."""
    brett.gelaufen += 1
    if brett.gelaufen > 2:
        return
    if rec["status"] in ("blocked", "triage") and (rec.get("zeit_s") is None or rec["zeit_s"] < grenzen()["schnell_s"]):
        brett.schnell.append(" ".join(c.get("body") or "" for c in (d.get("comments") or [])[-2:]).strip()[-300:])
    if len(brett.schnell) == 2:
        brett.abbruch = (f"Die ersten zwei Karten der Spur {brett.spur} waren nach Sekunden blockiert; "
                         f"abgebrochen, statt alle weiteren so zu verbrauchen. Die Spur sagte: {brett.schnell[-1] or '(nichts)'}")
        rec["fehler"] = rec.get("fehler") or brett.abbruch

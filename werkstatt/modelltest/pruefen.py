"""How an answer is scored (werkstatt modelltest): by machine wherever a
machine can say it, by a blind judge (Claude Code headless, `claude -p`)
against a rubric where only a reader can. Every scorer returns a
Bewertung {punkte 0..1, wie, details}; one that could not measure says so
with punkte None and its reason, never a zero (a probe that cannot run is
no wrong answer).

What the model wrote and a machine runs (its Python, its SQL, its game page
in Chromium) runs only in the sandbox (sandkasten.py): as arbeiter, never as
dev, without network, in an empty folder with an empty environment and a time
limit, with nothing of /run/laib, dev's home or /workspace in sight. No
sandbox: „nicht gemessen“, never a run as dev. Here the answer is only read as
data (parsed, matched, handed to the judge as text)."""
import base64, json, os, re, shlex, subprocess, tempfile
from datetime import date
from pathlib import Path

import lesbar
from sandkasten import NichtGemessen, ausfuehren

MASCHINE, RICHTER = "maschine", "richter"
HERE = Path(__file__).resolve().parent
BROWSER = Path(os.environ.get("WERKSTATT_MODELLTEST_BROWSER") or "/opt/werkstatt/browser")
RICHTER_BEFEHL = "claude -p --output-format json --tools '' --no-session-persistence --strict-mcp-config"
CODE_ZEIT = int(os.environ.get("WERKSTATT_MODELLTEST_CODE_ZEIT") or 20)


def bewertung(punkte, wie, **details) -> dict:
    return {"punkte": None if punkte is None else round(max(0.0, min(1.0, punkte)), 4), "wie": wie, "details": details}


def bloecke(text: str, sprachen=None) -> list[str]:
    """the fenced blocks of an answer, in order; with sprachen only those (an unlabelled block counts);
    a block the answer did not close (cut off at max_tokens) runs to the end"""
    out = []
    for m in re.finditer(r"```[ \t]*([A-Za-z0-9_+.-]*)[^\n]*\n(.*?)(?:```|\Z)", text or "", re.S):
        if sprachen is None or m.group(1).lower() in sprachen or not m.group(1):
            out.append(m.group(2))
    return out


def json_aus(text: str):
    """the answer's JSON: its last json block, else from the first { to the last }"""
    for src in reversed(bloecke(text, ("json",))):
        try:
            return json.loads(src)
        except ValueError:
            pass
    a, b = (text or "").find("{"), (text or "").rfind("}")
    if a < 0 or b < a:
        raise ValueError("kein JSON in der Antwort")
    return json.loads(text[a:b + 1])


# --- code -------------------------------------------------------------------

HARNESS = """
import json as _j
_r = []
for _src in %r:
    try:
        exec(_src, dict(globals()))
        _r.append(True)
    except BaseException as _e:
        _r.append(type(_e).__name__ + ": " + str(_e)[:160])
print("@@ERGEBNIS@@" + _j.dumps(_r))
"""


def python_lauf(src: str, faelle: list[str], zeit: int = CODE_ZEIT) -> tuple[list, str]:
    """runs src, then each case, in the sandbox; (per case True or the error, the run's own error).
    NichtGemessen when there is no sandbox."""
    p = ausfuehren(["python3", "-I", "loesung.py"], {"loesung.py": src + "\n\n" + HARNESS % (faelle,)}, zeit)
    if p["zeitlimit"]:
        return [False] * len(faelle), f"Zeitlimit {zeit} s"
    for line in reversed(p["stdout"].splitlines()):
        if line.startswith("@@ERGEBNIS@@"):
            return json.loads(line[len("@@ERGEBNIS@@"):]), ""
    return [False] * len(faelle), (p["stderr"].strip().splitlines() or ["ohne Ausgabe"])[-1][:300]


def code(a: dict, antwort: str, **_) -> dict:
    srcs = bloecke(antwort, ("python", "py", "python3"))
    if not srcs:
        return bewertung(0, MASCHINE, grund="kein Python-Block in der Antwort")
    faelle = a["tests"] if isinstance(a["tests"], list) else [a["tests"]]
    try:
        erg, fehler = python_lauf(srcs[-1], faelle)
    except NichtGemessen as e:
        return bewertung(None, MASCHINE, grund=f"nicht gemessen: {e}")
    ok = sum(1 for e in erg if e is True)
    return bewertung(ok / len(faelle), MASCHINE, bestanden=f"{ok}/{len(faelle)}", faelle=erg, **({"fehler": fehler} if fehler else {}))


# --- numbers ----------------------------------------------------------------

def zahl_lesen(s: str) -> float:
    s = s.replace("−", "-").replace(" ", "").rstrip(".")
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})+", s):
        return float(s.replace(".", ""))
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    return float(s)


def zahl(a: dict, antwort: str, **_) -> dict:
    m = re.findall(r"Antwort:\s*[*_]*\s*([−-]?\s?[\d.,]*\d)", antwort or "")
    if not m:
        return bewertung(0, MASCHINE, grund="keine Zeile 'Antwort: <Zahl>'")
    try:
        got = zahl_lesen(m[-1])
    except ValueError:
        return bewertung(0, MASCHINE, grund=f"keine Zahl: {m[-1]!r}")
    return bewertung(1.0 if abs(got - a["soll"]) < 1e-6 else 0.0, MASCHINE, antwort=got, soll=a["soll"])


# --- the scan's split -------------------------------------------------------

def norm(s) -> str:
    return re.sub(r"[^a-z0-9äöüß]+", " ", str(s or "").casefold()).strip()


def datum(s) -> str | None:
    s = str(s or "").strip()
    if m := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", s):
        y, mo, d = m.groups()
    elif m := re.fullmatch(r"(\d{1,2})\.\s?(\d{1,2})\.\s?(\d{4})", s):
        d, mo, y = m.groups()
    else:
        return None
    try:
        return date(int(y), int(mo), int(d)).isoformat()
    except ValueError:
        return None


def betrag(v) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = re.sub(r"[^\d,.\-]", "", str(v))
    try:
        return zahl_lesen(s) if s else None
    except ValueError:
        return None


def scan(a: dict, antwort: str, **_) -> dict:
    try:
        docs = json_aus(antwort)
        docs = docs.get("dokumente") if isinstance(docs, dict) else docs
        got = {tuple(sorted(int(p) for p in d.get("seiten") or [])): d for d in docs}
    except (ValueError, TypeError, AttributeError) as e:
        return bewertung(0, MASCHINE, grund=f"kein lesbares JSON: {e}")
    wahr = {tuple(sorted(w["seiten"])): w for w in a["wahr"]}
    teilung = set(got) == set(wahr)
    felder, je = 0, {}
    for seiten, w in wahr.items():
        d, ok = got.get(seiten), {}
        if d is not None:
            ok["typ"] = norm(d.get("typ")) == norm(w["typ"])
            ok["absender"] = norm(w["absender"]) in norm(d.get("absender"))
            ok["datum"] = datum(d.get("datum")) == w["datum"]
            b = betrag(d.get("betrag"))
            ok["betrag"] = (b is None or b == 0) if w["betrag"] is None else (b is not None and abs(b - w["betrag"]) < 0.005)
        felder += sum(ok.values())
        je[str(list(seiten))] = ok or "fehlt"
    n = 4 * len(wahr)
    teile = [teilung, felder / n]
    extra = {}
    if a.get("reihenfolge"):   # the pages of each document in reading order, where it was found
        ok = [[int(p) for p in got[k].get("seiten")] == w["seiten"] for k, w in wahr.items() if k in got]
        extra["reihenfolge"] = bool(ok) and all(ok)
        teile.append(extra["reihenfolge"])
    return bewertung(sum(teile) / len(teile), MASCHINE, teilung=teilung, felder=f"{felder}/{n}", dokumente=je,
                     gefunden=[list(s) for s in got], **extra)


# --- units (Quadlet, systemd) -----------------------------------------------

def ini(src: str) -> dict:
    """a unit file: {section: [(key, value)]}; repeated keys kept, continuation lines joined"""
    out, sec, prev = {}, None, ""
    for raw in src.splitlines():
        line = prev + raw.strip()
        prev = ""
        if line.endswith("\\"):
            prev = line[:-1] + " "
            continue
        if not line or line[0] in "#;":
            continue
        if m := re.fullmatch(r"\[([^\]]+)\]", line):
            sec = m.group(1).strip()
            out.setdefault(sec, [])
        elif "=" in line and sec:
            k, v = line.split("=", 1)
            out[sec].append((k.strip(), v.strip()))
    return out


def teil(u: dict) -> str:
    return "container" if "Container" in u else "timer" if "Timer" in u else "service" if "Service" in u else "?"


def units(a: dict, antwort: str, **_) -> dict:
    found = {}
    for src in bloecke(antwort, ("ini", "systemd", "conf", "toml", "service", "container", "timer", "desktop")):
        u = ini(src)
        found.setdefault(teil(u), u)
    if not found or set(found) == {"?"}:
        return bewertung(0, MASCHINE, grund="keine Unit-Datei in einem Code-Block")

    def trifft(t, sec, key, muster):
        vals = [v for k, v in (found.get(t) or {}).get(sec, []) if k == key]
        return any(muster is None or re.fullmatch(muster, v) for v in vals)

    erg = {}
    for p in a["pruefungen"]:
        erg[p["name"]] = any(trifft(*c) for c in p["eins"]) if "eins" in p else not any(trifft(*c) for c in p["nicht"])
    return bewertung(sum(erg.values()) / len(erg), MASCHINE, pruefungen=erg, units=sorted(found))


# --- SQL --------------------------------------------------------------------

# in the sandbox: the task's schema, then the model's one statement, read-only; the rows as JSON
SQL_LAUF = """import json, sqlite3
db = sqlite3.connect(":memory:")
db.executescript(open("schema.sql").read())
db.execute("PRAGMA query_only = 1")
try:
    rows = [[v if v is None or isinstance(v, (int, float, str)) else str(v) for v in r]
            for r in db.execute(open("abfrage.sql").read()).fetchall()]
except (sqlite3.Error, sqlite3.Warning) as e:
    print(json.dumps({"fehler": str(e)}))
else:
    print(json.dumps({"zeilen": rows}))
"""


def sql(a: dict, antwort: str, **_) -> dict:
    srcs = bloecke(antwort, ("sql", "sqlite"))
    if not srcs:
        return bewertung(0, MASCHINE, grund="kein SQL-Block")
    q = srcs[-1].strip().rstrip(";").strip()
    try:
        p = ausfuehren(["python3", "-I", "sql.py"], {"sql.py": SQL_LAUF, "schema.sql": a["schema"], "abfrage.sql": q}, CODE_ZEIT)
        if p["zeitlimit"]:
            return bewertung(0, MASCHINE, grund=f"SQLite: Zeitlimit {CODE_ZEIT} s")
        out = json.loads((p["stdout"].strip().splitlines() or ["{}"])[-1])
    except NichtGemessen as e:
        return bewertung(None, MASCHINE, grund=f"nicht gemessen: {e}")
    except ValueError:
        out = {}
    if "fehler" in out:
        return bewertung(0, MASCHINE, grund=f"SQLite: {out['fehler']}")
    if "zeilen" not in out:
        return bewertung(None, MASCHINE, grund="nicht gemessen: die Abfrage lief nicht zu Ende: " + p["stderr"].strip()[-300:])
    rows = out["zeilen"]

    def rund(rs):
        return [[round(v, 1) if isinstance(v, float) else v for v in r] for r in rs]
    got, want = rund(rows), rund(a["soll"])
    if got == want:
        return bewertung(1, MASCHINE, zeilen=got)
    return bewertung(0.5 if sorted(map(str, got)) == sorted(map(str, want)) else 0, MASCHINE, zeilen=got[:10], soll=want)


# --- JSON answers -----------------------------------------------------------

def json_felder(a: dict, antwort: str, **_) -> dict:
    try:
        j = json_aus(antwort)
        if not isinstance(j, dict):
            raise ValueError("kein Objekt")
    except ValueError as e:
        return bewertung(0, MASCHINE, grund=f"kein lesbares JSON: {e}")
    erg = {}
    for p in a["pruefungen"]:
        v = j.get(p["feld"])
        text = norm(" ".join(map(wert, v)) if isinstance(v, list) else v)   # a list's dates as ISO days
        if "in" in p:
            try:
                erg[p["name"]] = int(v) in p["in"]
            except (TypeError, ValueError):
                erg[p["name"]] = False
        elif "muster" in p:
            erg[p["name"]] = bool(v) and re.search(p["muster"], str(v), re.I) is not None
        elif "enthaelt" in p:
            erg[p["name"]] = all(norm(w) in text for w in p["enthaelt"])
        elif "gleich" in p:
            erg[p["name"]] = gleich(v, p["gleich"], p.get("oder") or [])
        elif "zahl" in p:
            got = betrag(v)
            erg[p["name"]] = got is not None and abs(got - p["zahl"]) < 0.005
        else:
            erg[p["name"]] = bool(v) and not any(norm(w) in text for w in p["enthaelt_keins"])
    return bewertung(sum(erg.values()) / len(erg), MASCHINE, pruefungen=erg)


def wert(v) -> str:
    """one value as it is compared: a date as its ISO day, anything else normalized (case, dots, dashes)"""
    return datum(v) or norm(v)


def gleich(v, soll, oder: list) -> bool:
    """a list: the same set of values, nothing missing and nothing more; one value: it, or one of oder"""
    if isinstance(soll, list):
        return isinstance(v, list) and {wert(x) for x in v} == {wert(x) for x in soll}
    return v is not None and not isinstance(v, (list, dict)) and wert(v) in {wert(x) for x in [soll, *oder]}


def termine(a: dict, antwort: str, **_) -> dict:
    try:
        j = json_aus(antwort)
        ts = j.get("termine") if isinstance(j, dict) else j
        got = {(datum(t.get("datum")), re.sub(r"^(\d):", r"0\1:", str(t.get("uhrzeit") or "").strip())[:5]) for t in ts}
    except (ValueError, TypeError, AttributeError) as e:
        return bewertung(0, MASCHINE, grund=f"kein lesbares JSON: {e}")
    soll = {tuple(s) for s in a["soll"]}
    richtig, falsch = got & soll, got - soll
    return bewertung((len(richtig) - len(falsch)) / len(soll), MASCHINE, richtig=sorted(richtig), falsch=sorted(map(str, falsch)),
                     fehlt=sorted(soll - got))


def fakten(a: dict, antwort: str, **_) -> dict:
    text = (antwort or "").strip()
    erg = {name: re.search(m, text, re.I | re.S) is not None for name, m in a["fakten"]}
    woerter = len(re.findall(r"\S+", text))
    erg[f"höchstens {a['max_woerter']} Wörter"] = 0 < woerter <= a["max_woerter"]
    return bewertung(sum(erg.values()) / len(erg), MASCHINE, pruefungen=erg, woerter=woerter)


def menschen(a: dict, antwort: str, **_) -> dict:
    """a message for the owner (#1478): the rules of the skill schreib-fuer-menschen a machine can check
    (lesbar.py), and the facts it must still carry; each one point"""
    text = (antwort or "").strip()
    erg = lesbar.befunde(text, frage=a.get("frage", False))
    erg.update({name: re.search(m, text, re.I | re.S) is not None for name, m in a["fakten"]})
    return bewertung(sum(erg.values()) / len(erg), MASCHINE, pruefungen=erg)


# --- the game, in the headless browser -------------------------------------

BILDER = ("start", "5s", "eingabe")     # blick.mjs's three screenshots: right after the start, 5 s later, after the input


def spiel_pruefen(html: Path, png: Path, art: str = "asteroid") -> dict:
    """spiel.mjs on one file, in the sandbox (the page, the script and its public half blick.mjs copied into its
    folder, the screenshots fetched back: the last one to png, the three of flipper and voxel beside it as
    <png's stem>-start.png, -5s.png, -eingabe.png): its JSON, or {"ok": False, "error": why}. art: the look
    (asteroid, flipper, voxel; spiel.mjs)"""
    if not (BROWSER / "node_modules" / "playwright").exists():
        return {"ok": False, "error": f"kein Browser unter {BROWSER}"}
    env = {"PLAYWRIGHT_BROWSERS_PATH": str(BROWSER / "ms-playwright"), "MODELLTEST_BROWSER": str(BROWSER)}
    zeit = 180 if art == "asteroid" else 480     # a WebGL world in the software renderer draws slowly
    try:
        p = ausfuehren(["node", "spiel.mjs", json.dumps({"file": "/arbeit/spiel.html", "out": "/arbeit/spiel.png", "art": art})],
                       {"spiel.mjs": (HERE / "spiel.mjs").read_bytes(), "blick.mjs": (HERE / "blick.mjs").read_bytes(),
                        "spiel.html": html.read_bytes()}, zeit,
                       holen=["spiel.png", *(f"bild-{b}.png" for b in BILDER)], env=env)
    except (NichtGemessen, OSError) as e:
        return {"ok": False, "error": str(e)}
    if p["zeitlimit"]:
        return {"ok": False, "error": f"der Browser antwortet nicht: Zeitlimit {zeit} s"}
    try:
        got = json.loads((p["stdout"].strip().splitlines() or [""])[-1])
    except ValueError:
        return {"ok": False, "error": f"der Browser startet nicht (exit {p['code']}): {(p['stderr'] or p['stdout']).strip()[-300:]}"}
    if not isinstance(got, dict):
        return {"ok": False, "error": "der Browser gab kein Objekt zurück"}
    if "spiel.png" in p["dateien"]:
        png.write_bytes(p["dateien"]["spiel.png"])
        got["screenshot"] = str(png.resolve())
    else:
        got.pop("screenshot", None)
    bilder = {}
    for b in BILDER:
        if f"bild-{b}.png" in p["dateien"]:
            f = png.with_name(f"{png.stem}-{b}.png")
            f.write_bytes(p["dateien"][f"bild-{b}.png"])
            bilder[b] = str(f.resolve())
    got["bilder"] = bilder
    return got


def spiel_urteil(got: dict) -> dict:
    """the checks of one look (spiel.mjs says how each is measured): the asteroid game's seven, the
    pinball's and the voxel world's (spiele_urteil)"""
    if not got.get("ok"):
        return bewertung(None, MASCHINE, grund="nicht gemessen: " + str(got.get("error")))
    if got.get("art") in ("flipper", "voxel"):
        return spiele_urteil(got)
    checks = {
        "lädt ohne Fehler": not got["errors"],
        "Startbildschirm verlassen": got["startbild_verlassen"],
        "Leinwand füllt den Bildschirm": got["canvas"]["breite"] >= 0.9 and got["canvas"]["flaeche"] >= 0.5,
        "bewegt sich von selbst": got["bewegt"],
        "vier Knöpfe unten": got["knoepfe"] >= 4 or (got["knoepfe_auf_leinwand"] and got["reagiert"] and got["laeuft_weiter"]),
        "Knöpfe lösen etwas aus": got["reagiert"],
        "läuft nach dem Tippen weiter": got["laeuft_weiter"],
    }
    return bewertung(sum(checks.values()) / len(checks), MASCHINE, pruefungen=checks, fehler=got["errors"][:5],
                     **{k: got[k] for k in ("canvas", "knoepfe", "ziele", "wirkt", "bewegung", "danach", "gespielt", "nochStart")}, bild=got.get("screenshot"))


SEITE_ABSTAND_S = 3        # the voxel task's contract: at most one call per faction this often (suiten/spiele.py)
KERN_DECKEL = 0.1          # a game whose core fails scores at most this, machine and judge together (owner 2026-12-10)


def gewichtet(checks: dict) -> float:
    """checks {name: (passed, weight)}: the weighted share passed"""
    return sum(w for ok, w in checks.values() if ok) / sum(w for _, w in checks.values())


def spiele_urteil(got: dict) -> dict:
    """the suite spiele's machine checks: the pinball (flipper) and the voxel world with its agents (voxel).

    The core is a gate (owner 2026-12-10, after the first runs: a black screen with one cube and a pinball that
    opened on „Spiel vorbei“ scored 40 and 54 %): its checks (blick.mjs, kernUrteil) weigh most, and if one of
    them fails, the machine's points and the whole task's (spiel) are at most KERN_DECKEL. What any page passes — it loads without an
    error, its canvas fills the screen, it left a start screen — counts little."""
    fuellt = got["canvas"]["breite"] >= 0.9 and got["canvas"]["flaeche"] >= 0.5
    kern = got["kern"]["urteil"]
    if got["art"] == "flipper":
        rest = {
            "linker Flipper reagiert": (got["links"], 0.5),
            "rechter Flipper reagiert": (got["rechts"], 0.5),
            "Pfeiltasten am Rechner": (got["tasten"], 1),
            "läuft nach dem Spielen weiter": (got["laeuft_weiter"], 1),
            "Startbildschirm verlassen": (got["startbild_verlassen"], 0.5),
            "lädt ohne Fehler": (not got["errors"], 0.5),
            "Leinwand füllt den Bildschirm": (fuellt, 0.25),
        }
        gewicht = {"startet nicht im Spielende": 2, "die Kugel kommt ins Spiel und bewegt sich": 3, "der ganze Tisch ist zu sehen": 3}
        extra = {k: got[k] for k in ("canvas", "knoepfe", "bewegung", "danach", "gespielt", "nochStart")}
    else:
        ag = got["agent"]
        grenze = int(ag["dauer_normal_s"] // SEITE_ABSTAND_S) + 1
        rest = {
            "Ziehen bewegt die Ansicht": (got["ziehen"]["wirkt"], 1.5),
            "fragt ./agent nach dem Vertrag (POST, fetch, zwei Seiten oder mehr)":
                (ag["gueltig"] > 0 and ag["ungueltig"] == 0 and ag["post"] and ag["per_fetch"] > 0 and len(ag["seiten"]) >= 2, 1.5),
            "hält die Grenzen (nie zwei offen, höchstens alle 3 s je Seite)":
                (ag["gueltig"] > 0 and ag["max_offen"] <= 1 and all(n <= grenze for n in ag["je_seite_normal"].values()), 1),
            "zeigt die Begründung des Modells": (got["begruendung_sichtbar"], 1),
            "ein geänderter Prompt gilt beim nächsten Aufruf": (ag["prompt_wirkt"], 1),
            "läuft weiter, wenn der Endpunkt hängt (und fragt nach dem Zeitlimit neu)":
                (got["langsam_bewegt"] and not got["errors_spaeter"] and any(n >= 2 for n in ag["langsam_je_seite"].values()), 1),
            "läuft weiter, wenn der Endpunkt Fehler meldet": (got["fehler_bewegt"] and not got["errors_spaeter"], 1),
            "zeichnet mit WebGL": (got["webgl"], 0.5),
            "lädt ohne Fehler": (not got["errors"], 0.5),
            "3D-Ansicht füllt den Bildschirm": (fuellt, 0.25),
        }
        gewicht = {"die Welt ist zu sehen (viele Würfel, mehrere Seiten)": 3, "die Simulation läuft von selbst": 3,
                   "das HUD zeigt Zahlen, die sich ändern": 2}
        extra = {k: got[k] for k in ("canvas", "kontexte", "bewegung", "ziehen", "agent", "gespielt", "nochStart")}
        extra["fehler_danach"] = got["errors_spaeter"][:5]
    checks = {**{n: (bool(kern.get(n)), w) for n, w in gewicht.items()}, **rest}
    anteil, fehlt = gewichtet(checks), [n for n in gewicht if not kern.get(n)]
    if fehlt:
        extra.update(anteil=round(anteil, 4), gedeckelt=f"der Kern fehlt ({', '.join(fehlt)}): höchstens {KERN_DECKEL:g}")
    return bewertung(min(anteil, KERN_DECKEL) if fehlt else anteil, MASCHINE, kern={n: bool(kern.get(n)) for n in gewicht},
                     pruefungen={n: ok for n, (ok, _) in checks.items()}, gewichte={n: w for n, (_, w) in checks.items()},
                     messung={k: v for k, v in got["kern"].items() if k != "urteil"}, fehler=got["errors"][:5], **extra,
                     bild=got.get("screenshot"), bilder=got.get("bilder") or {})


BEIDE = "beide"     # a game of the suite spiele: half the machine's points, half the judge's


def spiel(a: dict, antwort: str, ablage: Path | None = None, stamm: str = "", namen=(), **_) -> dict:
    """the game in the browser; a task with a rubric (muss, nicht: the suite spiele) is also judged blind, on its
    source and on the three screenshots of the machine's run (BILD_RUBRIK), and its points are half the machine's,
    half the judge's (wie: beide; a judge out of form: offen). A failed core (spiele_urteil) caps both at
    KERN_DECKEL."""
    srcs = bloecke(antwort, ("html", "htm"))
    if not srcs:
        return bewertung(0, MASCHINE, grund="kein HTML-Block")
    ablage = ablage or Path(tempfile.mkdtemp())
    name = stamm or f"{a.get('suite', 'spiel')}-{a['id']}"
    html = ablage / f"{name}.html"
    html.write_text(srcs[-1])
    m = spiel_urteil(spiel_pruefen(html, ablage / f"{name}.png", a.get("pruefung") or "asteroid"))
    if not a.get("muss") or m["punkte"] is None:
        return m
    kern = m["details"].get("kern") or {}
    bilder = [(b, Path(p)) for b, p in (m["details"].get("bilder") or {}).items()]
    r = rubrik(a, f"```html\n{srcs[-1]}\n```", namen=namen, bilder=bilder)
    m["details"]["richter"] = {"punkte": r["punkte"], **r["details"]}
    m["details"]["maschine"] = m["punkte"]
    if r["punkte"] is None:
        return dict(m, punkte=None, wie=BEIDE)
    punkte = (m["punkte"] + r["punkte"]) / 2
    if kern and not all(kern.values()):
        m["details"]["gedeckelt"] = f"der Kern fehlt ({', '.join(n for n, ok in kern.items() if not ok)}): höchstens {KERN_DECKEL:g}"
        punkte = min(punkte, KERN_DECKEL)
    return dict(m, punkte=round(punkte, 4), wie=BEIDE)


# --- the judge --------------------------------------------------------------

RICHTER_SYSTEM = ("Du bist ein strenger, fairer Prüfer. Du bewertest die Antwort eines anonymen Sprachmodells auf eine Aufgabe "
                  "nach einer Rubrik. Du kennst das Modell nicht und rätst es nicht. Bewerte nur, was dasteht; eine Rubrik-Zeile "
                  "ist erfüllt, wenn die Antwort sie inhaltlich trifft, auch mit anderen Worten. Antworte nur mit JSON.")

# What the judge reads off the game's screenshots (owner 2026-12-10: the judge saw nothing of what a person sees; the
# machine's three pictures, blick.mjs: right after the start, 5 s later, after a tap or a drag). Half the judge's points.
BILD_RUBRIK = {
    "voxel": ["Auf den Bildern ist eine 3D-Welt aus vielen Würfeln zu sehen, in mehreren Farben (mehrere Seiten), mit Licht und Tiefe; "
              "nicht ein leerer oder fast leerer Bildschirm.",
              "Zwischen dem ersten und dem zweiten Bild hat sich die Welt sichtbar verändert, und Zahlen im HUD (Tick, Bevölkerung, "
              "Geburten …) sind andere.",
              "Statistik, Prompts und Begründungen sind auf Handygröße lesbar und lassen die Welt sichtbar; nach dem Ziehen zeigt das "
              "dritte Bild die Welt aus einem anderen Blickwinkel."],
    "flipper": ["Der ganze Tisch ist zu sehen, von oben bis zu den beiden Flippern unten, nichts auf Handygröße abgeschnitten.",
                "Das Spiel beginnt nicht mit seinem Ende („Spiel vorbei“, „Game over“); eine Kugel ist im Spiel und steht auf den Bildern "
                "an verschiedenen Stellen.",
                "Punkte und verbleibende Kugeln stehen sichtbar oben; nichts verlangt eine Tastatur (kein Hinweis, der auf dem Handy "
                "nur eine Taste nennt); der Tisch sieht schön und eigen aus."],
}
BILD_TEXT = {"start": "gleich nach dem Start (und einem Tipp in die Mitte)", "5s": "5 Sekunden später, ohne Eingabe",
             "eingabe": "nach der Eingabe (Flipper: linke und rechte Hälfte gehalten; Welt: einmal quer gezogen)"}
# the judge with pictures: the same Claude Code, the question and the pictures as one stream-json message, still
# without any tool (it reads nothing but what it is given)
RICHTER_BILD_BEFEHL = ("claude -p --input-format stream-json --output-format stream-json --verbose --tools '' "
                       "--no-session-persistence --strict-mcp-config")


def blind(text: str, namen: list[str]) -> str:
    """the answer with the model's own names (its id, label, short name) replaced by „Modell A“; not the
    families' words: a case may be about them (the log's llama.service, the Claude lane)"""
    pat = [re.escape(n) for n in sorted(set(namen), key=len, reverse=True) if n and len(n) > 2]
    return re.sub("|".join(pat), "Modell A", text or "", flags=re.I) if pat else (text or "")


def richter_frage(a: dict, antwort: str, bild: list[str] | None = None) -> str:
    muss = "\n".join(f"M{i}: {t}" for i, t in enumerate(a["muss"], 1))
    nicht = "\n".join(f"N{i}: {t}" for i, t in enumerate(a["nicht"], 1))
    form = {"muss": {f"M{i}": {"erfuellt": True, "grund": "…"} for i in range(1, len(a["muss"]) + 1)},
            "nicht": {f"N{i}": {"verletzt": False, "grund": "…"} for i in range(1, len(a["nicht"]) + 1)}}
    teil_bild = ""
    if bild:
        form["bild"] = {f"B{i}": {"erfuellt": True, "grund": "…"} for i in range(1, len(bild) + 1)}
        teil_bild = ("\n\n## Rubrik: was die Bildschirmfotos zeigen müssen\n\nNach der Antwort folgen Bildschirmfotos der Seite in "
                     "einem Browser auf Handygröße (390 × 844), so wie ein Mensch sie sieht. Bewerte B1 … nur nach den Bildern, "
                     "nicht nach dem Quelltext: was nicht auf den Bildern ist, ist nicht da.\n\n"
                     + "\n".join(f"B{i}: {t}" for i, t in enumerate(bild, 1)))
    form["gesamt"] = "ein Satz"
    return (f"{RICHTER_SYSTEM}\n\n## Aufgabe an das Modell\n\n{a['prompt']}\n\n## Referenzlösung (vom Besitzer, nicht vom Modell)\n\n{a['referenz']}\n\n"
            f"## Rubrik: muss enthalten\n\n{muss}\n\n## Rubrik: darf nicht\n\n{nicht}{teil_bild}\n\n"
            f"## Antwort von Modell A\n\n<antwort>\n{antwort}\n</antwort>\n\n"
            f"Antworte nur mit diesem JSON, für jede Zeile der Rubrik:\n{json.dumps(form, ensure_ascii=False)}")


def richter_lesen(a: dict, out: str, n_bild: int = 0) -> tuple[dict, str]:
    """(the verdict, the judge's model) from the command's output: Claude Code's JSON envelope (one object, or
    stream-json's lines, of which the result's counts) or the bare reply"""
    modell = ""
    for zeile in reversed([out, *out.splitlines()] if "\n" in out.strip() else [out]):
        try:
            env = json.loads(zeile)
        except ValueError:
            continue
        if isinstance(env, dict) and "result" in env:
            out, modell = env["result"], ",".join(sorted((env.get("modelUsage") or {}).keys()))
            break
    v = json_aus(out)
    if not isinstance(v, dict):
        raise ValueError("das Urteil ist kein Objekt")
    # only the rubric's own lines, each as {feld: bool, grund}: a judge may add a stray key or answer a line with a bare
    # string or bool (Bonsai's games, 2026-12-10: a string under „nicht“ crashed the count, and the run went unscored)
    for teil, zeichen, feld, n in (("muss", "M", "erfuellt", len(a["muss"])), ("nicht", "N", "verletzt", len(a["nicht"])),
                                   ("bild", "B", "erfuellt", n_bild)):
        roh = v.get(teil) or {}
        if not isinstance(roh, dict):
            raise ValueError(f"„{teil}“ im Urteil ist kein Objekt")
        sauber = {}
        for i in range(1, n + 1):
            x = roh.get(f"{zeichen}{i}")
            if isinstance(x, bool):
                x = {feld: x}
            if not isinstance(x, dict) or not isinstance(x.get(feld), bool):
                raise ValueError(f"{zeichen}{i} fehlt im Urteil")
            sauber[f"{zeichen}{i}"] = {feld: x[feld], "grund": str(x.get("grund") or "")}
        v[teil] = sauber
    return v, modell


def bild_nachricht(frage: str, bilder: list) -> str:
    """the question and the pictures as one user message of stream-json (Claude Code's --input-format)"""
    inhalt = [{"type": "text", "text": frage}]
    for name, pfad in bilder:
        inhalt.append({"type": "text", "text": f"Bild {name}: {BILD_TEXT.get(name, name)}"})
        inhalt.append({"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                   "data": base64.b64encode(Path(pfad).read_bytes()).decode()}})
    return json.dumps({"type": "user", "message": {"role": "user", "content": inhalt}}) + "\n"


def rubrik(a: dict, antwort: str, namen=(), bilder=(), **_) -> dict:
    """judged blind by the judge command; two tries, then not judged (None), never zero. bilder [(name, png)]: the
    game's screenshots, judged against BILD_RUBRIK of its look; then the source's rubric is half the points and
    the pictures the other half"""
    bilder = [(n, p) for n, p in bilder if Path(p).is_file()]
    bild = BILD_RUBRIK.get(a.get("pruefung") or "") if bilder else None
    frage, grund = richter_frage(a, blind(antwort, list(namen)), bild), ""
    if bild:
        befehl = os.environ.get("WERKSTATT_MODELLTEST_RICHTER_BILD") or RICHTER_BILD_BEFEHL
        eingabe = bild_nachricht(frage, bilder)
    else:
        befehl = os.environ.get("WERKSTATT_MODELLTEST_RICHTER") or RICHTER_BEFEHL
        eingabe = frage
    env = {k: v for k, v in os.environ.items() if k != "MODEL_KEY"}
    for _ in range(2):
        try:
            p = subprocess.run(shlex.split(befehl), input=eingabe, capture_output=True, text=True, timeout=600,
                               env=env, cwd=tempfile.gettempdir())
            if p.returncode != 0:
                raise ValueError(f"exit {p.returncode}: {(p.stderr or p.stdout).strip()[-200:]}")
            v, modell = richter_lesen(a, p.stdout, len(bild or ()))
        except (OSError, ValueError, subprocess.TimeoutExpired) as e:
            grund = str(e)[:300]
            continue
        erfuellt = sum(1 for x in v["muss"].values() if x.get("erfuellt") is True)
        verletzt = sum(1 for x in v["nicht"].values() if x.get("verletzt") is True)
        punkte = (erfuellt - verletzt) / len(a["muss"])
        extra = {}
        if bild:
            gesehen = sum(1 for i in range(1, len(bild) + 1) if v["bild"][f"B{i}"].get("erfuellt") is True)
            extra = {"bild": v["bild"], "bilder": [n for n, _ in bilder], "quelltext": round(max(0.0, punkte), 4),
                     "auf_den_bildern": round(gesehen / len(bild), 4)}
            punkte = (max(0.0, punkte) + gesehen / len(bild)) / 2
        return bewertung(punkte, RICHTER, muss=v["muss"], nicht=v["nicht"], gesamt=v.get("gesamt", ""),
                         richter=modell or befehl.split()[0], **extra)
    return bewertung(None, RICHTER, grund="nicht bewertet: der Richter antwortete nicht in seiner Form (" + grund + ")")


def haushalt(a: dict, antwort: str, **kw) -> dict:
    """the suite haushalt: a conversation's result, scored by bote_pruefen.py"""
    import bote_pruefen
    return bote_pruefen.haushalt(a, antwort, **kw)


ARTEN = {"code": code, "zahl": zahl, "scan": scan, "units": units, "sql": sql, "json": json_felder, "termine": termine,
         "fakten": fakten, "spiel": spiel, "rubrik": rubrik, "menschen": menschen,
         "haushalt": haushalt}


def pruefen(a: dict, antwort: str, **kw) -> dict:
    return ARTEN[a["art"]](a, antwort, **kw)

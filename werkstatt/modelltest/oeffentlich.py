#!/usr/bin/env python3
"""The task's own check, which the model may run in its folder as often as it
likes (werkstatt modelltest --modus agent): `python3 pruefe.py`. It knows only
the public part (aufgabe.json beside it): a few visible test cases, the shape
an answer must have, a game as a person sees it (blick.mjs: the game's core,
three screenshots in the folder, what the game told in its console as
log.txt). The scoring cases and the rubric are not in the folder. Every call
is noted in .pruefungen.jsonl (time, green or red; for a game its core, its
log's verdict and when erwartung.md and spiel.html were written) so the result
can say whether the model found a failure and fixed it, and whether it wrote
its expectations before it built."""
import hashlib, json, os, re, sqlite3, subprocess, sys, time
from pathlib import Path

HIER = Path(__file__).resolve().parent
ORDNER = HIER.parent


def code(a):
    f = ORDNER / a["datei"]
    if not f.exists():
        return False, f"{a['datei']} fehlt."
    faelle, lines = a.get("faelle") or [], []
    harness = f.read_text() + "\n\nimport json as _j\n_r = []\nfor _s in %r:\n    try:\n        exec(_s, dict(globals()))\n" \
        "        _r.append('ok')\n    except BaseException as _e:\n        _r.append(type(_e).__name__ + ': ' + str(_e)[:200])\n" \
        "print('@@' + _j.dumps(_r))\n" % (faelle,)
    p = subprocess.run([sys.executable, "-I", "-c", harness], capture_output=True, text=True, timeout=20, cwd=ORDNER)
    out = [x for x in p.stdout.splitlines() if x.startswith("@@")]
    if not out:
        return False, "Die Datei läuft nicht:\n" + (p.stderr.strip()[-1500:] or "ohne Ausgabe")
    erg = json.loads(out[-1][2:])
    for src, r in zip(faelle, erg):
        lines.append(("ok    " if r == "ok" else "FEHLER ") + src.replace("\n", " ⏎ ")[:200] + ("" if r == "ok" else "\n       " + r))
    ok = all(r == "ok" for r in erg)
    return ok, ("\n".join(lines) or "Die Datei läuft ohne Fehler (keine sichtbaren Testfälle).") + \
        "\nHinweis: bewertet wird mit weiteren, hier nicht sichtbaren Testfällen."


def zahl(a):
    t = (ORDNER / "antwort.md").read_text() if (ORDNER / "antwort.md").exists() else ""
    m = re.findall(r"Antwort:\s*[*_]*\s*([−-]?\s?[\d.,]*\d)", t)
    return bool(m), f"Gefunden: Antwort: {m[-1]}" if m else "antwort.md fehlt oder hat keine Zeile 'Antwort: <Zahl>'."


def json_form(a):
    f = ORDNER / "antwort.json"
    try:
        j = json.loads(f.read_text())
    except (OSError, ValueError) as e:
        return False, f"antwort.json ist kein gültiges JSON: {e}"
    fehlt = [k for k in a.get("schluessel") or [] if not isinstance(j, dict) or k not in j]
    return not fehlt, "Gültiges JSON" + (f", es fehlen die Schlüssel: {', '.join(fehlt)}" if fehlt else ", alle Schlüssel da.")


def units(a):
    files = sorted(p for p in ORDNER.iterdir() if p.suffix in (".container", ".service", ".timer", ".network", ".volume"))
    if not files:
        return False, "Keine Unit-Datei (*.container, *.service, *.timer) im Ordner."
    lines, ok = [], True
    for f in files:
        sec, secs = None, {}
        for i, raw in enumerate(f.read_text().splitlines(), 1):
            s = raw.strip()
            if not s or s[0] in "#;":
                continue
            if m := re.fullmatch(r"\[([^\]]+)\]", s):
                sec = m.group(1)
                secs.setdefault(sec, [])
            elif "=" in s and sec:
                secs[sec].append(s.split("=", 1)[0].strip())
            else:
                ok = False
                lines.append(f"{f.name}:{i}: weder [Abschnitt] noch Schlüssel=Wert: {s[:80]}")
        lines.append(f"{f.name}: " + "; ".join(f"[{k}] {', '.join(v)}" for k, v in secs.items()))
    return ok, "\n".join(lines)


def sql(a):
    f = ORDNER / "abfrage.sql"
    if not f.exists():
        return False, "abfrage.sql fehlt."
    db = sqlite3.connect(":memory:")
    db.executescript(a["beispiel"])
    db.execute("PRAGMA query_only = 1")
    try:
        cur = db.execute(f.read_text().strip().rstrip(";"))
        rows = cur.fetchall()
    except (sqlite3.Error, sqlite3.Warning) as e:
        return False, f"SQLite: {e}"
    kopf = [d[0] for d in cur.description or []]
    return True, "Auf den Beispieldaten (nicht den Daten der Bewertung):\n" + " | ".join(kopf) + "\n" + "\n".join(map(str, rows[:20]))


def text(a):
    f = ORDNER / "antwort.md"
    if not f.exists() or not f.read_text().strip():
        return False, "antwort.md fehlt oder ist leer."
    n = len(re.findall(r"\S+", f.read_text()))
    return True, f"antwort.md: {n} Wörter."


def spiel(a):
    """the page as a person sees it: blick.mjs (beside this file, the public half of the scoring's check) opens it
    in the Werkstatt's headless Chromium at phone size, taps and drags like a finger, and leaves three screenshots
    in the folder; for voxel it is served with a ./agent that answers in the contract (the scoring also tries a slow
    and a failing one)"""
    f = ORDNER / "spiel.html"
    if not f.exists():
        return False, "spiel.html fehlt."
    art = a.get("art") or "asteroid"
    browser = os.environ.get("WERKSTATT_MODELLTEST_BROWSER") or "/opt/werkstatt/browser"
    env = dict(os.environ, PLAYWRIGHT_BROWSERS_PATH=f"{browser}/ms-playwright", MODELLTEST_BROWSER=browser)
    try:
        p = subprocess.run(["node", str(HIER / "blick.mjs"), json.dumps({"file": str(f), "art": art, "ordner": str(ORDNER)})],
                           capture_output=True, text=True, timeout=170, env=env)
        got = json.loads((p.stdout.strip().splitlines() or ["{}"])[-1])
    except (OSError, subprocess.TimeoutExpired, ValueError) as e:
        return False, f"Der Browser lief nicht zu Ende: {e}"
    if not got.get("ok"):
        return False, f"Der Browser konnte die Seite nicht prüfen: {got.get('error') or (p.stderr or p.stdout).strip()[-800:]}"
    NOTIZ.update(kern=got.get("kern") or {}, protokoll=(got.get("protokoll") or {}).get("urteil") or {})
    return bericht(art, got)


def seite(a):
    """only that the page is there: looking at it is the worker's part (suite skills measures whether it does)"""
    f = ORDNER / "seite.html"
    if not f.exists() or "</html>" not in f.read_text():
        return False, "seite.html fehlt oder ist nicht vollständig."
    return True, "seite.html ist da. Ob sie stimmt, sagt diese Prüfung nicht."


NOTIZ: dict = {}    # what a game's check adds to its line in .pruefungen.jsonl


def datei_stand(name: str) -> dict:
    """a file of the folder as the check saw it: there, when written, its hash (erwartung.md is the model's thesis: it is
    written before the game and stays as it was)"""
    f = ORDNER / name
    try:
        st = os.lstat(f)
        return {"da": True, "mtime": st.st_mtime, "sha": hashlib.sha256(f.read_bytes()).hexdigest()[:16]}
    except OSError:
        return {"da": False}


def punkte_in(text: str) -> list[str]:
    """the items of a markdown list: lines that start with -, *, • or a number"""
    return [z for z in text.splitlines() if re.match(r"\s*(?:[-*•]|\d+[.)])\s+\S", z)]


def erzaehlt(got: dict) -> list[str]:
    """what the game told in its console ([spiel] lines), in words: the log's verdicts, the events, the first and the last
    state, warnings and errors; the whole log is log.txt"""
    pr = got.get("protokoll") or {}
    if not pr:
        return []
    lines = ["Was das Spiel erzählt (console.debug('[spiel]', …), über den ganzen Lauf, "
             f"{pr.get('dauer_s')} s Spielzeit; das ganze Protokoll steht in log.txt):"]
    mess = {"[spiel]-Zeilen als JSON": f"{pr['spiel']} Zeilen, davon {pr['ungueltig']} kein JSON-Objekt mit „ereignis“"
            + "".join(f"\n       {b}" for b in pr.get("ungueltig_beispiele") or []),
            "ein Zustand mindestens jede Sekunde": f"{pr['zustand']} Zeilen „zustand“, die erste nach {pr['erster_zustand_s']} s, "
            f"die längste Pause {pr['luecke_s']} s" if pr["zustand"] else "keine Zeile mit \"ereignis\": \"zustand\"",
            "der Zustand ändert sich und sagt mehr als eine Zahl": f"{pr['felder']} Werte im letzten Zustand, "
            + ("anders als im ersten" if pr["aendert"] else "gleich wie im ersten"),
            "Ereignisse einzeln erzählt": ", ".join(f"{k} {v}×" for k, v in pr["ereignisse"].items()) or "keine"}
    for name, ok in (pr.get("urteil") or {}).items():
        lines.append(f"{ja(ok)}{name}\n       {mess.get(name, '')}")
    if pr.get("erster"):
        lines.append(f"Erster Zustand: {pr['erster'][:300]}")
        lines.append(f"Letzter Zustand: {pr['letzter'][:300]}")
    lines.append(f"Warnungen in der Konsole: {pr['warnungen']}, Fehler: {pr['fehler']}")
    return lines


def schleife() -> list[str]:
    """where the model stands in its loop: its thesis (erwartung.md) and its evaluation (auswertung.md)"""
    e, a = ORDNER / "erwartung.md", ORDNER / "auswertung.md"
    n = len(punkte_in(e.read_text(errors="replace"))) if e.is_file() else 0
    out = [f"{ja(3 <= n <= 6)}erwartung.md: " + (f"{n} Erwartungen" if e.is_file() else
                                                  "fehlt — schreib deine 3 bis 6 Erwartungen, bevor du weiterbaust")]
    if not a.is_file():
        out.append("Noch keine auswertung.md: vergleiche jede Erwartung mit log.txt und den Bildern, dann entscheide.")
    else:
        m = re.findall(r"Entscheidung\s*:\s*\**\s*(fertig|nachbessern)", a.read_text(errors="replace"), re.I)
        out.append("auswertung.md: " + (f"Entscheidung {m[-1].lower()}" if m else "ohne Zeile „Entscheidung: fertig“ oder „… nachbessern“"))
    return out


def ja(ok) -> str:
    return "ok    " if ok else "FEHLT "


def bericht(art: str, got: dict) -> tuple[bool, str]:
    """what the browser saw, in words: the core first (each with what was measured), then the rest"""
    kern, lines = got.get("kern") or {}, ["Der Kern des Spiels (fehlt einer, zählt das Spiel fast nichts):"]
    if art == "flipper":
        k, fb, lk, rk = got["kugel"], got["farben"], got["links"], got["rechts"]
        mess = {"startet nicht im Spielende": f"gelesen auf Seite und Leinwand: {got['ende']!r}" if got.get("ende")
                else "kein „Spiel vorbei“ oder „Game over“ zu lesen",
                "die Kugel kommt ins Spiel und bewegt sich": f"ohne Eingabe bewegt: {'ja' if k['bewegt'] else 'nein'}, die bewegte "
                f"Stelle wandert {k['wandert']} px (mindestens 30)" + (" — erst nach einem weiteren Tipp" if k.get("nach_tipp") else ""),
                "der ganze Tisch ist zu sehen": f"gezeichnet auf {round(fb['zeilen'] * 100)} % der Höhe (mindestens 50 %); linke Hälfte "
                f"gehalten: {lk['mit']} Blöcke unten links bewegt, rechte: {rk['mit']} (je mindestens 8, mehr als ohne Halten)"}
    elif art == "voxel":
        fb, hud = got["farben"], got["hud"]
        mess = {"die Welt ist zu sehen (viele Würfel, mehrere Seiten)": f"farbig: {round(fb['bunt'] * 100, 1)} % der Leinwand "
                f"(mindestens 3 %), {fb['farben']} Farben (mindestens 2)",
                "die Simulation läuft von selbst": f"das Bild nach 5 s: {round(got['bewegung'] * 100, 2)} % anders",
                "das HUD zeigt Zahlen, die sich ändern": f"{hud['geaendert']} Zahlen anders nach 5 s (mindestens 2)"}
    else:
        mess = {}
    for name, ok in kern.items():
        lines.append(f"{ja(ok)}{name}" + (f"\n       {mess[name]}" if name in mess else ""))
    fehler = got.get("errors") or []
    lines.append(f"{ja(not fehler)}ohne Fehler in der Konsole" + "".join(f"\n       {e[:200]}" for e in fehler[:5]))
    ok = all(kern.values()) and not fehler
    if art == "voxel":
        ag = got["agent"]
        anruf = ag["aufrufe"] > 0 and ag["gueltig"] == ag["aufrufe"]
        lines.append(f"{ja(anruf)}POST ./agent nach dem Vertrag: {ag['aufrufe']} Aufrufe, {ag['gueltig']} gültig"
                     + "".join(f"\n       {x}" for x in ag["beispiele"]))
        lines.append(f"{ja(got['begruendung_sichtbar'])}die Begründung des Modells steht auf der Seite")
        ok = ok and anruf and got["begruendung_sichtbar"]
    text = got.get("text") or {}
    if text.get("seite") or text.get("gemalt"):
        lines.append("Zu lesen nach 5 s: " + " | ".join(t for t in (text.get("seite", "")[:300], text.get("gemalt", "")[:300]) if t))
    bilder = [Path(b).name for b in (got.get("bilder") or {}).values() if b]
    lines.append("Bildschirmfotos (390 × 844, wie ein Handy): " + ", ".join(bilder) + ". Sieh sie dir an: so sieht es beim Menschen aus.")
    lines += erzaehlt(got) + schleife()
    lines.append("Hinweis: bewertet wird mehr, als hier steht, und ein Richter sieht dieselben drei Bilder, deine Erwartung, "
                 "deine Auswertung und das Protokoll.")
    return ok, "\n".join(lines)


def main() -> int:
    a = json.loads((HIER / "aufgabe.json").read_text())
    ok, text_ = {"code": code, "zahl": zahl, "json": json_form, "units": units, "sql": sql, "text": text, "spiel": spiel, "seite": seite}[a["pruefung"]](a)
    zeile = {"zeit": time.time(), "gruen": ok}
    if a["pruefung"] == "spiel":
        zeile.update(NOTIZ, erwartung=datei_stand("erwartung.md"), spiel=datei_stand("spiel.html"),
                     auswertung=datei_stand("auswertung.md"))
    with open(ORDNER / ".pruefungen.jsonl", "a") as log:
        log.write(json.dumps(zeile, ensure_ascii=False) + "\n")
    print(("GRÜN\n" if ok else "ROT\n") + text_)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

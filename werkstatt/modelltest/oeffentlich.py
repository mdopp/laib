#!/usr/bin/env python3
"""The task's own check, which the model may run in its folder as often as it
likes (werkstatt modelltest --modus agent): `python3 pruefe.py`. It knows only
the public part (aufgabe.json beside it): a few visible test cases, the shape
an answer must have, the page's console. The scoring cases and the rubric are
not in the folder. Every call is noted in .pruefungen.jsonl (time, green or red)
so the result can say whether the model found a failure and fixed it."""
import json, re, sqlite3, subprocess, sys, time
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
    f = ORDNER / "spiel.html"
    if not f.exists():
        return False, "spiel.html fehlt."
    if a.get("art") == "voxel":
        return voxel(f)
    try:
        p = subprocess.run(["laib-app", "look", f"file://{f}", "--phone", "--out", str(ORDNER / "bildschirm.png")],
                           capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, f"Der Browser startete nicht: {e}"
    return p.returncode == 0, (p.stdout + p.stderr).strip()[-2500:] + "\nDas Bildschirmfoto liegt in bildschirm.png."


def voxel(f):
    """the page from a server on loopback with a ./agent that answers in the contract (the scoring also tries a slow
    and a failing one): the console, a screenshot, and what the page sent to ./agent"""
    import http.server, threading
    anrufe = []

    class Seite(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            if self.path.split("?")[0] not in ("/", "/spiel.html"):
                self.send_error(404)
                return
            body = f.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            roh = self.rfile.read(min(n, 1 << 16))
            try:
                j = json.loads(roh)
                ok = isinstance(j, dict) and isinstance(j.get("seite"), str) and isinstance(j.get("prompt"), str) and "lage" in j
            except ValueError:
                j, ok = None, False
            anrufe.append(("ok " if ok else "FEHLER ") + roh.decode(errors="replace")[:160])
            if self.path.split("?")[0] != "/agent":
                self.send_error(404)
                return
            body = json.dumps({"zug": "wachsen", "begruendung": "Öffentliche Prüfung: wachsen."}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Seite)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        p = subprocess.run(["laib-app", "look", f"http://127.0.0.1:{srv.server_port}/spiel.html", "--phone", "--out",
                            str(ORDNER / "bildschirm.png")], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, f"Der Browser startete nicht: {e}"
    finally:
        srv.shutdown()
    agent = (f"POST ./agent: {len(anrufe)} Aufrufe" + ("".join("\n  " + x for x in anrufe[:6]) if anrufe else
             " (keiner, während die Seite offen war)"))
    ok = p.returncode == 0 and bool(anrufe) and all(x.startswith("ok") for x in anrufe)
    return ok, (p.stdout + p.stderr).strip()[-2000:] + "\n" + agent + "\nDas Bildschirmfoto liegt in bildschirm.png."


def main() -> int:
    a = json.loads((HIER / "aufgabe.json").read_text())
    ok, text_ = {"code": code, "zahl": zahl, "json": json_form, "units": units, "sql": sql, "text": text, "spiel": spiel}[a["pruefung"]](a)
    with open(ORDNER / ".pruefungen.jsonl", "a") as log:
        log.write(json.dumps({"zeit": time.time(), "gruen": ok}) + "\n")
    print(("GRÜN\n" if ok else "ROT\n") + text_)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

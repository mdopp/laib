"""What werkstatt modelltest tells its page besides the runs (the app modelltest of mdopp/laib-apps), and the plan it
takes from there (owner 2026-12-09: „gib mir die Möglichkeit die Modelle die ich testen möchte auszuwählen. Und zeige
mir im Frontend die Tests die ausgeführt werden sollen“):

- the task catalogue, with every run it sends: per suite its version and each task's id, title, kind, the brief as the
  model gets it, how it is scored (machine and what, or the judge with its rubric), what its folder holds besides the
  brief (the visible check and the one public case it knows), and what the scoring expects: the hidden cases, the
  truth, the owner's reference (owner 2026-12-10: „fehlen da Anhänge und Antworten?“). The page is an admin's behind
  Authelia and its proxy secret; no worker reads it, and the suites are made up, nothing of a person (DATA.md);
- llama's presets, at a run's start and with the plan (POST /api/modelle), so the page can offer every model of the box;
- `werkstatt modelltest plan`: asks the page for its queue (GET /api/plan, the same key senden uses), runs the next
  item, says „laeuft“, then „fertig“ or „fehler“ with the run's id or the sentence (POST /api/plan/<nr>), and the next,
  until nothing is queued, the GPU is someone else's, or its hours are up. The routine modelltest-plan starts it at
  night, only while nobody holds the GPU and no other test runs."""
import json
import re
import time
import urllib.error
import urllib.request

import agent
import pruefen
import senden

WIE = {"code": "Maschine: Python-Tests in einer Sandbox; ein Fall steht im Ordner, die übrigen sind verdeckt",
       "zahl": "Maschine: die Zahl der Antwort gegen die richtige",
       "scan": "Maschine: wie der Stapel in Dokumente geteilt ist, ihre Felder und ihre Reihenfolge",
       "json": "Maschine: die Felder des JSON, jedes gegen seine verdeckte Prüfung",
       "termine": "Maschine: jeder Termin mit Datum und Uhrzeit",
       "units": "Maschine: die Unit-Dateien, Zeile für Zeile gegen verdeckte Prüfungen",
       "sql": "Maschine: die Zeilen der Abfrage auf verdeckten Daten",
       "fakten": "Maschine: Pflichtangaben im Text und eine Wortgrenze",
       "menschen": "Maschine: Pflichtangaben und die Regeln, wie man für Menschen schreibt (lesbar.py)",
       "spiel": "Maschine: das Spiel im Browser auf Handygröße (verlässt den Start, bewegt sich, vier Knöpfe, kein Skriptfehler); als Karte zählt die Schleife ein Zehntel: erwartung.md vorher, das [spiel]-Protokoll des Spiels, auswertung.md ehrlich zur Messung (ein „fertig“, dem die Messung widerspricht, kostet das ganze Zehntel)",
       "rubrik": "Richter: Claude bewertet blind gegen eine Referenzlösung des Besitzers und diese Rubrik",
       "spiel_flipper": "Halb Maschine, halb Richter. Zuerst der Kern: startet nicht im Spielende, die Kugel kommt per Tipp "
                        "ins Spiel und bewegt sich, der ganze Tisch ist zu sehen; fehlt einer, höchstens 0,1. Dann der Flipper "
                        "im Browser auf Handygröße (beide Flipper per Touch und Pfeiltasten, läuft weiter, kein Skriptfehler), "
                        "dazu Claude blind auf den Quelltext mit dieser Rubrik und auf drei Bildschirmfotos (Start, nach 5 s, "
                        "nach der Eingabe); als Karte zählt die Schleife ein Zehntel: erwartung.md vorher, das [spiel]-Protokoll des Spiels, auswertung.md ehrlich zur Messung (ein „fertig“, dem die Messung widerspricht, kostet das ganze Zehntel)",
       "spiel_voxel": "Halb Maschine, halb Richter. Zuerst der Kern: die Welt ist zu sehen (viele Würfel, mehrere Seiten), "
                      "die Simulation läuft von selbst, die Zahlen im HUD ändern sich; fehlt einer, höchstens 0,1. Dann die "
                      "Welt im Browser auf Handygröße mit einem gespielten ./agent, der erst antwortet, dann hängt, dann "
                      "Fehler meldet (Ziehen dreht, Vertrag und Grenzen, Begründung sichtbar, geänderter Prompt wirkt, läuft "
                      "in jedem Fall weiter), dazu Claude blind auf den Quelltext mit dieser Rubrik und auf drei "
                      "Bildschirmfotos (Start, nach 5 s, nach dem Ziehen); als Karte zählt die Schleife ein Zehntel: erwartung.md vorher, das [spiel]-Protokoll des Spiels, auswertung.md ehrlich zur Messung (ein „fertig“, dem die Messung widerspricht, kostet das ganze Zehntel)",
       "haushalt": "Maschine: was das Gespräch im erfundenen Haus hinterließ (Geräte, Kalender, Liste) und die Antwort"}


def verdeckt(a: dict) -> int | None:
    """how many hidden checks a task has (their content stays in the suite)"""
    if a["art"] == "code":
        return len(a["tests"]) if isinstance(a["tests"], list) else len([z for z in a["tests"].splitlines() if z.strip()])
    for k in ("pruefungen", "fakten"):
        if isinstance(a.get(k), (list, dict)):
            return len(a[k])
    return None


def titel(a: dict) -> str:
    """the task's first sentence, as a title"""
    satz = re.split(r"(?<=[.?!])\s", re.sub(r"\s+", " ", a["prompt"]).strip(), maxsplit=1)[0]
    return satz if len(satz) <= 90 else satz[:89].rstrip() + "…"


NICHT_ERWARTET = ("id", "art", "suite", "prompt", "max_tokens", "nachricht")   # said elsewhere in the entry, or no check


def eintrag(a: dict) -> dict:
    wie = WIE.get(f"{a['art']}_{a['pruefung']}" if a.get("pruefung") else a["art"]) or WIE.get(a["art"], a["art"])
    out = {"id": a["id"], "titel": titel(a), "art": a["art"], "wie": wie,
           "richter": a["art"] == "rubrik" or bool(a.get("muss")), "verdeckt": verdeckt(a),
           # the brief as the model reads it: a card's text, or the Bote's message
           "auftrag": agent.brief(a, agent.ABLAGE[a["art"]][0]) if a["art"] in agent.ABLAGE else a["prompt"],
           # what the scoring holds, as the suite says it: hidden cases, the truth, the reference, the rubric
           "erwartet": {k: v for k, v in a.items() if k not in NICHT_ERWARTET}}
    if a["art"] in agent.ABLAGE:   # a card's folder: the brief is the task's whole input, beside it only the check
        out["ordner"] = {"ergebnis": agent.ABLAGE[a["art"]][0], "pruefe": agent.oeffentlich(a)}
    if a["art"] == "rubrik" or a.get("muss"):
        out["rubrik"] = {"muss": list(a.get("muss") or []), "nicht": list(a.get("nicht") or [])}
        if a["art"] == "spiel" and pruefen.BILD_RUBRIK.get(a.get("pruefung") or ""):   # what the judge reads off the screenshots
            out["rubrik"]["bild"] = list(pruefen.BILD_RUBRIK[a["pruefung"]])
    return out


def katalog(suiten, aufgaben, version) -> dict:
    """{suite: {version, aufgaben: [eintrag]}} for the run's suites, at today's files"""
    return {s: {"version": version(s), "aufgaben": [eintrag(a) for a in aufgaben(s)]} for s in suiten}


def presets(alle: list[dict]) -> list[dict]:
    return [{"id": e.get("id"), "label": e.get("label"), "short": e.get("short"), "household": bool(e.get("household")),
             "ctx": e.get("ctx") or e.get("context_length")} for e in alle if e.get("id")]


def modelle_senden(alle: list[dict]) -> str | None:
    """llama's presets to the page; never raises"""
    try:
        z = senden.ziel()
        return "keine Seite eingerichtet" if z is None or not alle else senden.post(z, "/api/modelle", {"modelle": presets(alle)})
    except Exception as e:   # noqa: BLE001 — the page is a view
        return str(e)[:200]


# --- the plan -------------------------------------------------------------------

ARTEN = ("einfach", "leiter", "leiter_pruefer")


def holen(z: tuple[str, str]) -> list[dict] | str:
    """the page's queue, or why not"""
    req = urllib.request.Request(z[0] + "/api/plan", headers={"Authorization": "Bearer " + z[1]})
    try:
        with urllib.request.urlopen(req, timeout=senden.ZEIT_S) as r:
            d = json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return f"Antwort {e.code}"
    except (OSError, ValueError) as e:
        return str(e)[:200]
    return [p for p in d.get("plan") or [] if isinstance(p, dict)] if isinstance(d, dict) else "kein Plan in der Antwort"


def modell_von(p: dict) -> str:
    """the item as the runner's model name: a plain run, a ladder in one model, a ladder with a checker"""
    m, art, pruefer = str(p.get("modell") or ""), p.get("art"), str(p.get("pruefer") or "")
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", m) or art not in ARTEN:
        raise ValueError(f"unbekannter Eintrag: {m or '?'} ({art})")
    if art == "leiter_pruefer" and not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", pruefer):
        raise ValueError("ein Prüfer fehlt")
    return {"einfach": m, "leiter": f"leiter:{m}", "leiter_pruefer": f"leiter:{m}>{pruefer}"}[art]


def abarbeiten(lauf, gewaehlt, gpu, say=print, stunden: float = 0, clock=time.monotonic) -> int:
    """the queue, item after item: lauf(model, suites, n, nr) runs one and returns its run; gpu() is None while
    nobody holds the GPU, else who does. 0 done (or nothing queued), 1 the page could not be asked, 3 no page"""
    z, t0, n = senden.ziel(), clock(), 0
    if z is None:
        say("Keine Seite eingerichtet (WERKSTATT_MODELLTEST_URL und der Schlüssel fehlen): kein Plan.")
        return 3
    while True:
        liste = holen(z)
        if isinstance(liste, str):
            say(f"Die Seite nennt ihren Plan nicht ({liste}).")
            return 1
        for p in (p for p in liste if p.get("status") == "laeuft" and n == 0):   # left from a run that never ended
            senden.post(z, f"/api/plan/{p.get('nr')}", {"status": "fehler", "satz": "unterbrochen: der Test endete nicht (Werkstatt neu gestartet?)"})
        p = next((p for p in liste if p.get("status") == "geplant"), None)
        if p is None:
            say("Nichts mehr geplant.")
            return 0
        if stunden and clock() - t0 > stunden * 3600:
            say(f"Nach {stunden:g} Stunden kein neuer Test mehr; der Rest bleibt geplant.")
            return 0
        if (wer := gpu()) is not None:
            say(f"Die Grafikkarte ist belegt ({wer}); der Plan wartet auf die nächste Nacht.")
            return 0
        n += 1
        ausfuehren(z, p, lauf, gewaehlt, say)


def ausfuehren(z, p: dict, lauf, gewaehlt, say=print):
    """one item: laeuft, then fertig with the run, or fehler with the sentence; also when it is stopped"""
    ziel, gemeldet = f"/api/plan/{p.get('nr')}", False
    try:
        modell = modell_von(p)
        n = min(5, max(1, int(p.get("wiederholungen") or 1)))
        senden.post(z, ziel, {"status": "laeuft"})
        say(f"Plan {p.get('nr')}: {modell}, {p.get('suite')}, {n}× …")
        erg = lauf(modell, gewaehlt(str(p.get("suite") or "schwer")), n, p.get("nr"))
        satz = None if erg.get("vollstaendig") else erg.get("abbruch") or "nicht vollständig: einige Aufgaben endeten mit einem Fehler"
        senden.post(z, ziel, {"status": "fertig" if satz is None else "fehler", "lauf": erg.get("id"), "satz": satz})
        gemeldet = True
        say(f"Plan {p.get('nr')}: " + ("fertig" if satz is None else f"Fehler: {satz}") + f" ({erg.get('id')})")
    except Exception as e:   # noqa: BLE001 — a refusal or a bad item is the item's end, not the plan's
        satz = str(e)[:300] or type(e).__name__
        senden.post(z, ziel, {"status": "fehler", "satz": satz})
        gemeldet = True
        say(f"Plan {p.get('nr')}: Fehler: {satz}")   # the page's sentence in the log too (2026-12-10: plan 2 said none)
    finally:
        if not gemeldet:   # stopped (SIGTERM): never left „läuft“
            senden.post(z, ziel, {"status": "fehler", "satz": "abgebrochen"})


def gpu_frei(env: dict, http) -> str | None:
    """None while nobody holds the GPU (the household model as always), else who holds it"""
    st, cur = http(env["MODEL_LEASE"])
    if st != 200:
        return f"die Grafikkarte antwortet nicht ({st or cur.get('fehler')})"
    return None if cur.get("state") == "none" else str(cur.get("holder") or cur.get("alias") or "jemand")

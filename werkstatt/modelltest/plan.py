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
  night, only while nobody holds the GPU and no other test runs;
- „Jetzt starten“ (owner 2026-12-11: „Ich kann im Interface leider nicht sagen, dass ein Modell alle Tests JETZT
  durchführen soll.“): an item with `sofort` goes first, and `werkstatt modelltest sofort`, a loop the Werkstatt's
  entrypoint keeps running, asks the page every minute and runs such items at once, in their order, outside the
  night, as soon as no other test runs (sperre.py) and nobody holds the GPU; until then it tells the page why it
  waits (status „geplant“ with the sentence);
- „Entfernen“ (owner 2026-12-11: „Und Modell löschen sollte auch noch möglich sein.“): an item of art „entfernen“
  becomes one Laib card (`laib propose --set services/llama/values.yml:ENTFERNT_<ALIAS>=…`, llama's entry, ADR 0041),
  the page hears its number (status „karte“), and once llama no longer has the model the item is „fertig“ and the
  page gets the presets anew; a card the owner turned down ends it as „fehler“ with that sentence."""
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
       "seite": "Maschine: die Seite im Browser, auf dem Handy und aufgeklappt: zeigt den Stand, nichts ragt hinaus, der Knopf ist zu sehen und wirkt, kein Fehler in der Konsole",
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
ENTFERNEN = "entfernen"   # an item that takes a model off the box: a card, never a run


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


def naechster(liste: list[dict], nur_sofort: bool = False) -> dict | None:
    """the next item to run: „Jetzt starten“ first, in the page's order, then the rest (not with nur_sofort)"""
    geplant = [p for p in liste if p.get("status") == "geplant" and p.get("art") != ENTFERNEN]   # a removal is no run
    return next((p for p in geplant if p.get("sofort")), None) or (None if nur_sofort else next(iter(geplant), None))


def abarbeiten(lauf, gewaehlt, gpu, say=print, stunden: float = 0, clock=time.monotonic, nur_sofort: bool = False) -> int:
    """the queue, item after item: lauf(model, suites, n, nr) runs one and returns its run; gpu() is None while
    nobody holds the GPU, else who does; nur_sofort: only the items of „Jetzt starten“.
    0 done (or nothing queued), 1 the page could not be asked, 3 no page"""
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
        p = naechster(liste, nur_sofort)
        if p is None:
            say("Nichts mehr geplant.")
            return 0
        if stunden and clock() - t0 > stunden * 3600:
            say(f"Nach {stunden:g} Stunden kein neuer Test mehr; der Rest bleibt geplant.")
            return 0
        if (wer := gpu()) is not None:
            say(f"Die Grafikkarte ist belegt ({wer}); " + ("„Jetzt starten“ versucht es in einer Minute wieder." if nur_sofort
                                                           else "der Plan wartet auf die nächste Nacht."))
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


# --- „Jetzt starten“ ------------------------------------------------------------

WARTET_TEST = "Startet, sobald der laufende Test fertig ist ({wer})."
WARTET_GPU = "Startet, sobald die Grafikkarte frei ist (gerade hält sie {wer})."
TAKT_S = 60


def sofort_runde(sperre, lauf, gewaehlt, gpu, fremd, say=print, gesagt: dict | None = None, sleep=time.sleep) -> int:
    """one look of the poller: the page's items of „Jetzt starten“ run now, under the lock, or the page hears why they
    wait (status „geplant“ with the sentence; gesagt: nr → the sentence last sent, sent again only when it changes).
    fremd() is a test's process the lock does not know of (sperre.fremd), looked at twice: a script between two runs.
    Returns how many such items there were."""
    gesagt = {} if gesagt is None else gesagt
    if (z := senden.ziel()) is None:
        return 0
    liste = holen(z)
    if isinstance(liste, str):
        if gesagt.get("seite") != liste:
            say(f"„Jetzt starten“: die Seite nennt ihren Plan nicht ({liste}).")
        gesagt["seite"] = liste
        return 0
    gesagt.pop("seite", None)
    sofort = [p for p in liste if p.get("status") == "geplant" and p.get("sofort")]
    if not sofort:
        return 0
    if not sperre.versuchen():
        grund = WARTET_TEST.format(wer=sperre.halter())
    else:
        try:
            if (f := fremd()) is None:
                sleep(3)
                f = fremd()
            grund = WARTET_TEST.format(wer=f) if f else WARTET_GPU.format(wer=w) if (w := gpu()) is not None else None
            if grund is None:
                say(f"„Jetzt starten“: {len(sofort)} {'Test' if len(sofort) == 1 else 'Tests'} beginnen.")
                abarbeiten(lauf, gewaehlt, gpu, say=say, nur_sofort=True)
                gesagt.clear()
                return len(sofort)
        finally:
            sperre.freigeben()
    for p in sofort:
        if gesagt.get(p.get("nr")) != grund:
            senden.post(z, f"/api/plan/{p.get('nr')}", {"status": "geplant", "satz": grund})
            say(f"Plan {p.get('nr')}: {grund}")
            gesagt[p.get("nr")] = grund
    return len(sofort)


def wache(runde, say=print, sleep=time.sleep, takt: float = TAKT_S, runden: int | None = None):
    """the poller: a look every takt seconds, for ever (runden: only so many, for the tests); a round that fails is
    said and the next one comes"""
    gesagt: dict = {}
    n = 0
    while runden is None or n < runden:
        n += 1
        try:
            runde(gesagt)
        except Exception as e:   # noqa: BLE001 — the poller never ends for one bad look
            say(f"„Jetzt starten“: diese Runde ging schief ({str(e)[:200] or type(e).__name__}); in einer Minute die nächste.")
        sleep(takt)


# --- „Entfernen“ -----------------------------------------------------------------

KARTE = re.compile(r"#(\d+)")


def entfernen_vorschlag(alias: str, label: str) -> list[str]:
    """the one card: llama's removal entry (templates/llama laib.yml ENTFERNT_), its reason for the owner"""
    label = re.sub(r"[\s\"„“]+", " ", label).strip() or alias
    wert = json.dumps({"alias": alias, "label": label}, ensure_ascii=False, separators=(",", ":"))
    schluessel = "ENTFERNT_" + re.sub(r"[^A-Z0-9]", "_", alias.upper())
    grund = (f"Das Modell „{label}“ kommt von der Box, wie du es auf der Seite Modelltest wolltest: seine Dateien machen "
             "Platz auf der Platte, seine Testergebnisse bleiben. Lehnst du ab, bleibt es.")
    return ["propose", grund, "--set", f"services/llama/values.yml:{schluessel}={wert}"]


def entfernen_runde(katalog, laib, say=print) -> int:
    """the page's removals: a new one becomes one card, a card's end ends the item. katalog() is llama's /models list,
    laib(args) runs `laib` and returns (exit, output). Returns how many removals were looked at"""
    if (z := senden.ziel()) is None or isinstance(liste := holen(z), str):
        return 0
    weg = [p for p in liste if p.get("art") == ENTFERNEN and p.get("status") in ("geplant", "karte")]
    if not weg:
        return 0
    alle = {e.get("id"): e for e in katalog()}
    for p in weg:
        ziel, alias = f"/api/plan/{p.get('nr')}", str(p.get("modell") or "")
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,62}", alias):
            senden.post(z, ziel, {"status": "fehler", "satz": f"unbekanntes Modell: {alias or '?'}"})
        elif alias not in alle:
            senden.post(z, ziel, {"status": "fertig", "satz": "Das Modell ist nicht mehr auf der Box."})
            say(f"Plan {p.get('nr')}: {alias} ist von der Box.")
            modelle_senden(list(alle.values()))
        elif alle[alias].get("household"):
            senden.post(z, ziel, {"status": "fehler", "satz": "Das Modell des Haushalts bleibt immer auf der Box."})
        elif p.get("status") == "geplant":
            code, out = laib(entfernen_vorschlag(alias, str(alle[alias].get("label") or alias)))
            if code == 0 and (m := KARTE.search(out)):
                senden.post(z, ziel, {"status": "karte", "karte": int(m.group(1))})
                say(f"Plan {p.get('nr')}: {alias} entfernen, Karte #{m.group(1)}.")
            else:
                satz = next((z_ for z_ in out.splitlines() if z_.strip()), "") or f"laib antwortete mit {code}"
                senden.post(z, ziel, {"status": "fehler", "satz": "Die Karte kam nicht zustande: " + satz[:300]})
                say(f"Plan {p.get('nr')}: Fehler: {satz[:300]}")
        elif str(p.get("karte") or "").isdigit():
            code, out = laib(["inbox", str(p["karte"])])
            try:
                karte = json.loads(out) if code == 0 else {}
            except ValueError:
                karte = {}
            if karte.get("status") == "rejected":
                senden.post(z, ziel, {"status": "fehler", "satz": f"Du hast die Karte #{p['karte']} abgelehnt; das Modell bleibt."})
            elif karte.get("outcome") == "failed":
                senden.post(z, ziel, {"status": "fehler", "satz": f"Die Box konnte Karte #{p['karte']} nicht umsetzen; das Modell bleibt."})
    return len(weg)

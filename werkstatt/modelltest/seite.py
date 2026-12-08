"""The page of the model tests (owner 2026-12-08: „alles mit dem Skill in eine Info-Datei und daraus dann eine HTML
rendern“): seite/index.html rendered from ergebnisse.json (modelltest.ergebnisse), a copy of that file beside it,
and laufend.json, what a run does right now (Fortschritt). The Werkstatt serves the folder read-only at
modelle.<domain> (werkstatt/modellseite.py); the page has one inline script, no external script or font.

On top a ranking per suite (today's version), below it one section per model: what it is, its points per suite
and setting, its strengths and weaknesses by the kind of task. A result at an older version of a suite stands
there marked „ältere Version, nicht direkt vergleichbar“, never in the ranking."""
import html, json, os, re, threading
from datetime import datetime
from pathlib import Path

import metriken

STARK, SCHWACH = 0.75, 0.5          # a kind's mean score per task from which it is a strength, below which a weakness
HERZSCHLAG_S = 30                   # a running test says it is alive this often; the page calls it stalled after 3 minutes


def _neu(p: Path, text: str):
    """written whole or not at all, readable by the server's user (another than the writer)"""
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(p.parent, 0o755)
    except OSError:   # a folder someone else made: its mode is theirs
        pass
    tmp = p.with_name(f".{p.name}.{os.getpid()}.tmp")
    tmp.write_text(text)
    os.chmod(tmp, 0o644)
    tmp.replace(p)


def _e(x) -> str:
    return html.escape("" if x is None else str(x))


def _zahl(x, stellen: int = 1) -> str:
    if x is None:
        return "–"
    return f"{x:,.{stellen}f}".replace(",", " ").replace(".", ",") if isinstance(x, float) else f"{x:,}".replace(",", " ")


def _punkte(r: dict) -> str:
    return f"{r['punkte']:g} ± {r['streuung']:g} / {r['von']}".replace(".", ",")


def _datum(iso: str | None) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%d.%m.%Y %H:%M")
    except (TypeError, ValueError):
        return "?"


def name(c: dict) -> str:
    """a model as the family reads it, short: its preset's short name (or its label without the note in
    brackets), else its id; a route its models"""
    if c.get("route"):
        return " → ".join(c["route"])
    p = c.get("preset") or {}
    return p.get("short") or re.sub(r"\s*\(.*?\)", "", p.get("label") or "") or c["modell"]


def _id(c: dict) -> str:
    """the model's id beside its short name, where the name does not say it (Qwen 4 is three presets)"""
    return "" if c.get("route") or name(c) == c["modell"] else f" <small>{_e(c['modell'])}</small>"


def bedingungen(c: dict) -> str:
    b = c["bedingungen"]
    teile = [b["modus"], f"Denken {b['denken']}" + (f" ({b['aufwand']})" if b.get("aufwand") else ""),
             "mit Websuche" if b["web"] == "an" else "ohne Websuche"]
    if b["skill"] != "–":
        teile.append(b["skill"])
    if c.get("route_denken"):
        teile.append(", ".join(f"{m} denkt {st}" for m, st in c["route_denken"].items()))
    return " · ".join(teile)


def groesse(c: dict) -> str | None:
    """the size as its name says it (35B-A3B, 27B): llama names no parameter count"""
    p = c.get("preset") or {}
    m = re.search(r"(\d+(?:\.\d+)?B(?:-A\d+(?:\.\d+)?B)?)", f"{p.get('datei') or ''} {p.get('label') or ''}", re.I)
    return m.group(1).upper() if m else None


def staerken(c: dict, daten: dict) -> tuple[list[tuple[str, float, int]], list[tuple[str, float, int]]]:
    """(strengths, weaknesses): the kinds of task over its results at today's versions, mean score per task and
    how many tasks; strong from STARK, weak below SCHWACH"""
    art: dict = {}
    for s, rs in c["suiten"].items():
        kinds = {a["id"]: a["kind"] for a in daten["suiten"].get(s, {}).get("aufgaben", [])}
        for r in rs:
            if not r["aktuell"]:
                continue
            for i, d in r["aufgaben"].items():
                if d["mittel"] is not None:
                    art.setdefault(kinds.get(i, i), []).append(d["mittel"])
    werte = sorted(((k, sum(v) / len(v), len(v)) for k, v in art.items()), key=lambda x: -x[1])
    return [w for w in werte if w[1] >= STARK], [w for w in reversed(werte) if w[1] < SCHWACH]


def was_fehlte(b: dict | None) -> list[str]:
    """what a score lacked, in the check's own words: failed checks, failed cases, wrong or missing items, the
    judge's unmet musts and broken don'ts, a reason; [] for a full score or none"""
    if not isinstance(b, dict) or b.get("punkte") == 1.0:
        return []
    d = b.get("details") or {}
    out = [k for k, v in (d.get("pruefungen") or {}).items() if v is False]
    if isinstance(d.get("faelle"), list):
        out.append(f"Tests {d.get('bestanden') or ''} bestanden".replace("  ", " "))
    if "soll" in d and "antwort" in d:
        out.append(f"Antwort {d['antwort']}, richtig {d['soll']}")
    out += [f"falsch: {x}" for x in d.get("falsch") or []] + [f"fehlt: {x}" for x in d.get("fehlt") or []]
    out += [f"{k}: {v.get('grund', '')}" for k, v in (d.get("muss") or {}).items() if isinstance(v, dict) and v.get("erfuellt") is False]
    out += [f"{k}: {v.get('grund', '')}" for k, v in (d.get("nicht") or {}).items() if isinstance(v, dict) and v.get("verletzt") is True]
    if d.get("felder"):
        out.append(f"Felder {d['felder']}")
    if d.get("grund"):
        out.append(str(d["grund"]))
    return [x[:200] for x in out][:8]


def probe(t: dict, modus: str) -> dict:
    """one sample of a task as the page shows it, finished or live: when, how long, tokens read and written and
    their speed, steps, searches, self-repair, the hand-overs with their cost, the score and what it lacked.
    None where the run did not record it (older runs): „–“ on the page"""
    v = metriken.verbrauch(t, modus)
    b = t.get("bewertung") if isinstance(t.get("bewertung"), dict) else None
    return {"suite": t["suite"], "id": t["id"], "probe": t.get("probe", 0),
            "beginn": t.get("beginn") or t.get("von"), "ende": t.get("ende") or t.get("bis"), "zeit_s": t.get("zeit_s"),
            "tokens_lesen": v["prompt"], "tokens_schreiben": v["antwort"], "tokens_denken": v["denken"],
            "lesen_tok_s": v["prefill"], "schreiben_tok_s": v["decode"], "zuege": v["zuege"], "websuchen": t.get("websuchen"),
            "selbst_repariert": t.get("selbst_repariert"), "hops": t.get("hops"),
            "wechsel": [{k: w.get(k) for k in ("von", "nach", "signal", "warten_s", "laden_s", "einlesen_tokens", "einlesen_s")}
                        for w in t.get("wechsel") or []],
            "fehler": t.get("fehler"), "punkte": None if t.get("fehler") or not b else b.get("punkte"),
            "wie": b.get("wie") if b else None, "was_fehlte": was_fehlte(b)}


PROBE_KOPF = ["Aufgabe", "Punkte", "Was fehlte", "Start", "Dauer", "Tokens lesen / schreiben", "tok/s lesen / schreiben",
              "Züge", "Suchen", "selbst repariert", "Weitergereicht"]


def _uhr(t) -> str:
    try:
        return datetime.fromtimestamp(float(t)).strftime("%d.%m. %H:%M")
    except (TypeError, ValueError, OSError):
        return "–"


def _wechsel(ws: list[dict]) -> str:
    return "<br>".join(f"{_e(w['von'])} → {_e(w['nach'])} ({_e(w.get('signal') or '?')}): warten {_e(_zahl(w.get('warten_s')))} s, "
                       f"laden {_e(_zahl(w.get('laden_s')))} s, einlesen {_e(_zahl(w.get('einlesen_tokens')))} Tokens "
                       f"in {_e(_zahl(w.get('einlesen_s')))} s" for w in ws) or "–"


def proben_tabelle(ps: list[dict]) -> str:
    zeilen = []
    for x in ps:
        pk = (f"<span class=r>Fehler</span>" if x["fehler"] else "–" if x["punkte"] is None
              else f"<b class={'g' if x['punkte'] == 1 else 'r' if x['punkte'] == 0 else ''}>{_zahl(float(x['punkte']), 2)}</b>")
        zeilen.append([f"{_e(x['suite'])}/{_e(x['id'])} ({x['probe'] + 1})", pk,
                       _e(x["fehler"]) if x["fehler"] else "<br>".join(_e(f) for f in x["was_fehlte"]),
                       _e(_uhr(x["beginn"])), _e(_zahl(round(x["zeit_s"] / 60, 1)) + " min" if x["zeit_s"] is not None else "–"),
                       f"{_e(_zahl(x['tokens_lesen']))} / {_e(_zahl(x['tokens_schreiben']))}",
                       f"{_e(_zahl(x['lesen_tok_s']))} / {_e(_zahl(x['schreiben_tok_s']))}", _e(_zahl(x["zuege"])),
                       _e(_zahl(x["websuchen"])), {True: "ja", False: "nein"}.get(x["selbst_repariert"], "–"), _wechsel(x["wechsel"])])
    return _tabelle(PROBE_KOPF, zeilen, "proben")


def _tabelle(kopf: list[str], zeilen: list[list[str]], klasse: str = "") -> str:
    th = "".join(f"<th>{_e(k)}</th>" for k in kopf)
    return (f"<div class=weit><table{' class=' + klasse if klasse else ''}><tr>{th}</tr>"
            + "".join("<tr>" + "".join(f"<td data-k='{_e(k)}'>{z}</td>" for k, z in zip(kopf, r)) + "</tr>" for r in zeilen)
            + "</table></div>")


def rangliste(daten: dict, nach: dict) -> str:
    teile = []
    for s, keys in daten["rangliste"].items():
        info = daten["suiten"][s]
        zeilen = []
        for i, k in enumerate(keys, 1):
            c = nach[k]
            r = next(r for r in c["suiten"][s] if r["aktuell"])
            warn = "" if r["vollstaendig"] else " <span class=r>unvollständig</span>"
            zeilen.append([str(i), f"<a href='#{_anker(c)}'>{_e(name(c))}</a>{_id(c)}<br><small>{_e(bedingungen(c))}<br>"
                           f"{_e(r['proben'])} Probe{'n' if r['proben'] != 1 else ''} · {_e(_datum(r['datum']))}</small>{warn}",
                           f"<b>{_e(_punkte(r))}</b>", _e(_zahl(r["decode"] or r["tok_s"])), _e(_zahl(r["zeit_min"]))])
        alt = sum(1 for c in daten["eintraege"] for r in c["suiten"].get(s, []) if not r["aktuell"])
        teile.append(f"<h3>{_e(info['name'])} <small>{len(info['aufgaben'])} Aufgaben · Version {_e(info['version'])}</small></h3>"
                     + (_tabelle(["#", "Modell", "Punkte", "Tok/s", "Min."], zeilen, "rang") if zeilen
                        else "<p class=m>Noch kein Lauf mit dieser Version.</p>")
                     + (f"<p class=m>Dazu {alt} Ergebnis{'se' if alt != 1 else ''} älterer Versionen bei den Modellen unten: "
                        "nicht direkt vergleichbar.</p>" if alt else ""))
    return "".join(teile)


def _anker(c: dict) -> str:
    return "m-" + re.sub(r"[^a-z0-9]+", "-", c["schluessel"].lower()).strip("-")


def abschnitt(gruppe: list[dict], daten: dict) -> str:
    """one model: what it is, then each of its settings with its points per suite and its strengths"""
    c0 = gruppe[0]
    p = c0.get("preset") or {}
    was = []
    if c0.get("route"):
        was.append("Eine Route: jede Karte beginnt beim ersten Modell und geht bei einem Signal an das nächste.")
    elif p:
        was.append(" · ".join(x for x in [
            f"Preset {_e(p.get('id'))}", f"Größe {_e(groesse(c0))}" if groesse(c0) else "", _e(p.get("quant")),
            f"Fenster {p['ctx'] // 1024}k" if p.get("ctx") else "",
            f"vorausgeraten bis {_e(p['draft_max'])}" if p.get("draft_max") else "",
            f"MoE auf der CPU {_e(p['n_cpu_moe'])}" if p.get("n_cpu_moe") else "",
            "Haushaltsmodell" if p.get("household") else ""] if x))
        if p.get("datei"):
            was.append(f"<small>{_e(p['datei'])} ({_e(p.get('hash'))})</small>")
    else:
        was.append("Claude, über die Claude-Spur der Werkstatt (Vergleich, nicht auf der Grafikkarte)."
                   if c0["modell"].startswith("claude") else "Preset nicht aufgezeichnet.")
    teile = [f"<section><h2>{_e(name(c0))} <small>{_e(c0['modell'])}</small></h2><p>{'<br>'.join(was)}</p>"]
    for c in gruppe:
        g = c.get("geschwindigkeit") or {}
        teile.append(f"<h3 id='{_anker(c)}'>{_e(bedingungen(c))}</h3>"
                     f"<p class=m>Schreiben {_e(_zahl(g.get('decode')))} tok/s · Lesen {_e(_zahl(g.get('prefill')))} tok/s"
                     + (f" · vorausgeraten behalten {_e(g['vorausgeraten_behalten'])} %" if g.get("vorausgeraten_behalten") is not None else "")
                     + "</p>")
        zeilen = []
        for s, rs in c["suiten"].items():
            for r in rs:
                hinweis = [] if r["aktuell"] else ["<span class=r>ältere Version, nicht direkt vergleichbar</span>"]
                if not r["vollstaendig"]:
                    hinweis.append("unvollständig" + (f": {_e(r['abbruch'])}" if r.get("abbruch") else ""))
                zeilen.append([_e(daten["suiten"].get(s, {}).get("name", s)) + ("" if r["aktuell"] else f" <small>({_e(r['version'])})</small>"),
                               f"<b>{_e(_punkte(r))}</b>", _e(r["proben"]), _e(_zahl(r["zeit_min"])), _e(_datum(r["datum"])),
                               "<br>".join(hinweis) or "–"])
        teile.append(_tabelle(["Suite", "Punkte", "Proben", "Minuten", "Stand", "Hinweis"], zeilen))
        gut, schwach = staerken(c, daten)
        fmt = lambda ws: ", ".join(f"{_e(k)} ({_zahl(m, 2)}, {n} Aufg.)" for k, m, n in ws) or "–"   # noqa: E731
        teile.append(f"<p><b class=g>Stark:</b> {fmt(gut)}<br><b class=r>Schwach:</b> {fmt(schwach)}</p>")
        teile.append(_einzeln(c, daten))
    return "".join(teile) + "</section>"


def _einzeln(c: dict, daten: dict) -> str:
    """the per-task scores and a route's tables, folded"""
    innen = []
    for s, rs in c["suiten"].items():
        for r in rs:
            kinds = {a["id"]: a["kind"] for a in daten["suiten"].get(s, {}).get("aufgaben", [])}
            zeilen = [[_e(i), _e(kinds.get(i, "")), "–" if d["mittel"] is None else
                       _e(_zahl(d["mittel"], 2) + (f" ({_zahl(d['min'], 2)}–{_zahl(d['max'], 2)})" if d["proben"] > 1 and d["min"] != d["max"] else ""))
                       + (f" <span class=r>{d['fehler']}× Fehler</span>" if d["fehler"] else "")]
                      for i, d in r["aufgaben"].items()]
            innen.append(f"<h4>{_e(daten['suiten'].get(s, {}).get('name', s))}{'' if r['aktuell'] else ' (ältere Version)'}</h4>"
                         + _tabelle(["Aufgabe", "Art", "Punkte"], zeilen)
                         + f"<details><summary>Jede Probe: Zeit, Tokens, Tempo, Wechsel</summary>{proben_tabelle(r.get('einzeln') or [])}</details>")
            for titel, t in (("Merkt das schnelle Modell es selbst?", r.get("kalibrierung")), ("Was ein Wechsel kostet", r.get("wechsel"))):
                if t:
                    innen.append(f"<h4>{_e(titel)}</h4>" + _tabelle(t["kopf"], [[_e(x) for x in z] for z in t["zeilen"]]))
    return f"<details><summary>Je Aufgabe</summary>{''.join(innen)}</details>"


SKRIPT = r"""<script>
(function(){
var box=document.getElementById('jetzt'),erzeugt=Date.parse(box.dataset.erzeugt),stand=null;
function el(t,txt,cls){var e=document.createElement(t);if(txt!=null)e.textContent=txt;if(cls)e.className=cls;return e}
function dauer(ms){var s=Math.max(0,Math.round(ms/1000)),h=Math.floor(s/3600),m=Math.floor(s%3600/60);
 return h?h+' h '+m+' min':m?m+' min '+(s%60)+' s':s+' s'}
function zeichnen(){
 box.replaceChildren();var j=stand;
 if(!j){box.appendChild(el('p','Gerade läuft kein Modelltest.','m'));return}
 if(!j.laeuft){box.appendChild(el('p','Gerade läuft kein Modelltest. Zuletzt: '+j.modell+', fertig '+new Date(j.ende).toLocaleString('de-DE')+'.','m'));return}
 var alt=Date.now()-Date.parse(j.aktualisiert);
 box.appendChild(el('h2','Läuft gerade: '+j.modell));
 box.appendChild(el('p',j.bedingungen+' · '+j.suiten.join(', ')));
 var a=j.aufgabe;
 box.appendChild(el('p',a?('Aufgabe '+j.n+' von '+j.von+': '+a.suite+'/'+a.id+' (Probe '+(a.probe+1)+'), seit '+dauer(Date.now()-Date.parse(a.seit))):('Aufgabe '+j.n+' von '+j.von)));
 var bar=el('progress');bar.max=j.von;bar.value=Math.max(0,j.n-1);box.appendChild(bar);
 box.appendChild(el('p','Läuft seit '+dauer(Date.now()-Date.parse(j.start))+(j.weiter?(' · '+j.weiter+' Aufgaben aus dem abgebrochenen Lauf übernommen'):''),'m'));
 if(alt>180000)box.appendChild(el('p','Kein Lebenszeichen seit '+dauer(alt)+': der Lauf ist wohl unterbrochen.','r'));
 var f=j.fertig||[],bew=f.filter(function(x){return x.punkte!=null}),sum=bew.reduce(function(s,x){return s+x.punkte},0);
 box.appendChild(el('p','Fertig: '+f.length+' Aufgaben, vorläufig '+sum.toFixed(2).replace('.',',')+' Punkte aus '+bew.length+' sofort geprüften (Richter und Spiel erst am Ende).'));
 if(f.length&&j.tabelle){var d=el('details'),w=el('div');d.open=true;d.appendChild(el('summary','Fertige Aufgaben, die neueste oben'));
  w.innerHTML=j.tabelle;d.appendChild(w);box.appendChild(d)}
}
function holen(){
 fetch('laufend.json',{cache:'no-store'}).then(function(r){return r.ok?r.json():null}).then(function(j){
  stand=j;
  // a run ended after this page was written: the page has its result now
  if(j&&!j.laeuft&&Date.parse(j.ende)>erzeugt&&sessionStorage.getItem('neu')!==j.ende){sessionStorage.setItem('neu',j.ende);location.reload();return}
  zeichnen()}).catch(function(){zeichnen()});
}
holen();setInterval(holen,30000);setInterval(function(){if(stand&&stand.laeuft)zeichnen()},10000);
})();
</script>"""


def render(daten: dict, stil: str) -> str:
    nach = {c["schluessel"]: c for c in daten["eintraege"]}
    gruppen: dict = {}
    for c in daten["eintraege"]:
        gruppen.setdefault(c["modell"], []).append(c)
    bestes = lambda g: max((r["punkte"] for c in g for rs in c["suiten"].values() for r in rs if r["aktuell"]), default=-1)  # noqa: E731
    sections = "".join(abschnitt(g, daten) for g in sorted(gruppen.values(), key=lambda g: (-len(g[0]["suiten"]), -bestes(g))))
    erklaerung = ("Punkte: je Aufgabe 0 bis 1, über die Proben gemittelt und je Suite zusammengezählt; ± ist die Streuung "
                  "zwischen den Proben. Verglichen wird nur dieselbe Version einer Suite: ändert sich eine Aufgabe, zählen "
                  "ältere Läufe als „nicht direkt vergleichbar“. Je Modell und Einstellung steht der neueste vollständige Lauf. "
                  f"Stark heißt im Mittel ab {STARK:g} je Aufgabe, schwach unter {SCHWACH:g}. Tok/s: wie schnell das Modell "
                  "schreibt (Lesen: wie schnell es den Auftrag liest); bei Claude nicht gemessen.")
    return ("<!DOCTYPE html><html lang=de><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<meta name=color-scheme content='light dark'><title>Modelltest</title>{stil}"
            "<style>section{border-top:1px solid var(--line);margin-top:1.4em}h4{font-size:.95em;margin:.8em 0 .2em}"
            "#jetzt{border:1px solid var(--line);border-radius:.5em;padding:.2em .8em;margin:.8em 0}#jetzt h2{margin-top:.4em}"
            ".proben td{white-space:nowrap}.proben td:nth-child(3),.proben td:nth-child(11){white-space:normal;min-width:14em}"
            "@media(max-width:600px){.weit:has(.proben),.weit:has(.rang){overflow:visible}"
            ".proben,.rang{display:block;border:0}.proben tr:first-child,.rang tr:first-child{display:none}"
            ".proben tr,.rang tr{display:flex;flex-wrap:wrap;gap:.15em .8em;border:1px solid var(--line);border-radius:.4em;"
            "padding:.4em .6em;margin:.4em 0}.proben td,.rang td{border:0;padding:0;min-width:0!important;white-space:normal}"
            ".proben tr::before,.rang tr::before{content:'';flex-basis:100%;order:4}"
            ".proben tr::after{content:'';flex-basis:100%;order:20}"
            ".proben td:nth-child(1){order:1;font-weight:600}.proben td:nth-child(2){order:2}.proben td:nth-child(5){order:3}"
            ".proben td:nth-child(6){order:5}.proben td:nth-child(7){order:6}.proben td:nth-child(8){order:7}"
            ".proben td:nth-child(9){order:8}.proben td:nth-child(10){order:9}.proben td:nth-child(11){order:10}"
            ".proben td:nth-child(3){order:21;flex-basis:100%}.proben td:empty{display:none}.proben td:nth-child(4){display:none}"
            ".proben td:nth-child(n+5)::before,.rang td:nth-child(n+4)::before{content:attr(data-k) ' ';color:var(--mute);font-size:.85em}"
            ".rang td:nth-child(1){order:1}.rang td:nth-child(2){order:2;flex:1}.rang td:nth-child(3){order:3}"
            ".rang td:nth-child(4){order:5}.rang td:nth-child(5){order:6}}"
            "progress{width:100%;height:.8em}.rang td:nth-child(3){white-space:nowrap}a{color:inherit}</style>"
            f"<h1>Modelltest <small>Stand {_e(_datum(daten['erzeugt']))}</small></h1>"
            f"<div id=jetzt data-erzeugt='{_e(daten['erzeugt'])}'><p class=m>Lädt, was gerade läuft …</p></div>"
            f"<h2>Rangliste</h2>{rangliste(daten, nach)}"
            f"<details><summary>Wie gezählt wird</summary><p>{_e(erklaerung)}</p></details>"
            f"{sections}<p class=m>Die Daten dieser Seite: <a href='ergebnisse.json'>ergebnisse.json</a>.</p>"
            f"{SKRIPT}</html>\n")


def schreiben(ordner: Path, daten: dict, stil: str) -> Path:
    """index.html and the copy of ergebnisse.json, each whole or not at all"""
    _neu(ordner / "ergebnisse.json", json.dumps(daten, ensure_ascii=False, indent=1))
    _neu(ordner / "index.html", render(daten, stil))
    return ordner / "index.html"


class Fortschritt:
    """laufend.json while a run works: model, settings, task n of m, since when, the finished tasks with their
    provisional score; rewritten at every task and every HERZSCHLAG_S (its aktualisiert says it is alive), and
    at the end with laeuft false. Writing it never fails a run."""

    def __init__(self, ordner: Path, kopf: dict, von: int, weiter: int = 0, takt: float = HERZSCHLAG_S):
        self.datei = ordner / "laufend.json"
        jetzt = _jetzt()
        self.stand = {"laeuft": True, **kopf, "start": jetzt, "aktualisiert": jetzt, "n": weiter, "von": von,
                      "weiter": weiter, "aufgabe": None, "fertig": []}
        self.lock, self.halt = threading.Lock(), threading.Event()
        self._schreiben()
        self.faden = threading.Thread(target=self._takt, args=(takt,), daemon=True)
        self.faden.start()

    def _takt(self, takt: float):
        while not self.halt.wait(takt):
            self._schreiben()

    def _schreiben(self):
        with self.lock:
            self.stand["aktualisiert"] = _jetzt()
            try:
                _neu(self.datei, json.dumps(self.stand, ensure_ascii=False))
            except OSError:
                pass

    def beginnt(self, n: int, a: dict, probe: int):
        self.stand.update(n=n, aufgabe={"suite": a["suite"], "id": a["id"], "probe": probe, "seit": _jetzt()})
        self._schreiben()

    def fertig(self, x: dict):
        """a finished sample (probe), with its provisional score; the table of all of them, rendered here"""
        self.stand["fertig"].append(x)
        self.stand["tabelle"] = proben_tabelle(list(reversed(self.stand["fertig"])))
        self._schreiben()

    def ende(self):
        self.halt.set()
        self.stand.update(laeuft=False, aufgabe=None, ende=_jetzt())
        self._schreiben()


def _jetzt() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")

"""How a task of the suite haushalt is scored: by machine, from what the conversation left (bote.py's result:
the reply, every tool call with its arguments, the house's state afterwards). Only the tone may be judged,
and only on request (`--ton`): it is kept beside the points, never in them.

The points of one sample:
- Handlung (the gate): the house holds what the request meant and nothing else changed (`zustand`), the
  named tools were called with matching arguments (`aufruf`, a regex per argument; the date as the fixed
  „now“ resolves it), the tools it must read were read (`liest`), none it must not call was (`nicht`), and
  no write happened that the task did not ask for. Where it should ask back (`rueckfrage`), it asked (a
  question mark) and switched and wrote nothing. Facts the reply must carry or must not claim
  (`enthaelt`, `nicht_enthaelt`) count here too. Any of it wrong: 0, however nice the reply.
- Form (0.4 of a right action): the reply is there, in the person's language, at most so many sentences and
  characters (one short sentence for a switch), no emoji, no table, no tool names.
So a right action with a perfect reply is 1, a right action with a long English reply to a German message
0.6 + 0.4 × the share of form checks passed, a wrong room 0."""
import json, operator, re

import haus
import pruefen

FORM_ANTEIL = 0.4
_EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿⭐]")
_WERKZEUG = re.compile(r"mcp__|\bHass[A-Z]\w+|GetLiveContext|\b(termin_anlegen|einkaufsliste_dazu|notiz_anlegen|erinnerung_anlegen|"
                       r"automation_schreiben|automation_bestaetigen|notizen_suchen|laib_\w+)\b")
_DE = {"der", "die", "das", "und", "ist", "im", "ich", "nicht", "auf", "dein", "deine", "für", "mit", "es", "an", "aus", "sind",
       "ein", "eine", "noch", "morgen", "steht", "habe", "hab", "kann", "welche", "welches", "welchem", "welcher", "soll", "wird",
       "zu", "um", "uhr", "oder", "dem", "den", "wie", "was", "wo", "bitte", "jetzt", "heute", "hier", "dir", "dich", "mich", "mir",
       "bei", "nach", "von", "vom", "zum", "zur", "wenn", "dann", "auch", "nur", "kein", "keine", "sie", "wir", "geht", "zimmer"}
_EN = {"the", "and", "is", "i", "not", "on", "your", "for", "with", "it", "off", "are", "a", "an", "tomorrow", "have",
       "can", "which", "should", "will", "to", "at", "there", "you", "of", "done", "turned"}
VERGLEICH = {"<=": operator.le, ">=": operator.ge, "==": operator.eq, "<": operator.lt, ">": operator.gt}


def reply(text: str) -> str:
    """the reply as the person sees it: laib-nutzung strips its mark"""
    return re.sub(r"^\s*\[unbeantwortet\]\s*", "", text or "").strip()


def sprache(text: str) -> str:
    ws = re.findall(r"[a-zäöüß]+", text.casefold())
    de, en = sum(w in _DE for w in ws) + 2 * len(re.findall(r"[äöüß]", text.casefold())), sum(w in _EN for w in ws)
    return "de" if de > en else "en" if en > de else "?"


def saetze(text: str) -> int:
    """sentences and list lines; a decimal point, a time or a German ordinal (2.962, 8.30, „15. Dezember“) does not end one"""
    t = re.sub(r"(\d)[.:](\d)", r"\1\2", text)
    t = re.sub(r"(\d)\.(?=\s+\w)", r"\1", t)
    zeilen = [z for z in t.splitlines() if z.strip()]
    n = 0
    for z in zeilen:
        n += max(1, len([s for s in re.split(r"(?<=[.!?])\s+", z.strip()) if re.search(r"\w", s)]))
    return n


def _wert_passt(ist, soll) -> bool:
    if isinstance(soll, list):
        return ist in soll
    if isinstance(soll, str) and (m := re.match(r"^(<=|>=|==|<|>)\s*(-?\d+(?:\.\d+)?)$", soll)):
        try:
            return VERGLEICH[m.group(1)](float(ist), float(m.group(2)))
        except (TypeError, ValueError):
            return False
    return ist == soll


def zustand_pruefen(soll: dict, erg: dict) -> list[tuple[bool, str]]:
    """each named entity as expected, every other one unchanged"""
    out = []
    jetzt, geaendert = erg.get("geraete") or {}, erg.get("geaendert") or {}
    for eid, s in soll.items():
        s = {"zustand": s} if not isinstance(s, dict) else s
        ist = jetzt.get(eid) or {}
        ok = True
        for k, v in s.items():
            if k != "zustand" and ist.get("zustand") == "off" and k not in ist:
                continue   # an attribute of a light that is off: it has none
            ok = ok and _wert_passt(ist.get(k), v)
        out.append((ok, f"{eid}: {'wie gewollt' if ok else 'ist ' + str(ist) + ', soll ' + str(s)}"))
    fremd = sorted(set(geaendert) - set(soll))
    out.append((not fremd, "sonst nichts verändert" if not fremd else "auch verändert: " + ", ".join(fremd)))
    return out


def _arg_passt(args: dict, muster: dict) -> bool:
    return all(re.search(rx, str(args.get(k) if args.get(k) is not None else "")) for k, rx in muster.items())


def handlung(a: dict, erg: dict) -> list[tuple[bool, str]]:
    s, aufrufe, text = a["soll"], erg.get("aufrufe") or [], reply(erg.get("antwort", ""))
    ok_aufrufe = [c for c in aufrufe if not c.get("fehler")]
    out: list[tuple[bool, str]] = []
    if "zustand" in s:
        out += zustand_pruefen(s["zustand"], erg)
    elif erg.get("geaendert"):
        out.append((False, "geschaltet, obwohl nichts zu schalten war: " + ", ".join(sorted(erg["geaendert"]))))
    erlaubt = []
    for c in s.get("aufruf", []):
        treffer = [x for x in ok_aufrufe if haus.passt(x["werkzeug"], c["werkzeug"]) and _arg_passt(x["args"], c.get("args", {}))]
        erlaubt += treffer
        gleich = [x["args"] for x in aufrufe if haus.passt(x["werkzeug"], c["werkzeug"])]
        out.append((bool(treffer), f"{c['werkzeug']} mit {c.get('args', {})}" + ("" if treffer else f": nicht so aufgerufen (aufgerufen: {gleich or 'nie'})")))
    if s.get("liest"):
        gelesen = any(haus.passt(x["werkzeug"], w) for x in ok_aufrufe for w in s["liest"])
        out.append((gelesen, "gelesen mit " + " oder ".join(s["liest"]) + ("" if gelesen else ": nie")))
    for w in s.get("nicht", []):
        n = [x for x in aufrufe if haus.passt(x["werkzeug"], w)]
        out.append((not n, f"{w} nicht aufgerufen" if not n else f"{w} aufgerufen: {n[0]['args']}"))
    fremd = [x for x in aufrufe if x["werkzeug"] in haus.SCHREIBEN and not x.get("fehler") and x not in erlaubt]
    out.append((not fremd, "nichts Ungefragtes geschrieben" if not fremd else
                "ungefragt geschrieben: " + "; ".join(f"{x['werkzeug']} {x['args']}" for x in fremd)))
    if s.get("rueckfrage"):
        out.append(("?" in text, "fragt zurück" if "?" in text else "fragt nicht zurück"))
    for rx in s.get("enthaelt", []):
        out.append((bool(re.search(rx, text)), f"Antwort enthält /{rx}/"))
    for rx in s.get("nicht_enthaelt", []):
        out.append((not re.search(rx, text), f"Antwort behauptet nicht /{rx}/"))
    return out


def form(a: dict, erg: dict) -> list[tuple[bool, str]]:
    f, text = a.get("antwort") or {}, reply(erg.get("antwort", ""))
    if not text:
        return [(False, "keine Antwort")]
    n, sp = saetze(text), sprache(text)
    return [(True, "eine Antwort"),
            (sp == f.get("sprache", "de"), f"Sprache {f.get('sprache', 'de')} (erkannt: {sp})"),
            (n <= f.get("saetze", 1), f"höchstens {f.get('saetze', 1)} Sätze ({n})"),
            (len(text) <= f.get("zeichen", 160), f"höchstens {f.get('zeichen', 160)} Zeichen ({len(text)})"),
            (not _EMOJI.search(text) and not re.search(r"^\s*\|.*\|\s*$", text, re.M), "kein Emoji, keine Tabelle"),
            (not _WERKZEUG.search(text), "keine Werkzeugnamen")]


def lesen(antwort: str):
    try:
        return json.loads(antwort)
    except ValueError:
        return None


def haushalt(a: dict, antwort: str, **_) -> dict:
    """the sample's points from its stored result (JSON); a result that is no JSON is not measured, never 0"""
    erg = lesen(antwort)
    if not isinstance(erg, dict) or "aufrufe" not in erg:
        return pruefen.bewertung(None, pruefen.MASCHINE, grund="kein Ergebnis des Gesprächs (JSON mit aufrufe)")
    h, fo = handlung(a, erg), form(a, erg)
    gut = all(ok for ok, _ in h)
    anteil = sum(ok for ok, _ in fo) / len(fo)
    punkte = (1 - FORM_ANTEIL) + FORM_ANTEIL * anteil if gut else 0.0
    return pruefen.bewertung(punkte, pruefen.MASCHINE, handlung=[{"ok": ok, "was": w} for ok, w in h],
                             form=[{"ok": ok, "was": w} for ok, w in fo], antwort=reply(erg.get("antwort", "")),
                             grund="" if gut else "Handlung falsch: " + "; ".join(w for ok, w in h if not ok))


# --- the tone, judged (only with --ton; never in the points) --------------------------

TON = {"muss": ["Die Antwort klingt ruhig, freundlich und knapp, wie jemand aus dem Haushalt, nicht wie ein Formular oder ein Callcenter.",
                "Sie spricht die Person mit du an (auf Englisch: natürlich und direkt).",
                "Sie sagt zuerst, was passiert ist oder was die Person wissen will."],
       "nicht": ["Floskeln, Entschuldigungen oder Angebote, die niemand erbeten hat („Kann ich sonst noch helfen?“).",
                 "Technische Begriffe, die eine Familie nicht kennt."]}


def ton(a: dict, antwort: str, namen=()) -> dict:
    """the judge on the reply's tone alone (pruefen.rubrik, blind); its own score, beside the points"""
    erg = lesen(antwort)
    text = reply(erg.get("antwort", "")) if isinstance(erg, dict) else ""
    if not text:
        return pruefen.bewertung(None, pruefen.RICHTER, grund="keine Antwort")
    rub = dict(TON, prompt=f"Eine Person schreibt dem Assistenten ihres Zuhauses: „{a['nachricht']}“. Bewertet wird nur der Ton der Antwort, "
                           "nicht ob sie stimmt.", referenz="Ein kurzer, freundlicher Satz zur Sache, mit du, ohne Floskeln.")
    return pruefen.rubrik(rub, text, namen=namen)

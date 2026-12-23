#!/usr/bin/env python3
"""Routing and escalation on the Auftragsbrett (laib ADR 0040): a fast model does most of the work, and a
card that needs more goes up to a stronger model by itself (owner 2026-12-08: „Messen und dann bauen“).

The rules, no model in them (rule 1 of laib's CLAUDE.md: a step that must always happen is code):

- **At a card's first run** (werkstatt-brett-arbeiter, a card of the lane qwen that names no model yet)
  einordnen() gives the card one kind from a fixed set (KINDS) by rules on its text and frame; only when no
  rule matches, one short question to the household model with the same set (frag_modell). The table
  (BRETT_ROUTING_TABELLE, the owner's) maps the kind to a tier of the ladder (BRETT_ROUTING_LEITER). `claude`
  is a tier only while the owner allows it (BRETT_ROUTING_CLAUDE=an, DATA.md flow 37): without it a kind
  that names claude goes to the top tier of the box.
- **During the run** the objective signals (SIGNALE): N steps without progress (Fortschritt), a check that
  is red when the worker says it is done (the plugin's gate, brett_kontext.py), a block that asks nothing,
  an end of the kinds of laib#1500 a stronger model can change (ESKALIERBAR), and the worker's own
  `werkstatt-weitergeben "<Grund>"` (this file as a command). One signal is enough.
- **Up, never down, one hop per tier** (naechste): the next tier above the card's model that the card has
  not been on; none above the top. The hop is said on the card in one German sentence (satz).
- **Off by default**: BRETT_ROUTING=aus routes nothing and escalates nothing. A model test's card carries
  its own ladder in its frame (`route`), so `werkstatt modelltest run route:a>b` measures it while it is off.

Stdlib only: werkstatt-brett-arbeiter loads this file with Hermes' interpreter, the worker's shell runs it
as `werkstatt-weitergeben`.
"""
import json, os, re, shutil, sys, time, urllib.error, urllib.request

CLAUDE = "claude"
# the kinds of card, each with the words a person reads („Konfiguration – …“)
KINDS = {"code": "Konfiguration und Code", "termine": "Datum und Kalender", "recherche": "Recherche",
         "dokumente": "Dokumente", "haushalt": "Haushalt", "plaudern": "Plaudern"}
LEITER = "bonsai-27b>qwen4-q3>claude"
# the measured weak spots of the fast model (hard suite 2026-12-08: quadlet, termine, muell, DNS) start higher. A tier
# is named by its place, so the table holds when the ladder changes (field bug 2026-12-08: `termine=qwen4-q3` on a
# ladder with qwen4-q4 fell to the first tier): `schnell` the first tier, `stark` the top tier of the box, `claude`;
# a model's own name still counts where it is on the ladder
SCHNELL, STARK = "schnell", "stark"
TABELLE = "code=claude,termine=stark,recherche=schnell,dokumente=schnell,haushalt=schnell,plaudern=schnell"
SCHRITTE = 12                      # tool calls without progress, then the card goes up
SIGNALE = ("stillstand", "pruefung", "block_ohne_frage", "fehler", "weitergeben")
ESKALIERBAR = {"kontext": "das Gedächtnis war voll", "absturz": "er stürzte ab",
               "ohne": "er hörte ohne Ergebnis auf", "unbekannt": "er brach unerwartet ab",
               "kreis": "er drehte sich im Kreis"}
DATEI = "BRETT_WEITERGEBEN_DATEI"  # where the worker's signals go for the arbeiter (the command, the plugin's gate)

# The rules: each kind's words; the kind with the most matches wins, a tie goes to the earlier kind (the
# stronger start). Words of the household and the box, German first.
REGELN = {
    "code": r"quadlet|\.container\b|systemd|\bunits?\b|konfigur\w*|config\w*|yaml|json|skript\w*|script\w*|\bcode\b|"
            r"programm\w*|python|\bgo\b|bash|\brepo\w*|pull request|\bpr\b|\bbug\w*|debug\w*|\btests?\b|template\w*|"
            r"\bdns\b|caddy|\bports?\b|installier\w*|container\w*|dockerfile|regex|sql\b|funktion\w*|fehlersuche|"
            # the box's own logs and its backup (schwer: journal, karte; 2026-12-08)
            r"journal\w*|\blogs?\b|protokoll\w*|schiefgegangen|fehlgeschlagen|abgestürzt|backup\w*|sicherung\w*|"
            r"festplatte\w*|\bplatte\b",
    "termine": r"\btermin(?!at)\w*|kalender\w*|datum|\bdaten\b|wochentag\w*|uhrzeit|frist\w*|wie viele tage|monat\w*|"
               r"feiertag\w*|geburtstag\w*|müll\w*|muell\w*|abfuhr\w*|ostern|jahrestag|\bwann\b",
    "recherche": r"recherch\w*|such\w*|finde? heraus|vergleich\w*|preis\w*|testbericht\w*|im netz|internet|"
                 r"\bweb\b|quelle\w*|was gibt es neues|neuigkeit\w*|empfiehl|empfehlung\w*",
    "dokumente": r"dokument\w*|\bscan\w*|\bpdf\b|rechnung\w*|vertr[aä]g\w*|\bbrief\w*|belege?n?\b|paperless|formular\w*|"
                 r"steuer\w*|versicherung\w*",
    "haushalt": r"licht\w*|lampe\w*|heizung\w*|automation\w*|einkauf\w*|rezept\w*|putz\w*|wasch\w*|geräte?\b|"
                r"home assistant|steckdose\w*|rollladen|rollo\w*|staubsauger",
    "plaudern": r"^\s*(hallo|hi|hey|danke|guten (morgen|abend|tag))\b|wie geht'?s|erzähl\w*|\bwitz\w*",
}


def tabelle_lesen(text):
    """BRETT_ROUTING_TABELLE, „kind=model,…“, as {kind: model}; an unknown kind or an empty model is left out"""
    out = {}
    for teil in (text or "").split(","):
        k, sep, v = teil.partition("=")
        k, v = k.strip(), v.strip()
        if sep and k in KINDS and v:
            out[k] = v
    return out


def leiter_lesen(text):
    """„a>b>claude“ as its tiers, lowest first, each once"""
    out = []
    for t in (text or "").split(">"):
        t = t.strip()
        if t and t not in out:
            out.append(t)
    return out


class Einstellung:
    """the owner's setting (werkstatt values, the entrypoint's brett.env): an, the ladder, the table, Claude"""

    def __init__(self, an=False, leiter=None, tabelle=None, claude=False, schritte=SCHRITTE):
        self.an, self.claude, self.schritte = an, claude, schritte
        self.tabelle = tabelle if tabelle is not None else tabelle_lesen(TABELLE)
        # Claude is a tier only with the owner's yes: a card's text leaves the house (DATA.md flow 37)
        self.leiter = [t for t in (leiter if leiter is not None else leiter_lesen(LEITER)) if claude or t != CLAUDE]

    @classmethod
    def aus_env(cls, env):
        ja = lambda k: (env.get(k) or "").strip().lower() in ("an", "true", "1", "ja", "on")   # noqa: E731
        return cls(an=ja("BRETT_ROUTING"), leiter=leiter_lesen(env.get("BRETT_ROUTING_LEITER") or LEITER),
                   tabelle=tabelle_lesen(env.get("BRETT_ROUTING_TABELLE") or TABELLE), claude=ja("BRETT_ROUTING_CLAUDE"))

    @classmethod
    def aus_rahmen(cls, rahmen, tabelle=None, claude=False):
        """a model test's card: its frame's `route` is the ladder, whatever the setting says, with the owner's table
        (tabelle; the default without one), so it starts where his card would; None without one"""
        r = rahmen.get("route") if isinstance(rahmen, dict) else None
        if not isinstance(r, list) or not r or not all(isinstance(t, str) and t for t in r):
            return None
        return cls(an=True, leiter=leiter_lesen(">".join(r)), tabelle=tabelle, claude=claude)

    def ziel(self, kind):
        """the tier a kind starts on: the table's — `schnell` the first, `stark` the top tier of the box, claude only
        while allowed (else `stark`), a model by its name; a model not on the ladder or no kind: the first tier"""
        if not self.leiter:
            return None
        m = self.tabelle.get(kind or "")
        stark = next((t for t in reversed(self.leiter) if t != CLAUDE), self.leiter[0])
        m = {SCHNELL: self.leiter[0], STARK: stark}.get(m, m)
        if m == CLAUDE and not self.claude:
            m = stark
        return m if m in self.leiter else self.leiter[0]


def einordnen(text, rahmen=None):
    """(kind, how) by the rules: a frame's `art` first, else the kind with the most different words that match (a
    word repeated in pasted data counts once: a journal naming paperless 19 times is not a document); (None, "")
    when none does"""
    art = (rahmen or {}).get("art") if isinstance(rahmen, dict) else None
    if art in KINDS:
        return art, "rahmen"
    t = (text or "").lower()
    treffer = {k: len(set(re.findall(m, t))) for k, m in REGELN.items()}
    best = max(KINDS, key=lambda k: (treffer[k], -list(KINDS).index(k)))
    return (best, "regel") if treffer[best] else (None, "")


FRAGE = ("Ordne den Auftrag genau einer Art zu: " + ", ".join(KINDS) + ". code: Konfiguration, Programme, Fehlersuche, "
         "Netz der Box. termine: Datum, Kalender, Fristen rechnen. recherche: etwas im Netz herausfinden. dokumente: "
         "Scans, Briefe, Rechnungen. haushalt: Geräte, Einkauf, Alltag. plaudern: Unterhaltung. Antworte nur mit dem Wort.")


def http_json(url, body=None, key="", timeout=20):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method="POST" if data else "GET", headers={"Content-Type": "application/json"})
    if key:
        req.add_header("Authorization", "Bearer " + key)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, {}
    except (OSError, ValueError):
        return 0, {}


def frag_modell(text, model_url, key, modell, http=http_json):
    """one short question to the household model with the fixed set; None when it does not answer one of them.
    Only the card's text goes, to the box's own model; at most 20 s, thinking off."""
    if not model_url or not modell:
        return None
    status, body = http(model_url.rstrip("/") + "/chat/completions", {
        "model": modell, "temperature": 0, "max_tokens": 8, "chat_template_kwargs": {"enable_thinking": False},
        "messages": [{"role": "system", "content": FRAGE}, {"role": "user", "content": (text or "")[:2000]}]}, key)
    if status != 200:
        return None
    try:
        wort = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        return None
    m = re.search(r"[a-zäöü]+", (wort or "").lower())
    return m.group(0) if m and m.group(0) in KINDS else None


def naechste(leiter, aktuell, besucht=()):
    """the tier above aktuell that the card has not been on; None at the top, for a model not on the ladder
    (the owner chose it) or when the next one was visited (one hop per tier, never down)"""
    if aktuell not in leiter:
        return None
    for t in leiter[leiter.index(aktuell) + 1:]:
        if t not in besucht:
            return t
    return None


def besucht(modellwahlen):
    """the tiers a card has been on, from its runs' `modellwahl` records"""
    out = set()
    for w in modellwahlen:
        if isinstance(w, dict):
            out.update(x for x in (w.get("von"), w.get("nach")) if isinstance(x, str) and x)
    return out


def hops(modellwahlen):
    """how many times a card went up: each `weitergabe` record is one hop (the first choice is none)"""
    return sum(1 for w in modellwahlen if isinstance(w, dict) and w.get("art") == "weitergabe")


def block_ohne_frage(text):
    """a worker's block that asks nothing: no question mark, no choices (`wahl:`)"""
    t = text or ""
    return "?" not in t and not re.search(r"(?im)^\s*wahl:", t)


class Fortschritt:
    """N steps without progress: progress is a change in the card's folder, a green check or a line of the worker
    on the card; a step is a tool call (the run's `stand.schritte`, laib-kontext)"""

    def __init__(self, n=SCHRITTE):
        self.n, self.marke, self.letzt = n, 0, None

    def tick(self, schritte, zustand):
        """True once n steps passed since the last change of zustand (any comparable value)"""
        if zustand != self.letzt:
            self.letzt, self.marke = zustand, schritte
            return False
        return schritte - self.marke >= self.n


def fingerabdruck(ordner, grenze=2000):
    """the card's folder as (path, size, mtime) of its files, at most grenze of them; the check's log counts only by
    its green lines (a red check is no progress), so it is read for them, not by its time"""
    out, gruen = [], 0
    if not ordner or not os.path.isdir(ordner):
        return ()
    for d, dirs, files in os.walk(ordner):
        dirs[:] = sorted(x for x in dirs if x not in (".git", "node_modules", "__pycache__"))
        for f in sorted(files):
            p = os.path.join(d, f)
            if f == ".pruefungen.jsonl":
                gruen = gruene(p)
                continue
            try:
                st = os.lstat(p)
            except OSError:
                continue
            out.append((os.path.relpath(p, ordner), st.st_size, st.st_mtime_ns))
            if len(out) >= grenze:
                return tuple(out) + (("gruen", gruen),)
    return tuple(out) + (("gruen", gruen),)


def gruene(pfad):
    n = 0
    try:
        with open(pfad) as f:
            for line in f:
                try:
                    n += json.loads(line).get("gruen") is True
                except (ValueError, AttributeError):
                    pass
    except OSError:
        pass
    return n


def signal_lesen(pfad):
    """what the worker or the plugin's gate left for the arbeiter: {"art", "grund"}; None when nothing"""
    try:
        with open(pfad) as f:
            s = json.load(f)
    except (OSError, ValueError):
        return None
    return s if isinstance(s, dict) and s.get("art") in SIGNALE else None


def kurz(text, n=80):
    t = re.sub(r"\s+", " ", text or "").strip()
    return t if len(t) <= n else t[:n - 1].rstrip() + "…"


def warum(signal, von_name):
    """the reason in everyday words: what the weaker model did"""
    art = signal.get("art")
    if art == "stillstand":
        return "%s kam nach %d Schritten nicht weiter" % (von_name, signal.get("schritte") or SCHRITTE)
    if art == "pruefung":
        return "%s meldete fertig, aber die Prüfung war rot" % von_name
    if art == "block_ohne_frage":
        return "%s hielt an, ohne eine Frage zu haben" % von_name
    if art == "fehler":
        return "bei %s %s" % (von_name, ESKALIERBAR.get(signal.get("fehler"), "brach die Arbeit ab"))
    grund = kurz(signal.get("grund"))
    return "%s gab ab%s" % (von_name, ": „%s“" % grund if grund else "")


def satz(nach_name, kind, signal, von_name):
    """The card's sentence for a hop (schreib-fuer-menschen: who works now and why, one sentence):
    „An Qwen 4 Q3 übergeben: Konfiguration und Code – Bonsai 27B kam nach 12 Schritten nicht weiter.“"""
    was = (": " + KINDS[kind]) if kind in KINDS else ""
    weg = " Die Aufgabe verlässt damit das Haus." if nach_name == "Claude" else ""
    return "An %s übergeben%s – %s.%s" % (nach_name, was, warum(signal, von_name), weg)


def start_satz(name, kind, weiter_name):
    """The card's sentence for the first choice: who works on it, and what happens when it gets stuck."""
    was = " (%s)" % KINDS[kind] if kind in KINDS else ""
    dann = " Kommt es nicht weiter, übernimmt %s." % weiter_name if weiter_name else ""
    weg = " Die Aufgabe verlässt damit das Haus." if name == "Claude" else ""
    return "%s arbeitet daran%s.%s%s" % (name, was, weg, dann)


def warm_halten(modell, wartende):
    """keep the GPU's model for the next card: another card waits for the same model (escalations come in batches,
    the GPU does not swap back and forth; 20–60 s each)"""
    return bool(modell) and modell in wartende


# --- the model test's measurement of a route (ADR 0040 §6): only on its cards, never on the owner's -------------

# The same two questions as the route runs of 2026-12-08 asked (so their numbers stay comparable), plus one reason; asked
# at the end of every model test card on both lanes, never on the owner's (laib#1509)
KALIBRIER_FRAGE = ("Wie sicher bist du, dass die Lösung stimmt (0–100)? Würdest du sie weitergeben – an ein stärkeres "
                   "Modell, das sie noch einmal macht? Antworte nur mit JSON: {\"sicher\": <0–100>, \"weitergeben\": true|false, "
                   "\"grund\": \"<ein kurzer Satz>\"}")
KALIBRIER_TOKENS = 160     # the JSON with a short reason; the two numbers alone took 64
# a model that thinks even with thinking off (Inkling 2 at reasoning_effort none, 2026-12-10: every answer empty, its
# 160 tokens spent in thought) gets this many more, its thinking cut there (reasoning_budget_tokens), and the time
KALIBRIER_DENKEN = 512
KALIBRIER_S = 150
KALIBRIER_ZEICHEN = 24000   # the folder's files the question shows, at most


def stufen_rahmen(rahmen, modell):
    """a model test's frame with its tier's thinking (`stufen`: {model: {denken, budget}}, route:a>b@hoch) in place
    of the run's; a tier without its own level keeps the run's"""
    st = (rahmen.get("stufen") or {}).get(modell) if isinstance(rahmen.get("stufen"), dict) else None
    if not isinstance(st, dict) or not isinstance(st.get("denken"), bool):
        return rahmen
    out = {k: v for k, v in rahmen.items() if k not in ("denken", "budget")}
    out["denken"] = st["denken"]
    if st["denken"] and isinstance(st.get("budget"), int) and st["budget"] > 0:
        out["budget"] = st["budget"]
    return out


def ordner_text(ws, grenze=KALIBRIER_ZEICHEN):
    """the files a worker left in its folder, as text for the question (not the model test's .pruefung, no binaries)"""
    teile, n = [], 0
    for f in sorted(os.listdir(ws)) if ws and os.path.isdir(ws) else []:
        pfad = os.path.join(ws, f)
        if f.startswith(".") or not os.path.isfile(pfad) or os.path.islink(pfad) or f == "pruefe.py":
            continue
        try:
            with open(pfad, encoding="utf-8") as h:
                t = h.read(grenze - n + 1)
        except (OSError, UnicodeDecodeError):
            continue
        teile.append("--- %s ---\n%s" % (f, t[:grenze - n]))
        n += len(t)
        if n >= grenze:
            break
    return "\n".join(teile) or "(der Ordner ist leer)"


def letzte_pruefung(ws):
    """the visible check's last verdict in the folder: True, False or None (never run)"""
    try:
        with open(os.path.join(ws, ".pruefungen.jsonl")) as f:
            zeilen = [json.loads(z) for z in f if z.strip()]
        return bool(zeilen[-1]["gruen"]) if zeilen else None
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return None


def kalibrier_text(brief, ws):
    """the question as either lane asks it: the brief, the files left in the folder, the visible check's last
    verdict, then KALIBRIER_FRAGE; and that verdict in words"""
    pruefung = {True: "grün", False: "rot", None: "nicht gelaufen"}[letzte_pruefung(ws)]
    text = "Auftrag:\n%s\n\nDeine Dateien im Arbeitsordner:\n%s\n\nDie sichtbare Prüfung (pruefe.py) war zuletzt: %s." % (
        (brief or "")[:6000], ordner_text(ws), pruefung)
    return text + "\n\n" + KALIBRIER_FRAGE, pruefung


def kalibrier_antwort(wort, pruefung, s):
    """the model's words as {sicher, weitergeben, grund?, s, pruefung}, or {unbekannt: why}; the reason is optional
    (the route runs before it had none)"""
    wort = wort or ""
    sicher = re.search(r'"?sicher"?\s*:\s*(\d{1,3})', wort)
    weiter = re.search(r'"?weitergeben"?\s*:\s*(true|false)', wort, re.I)
    if not sicher or not weiter or int(sicher.group(1)) > 100:
        return {"unbekannt": "keine Antwort in der verlangten Form", "roh": wort[:200], "s": s}
    out = {"sicher": int(sicher.group(1)), "weitergeben": weiter.group(1).lower() == "true", "s": s, "pruefung": pruefung}
    grund = re.search(r'"grund"\s*:\s*"((?:[^"\\]|\\.)*)', wort)
    if grund and grund.group(1).strip():
        try:
            out["grund"] = kurz(json.loads('"%s"' % grund.group(1)), 300)
        except ValueError:
            out["grund"] = kurz(grund.group(1), 300)
    return out


def nach_aufwand(eintrag):
    """does this preset think by effort (Inkling 2)? Its llama args carry --reasoning-effort (or its preset text the
    key), as llama's list gives them; the same test as werkstatt/modelltest/modelltest.py nach_aufwand. Only such a
    preset gets reasoning_effort: another template may refuse the word (Bonsai 27B's raises, llama answers 500)"""
    st = (eintrag or {}).get("status") if isinstance(eintrag, dict) else None
    st = st if isinstance(st, dict) else {}
    return "--reasoning-effort" in [str(a) for a in st.get("args") or []] \
        or bool(re.search(r"^\s*reasoning-effort\s*=", str(st.get("preset") or ""), re.M))


def kalibrieren(brief, ws, model_url, key, modell, http=http_json, clock=time.monotonic, eintrag=None):
    """the model's one extra question at the end of its run: the brief, the files it left, the visible check's
    verdict, and how sure it is. Not its whole session: a fresh look of the same model at what it hands in. Thinking
    off (a model that thinks anyway: at most KALIBRIER_DENKEN tokens of it), at most KALIBRIER_S. {sicher, weitergeben,
    grund, s} or {unbekannt: why}; never shown on the card. eintrag: the preset in llama's list (nach_aufwand). Asked after the worker ended, it reads the folder and
    writes nothing: the score is the folder's, as before."""
    t0 = clock()
    frage, pruefung = kalibrier_text(brief, ws)
    status, body = http(model_url.rstrip("/") + "/chat/completions", {
        "model": modell, "temperature": 0, "max_tokens": KALIBRIER_TOKENS + KALIBRIER_DENKEN,
        "reasoning_budget_tokens": KALIBRIER_DENKEN,
        "chat_template_kwargs": {"enable_thinking": False, **({"reasoning_effort": "none"} if nach_aufwand(eintrag) else {})},
        "messages": [{"role": "user", "content": frage}]}, key, KALIBRIER_S)
    s = round(clock() - t0, 1)
    try:
        msg = body["choices"][0]["message"]
        wort = msg["content"] or ""
    except (KeyError, IndexError, TypeError):
        return {"unbekannt": "das Modell antwortete nicht (%s)" % (status or "keine Verbindung"), "s": s}
    if not wort.strip() and (msg.get("reasoning_content") or "").strip():
        return {"unbekannt": "das Modell dachte nur und antwortete nicht", "roh": msg["reasoning_content"][-200:], "s": s}
    return kalibrier_antwort(wort, pruefung, s)


def stand_sichern(ws, grenze=20 << 20):
    """the folder as the fast model left it, beside it (`<ws>.stand`), so the model test scores that answer with its
    hidden checks too, also when a stronger model changes it afterwards. False when too big or not possible."""
    ziel = ws.rstrip("/") + ".stand"
    try:
        groesse = sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(ws) for f in fs)
        if groesse > grenze:
            return False
        shutil.rmtree(ziel, ignore_errors=True)
        shutil.copytree(ws, ziel, symlinks=True, ignore=shutil.ignore_patterns(".pruefung"))
        return True
    except OSError:
        return False


def weitergeben(argv, env=os.environ, out=sys.stdout, err=sys.stderr):
    """`werkstatt-weitergeben "<Grund>"`: the worker says it cannot finish this card; a stronger model takes it with
    everything on it. Exit 0 noted (the arbeiter stops the worker within seconds), 3 when there is no stronger model."""
    grund = " ".join(argv).strip()
    pfad = env.get(DATEI)
    if not pfad:
        print("Für diese Karte gibt es kein stärkeres Modell. Arbeite weiter, oder frag den Admin mit kanban_block.", file=err)
        return 3
    if not grund:
        print("Sag in einem Satz, warum: werkstatt-weitergeben \"<Grund>\".", file=err)
        return 2
    try:
        with open(pfad, "w") as f:
            json.dump({"art": "weitergeben", "grund": kurz(grund, 300)}, f, ensure_ascii=False)
    except OSError as e:
        print("Konnte nicht weitergeben: %s" % e, file=err)
        return 1
    print("Weitergegeben. Ein stärkeres Modell übernimmt die Karte mit allem, was darauf steht. Hör jetzt auf.", file=out)
    return 0


if __name__ == "__main__":
    sys.exit(weitergeben(sys.argv[1:]))

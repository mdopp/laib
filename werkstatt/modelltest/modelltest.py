#!/usr/bin/env python3
"""`werkstatt modelltest`: the box's local models, tested the same way any
time and compared (owner 2026-12-05: „Baue die Tests für die Modelle bitte
so, dass wir diese jederzeit mit anderen Modellen wiederholen können und die
Ergebnisse verglichen werden können.“). In the Werkstatt, not in Laib: Laib
stays minimal (owner 2026-12-04), this changes nothing on the box.

  werkstatt modelltest run <modell>… [--suite basis|real|schwer|alle] [--modus agent|einmal]
                   [--think an|aus] [--wiederholungen N]
      one model after the other, each task N times (default 3); the table
      shows mean and spread. --modus agent (the default, owner 2026-12-05:
      „Da wir agentisch arbeiten, sollte es den Modellen erlaubt sein zu
      testen und nachzubessern.“): each task is a card on the Auftragsbrett
      (agent.py), bound to the model and worked by its lane as any card
      (`claude`: the Claude lane as a reference); the lane takes the GPU
      lease itself. --modus einmal: one request per task to llama's OpenAI
      API (temperature 0.3, seeds 42, 43, …), --think an|aus; a model that
      is not the household's gets the GPU lease (holder modelltest) and
      gives it back at the end, always. One result file per model; answers
      kept beside it.
  werkstatt modelltest vergleich [--suite …]
      the table across all stored runs (the latest per model, preset and
      think and mode), and bericht.md / bericht.html beside them.
  werkstatt modelltest bewerten <lauf-id>…
      scores stored answers again with today's checks (the judge too).
  werkstatt modelltest import <ordner>
      the prototype's results (/workspace/modell-vergleich), marked as such.
  werkstatt modelltest spiel <datei.html>
      the game check alone, on one file.

Results live in WERKSTATT_MODELLTEST_DIR (default /workspace/modelltest: the
Werkstatt's workspace, a data path of the box that is backed up). The key is
MODEL_KEY (else /run/laib/brett.env); it is never printed or stored. Exit 0
every run complete, 1 a run incomplete or failed, 3 refused (no key, the GPU
held by someone else, no board).
"""
import argparse, hashlib, html, json, os, re, shutil, signal, sys, threading, time, urllib.error, urllib.request
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import agent, pruefen  # noqa: E402

SUITEN = ("basis", "real", "schwer")
HOLDER = "modelltest"
LEASE_TTL_S = 3600
SEED = 42                      # sample k is asked with seed SEED + k
TEMPERATUR = 0.3               # samples differ by seed; one sample was too noisy (owner's real-case run, 2026-12-05)
WIEDERHOLUNGEN = 3
DENKEN_EXTRA = 8000            # with think on, the reasoning gets this many tokens on top of the task's own


class Abgelehnt(Exception):
    """a refusal: exit 3, the sentence as it is"""


def ablage() -> Path:
    return Path(os.environ.get("WERKSTATT_MODELLTEST_DIR") or "/workspace/modelltest")


def umgebung() -> dict:
    """MODEL_URL, MODEL_KEY, MODEL_LEASE: the environment, else the entrypoint's 0600 file"""
    env = {k: os.environ.get(k, "") for k in ("MODEL_URL", "MODEL_KEY", "MODEL_LEASE")}
    datei = Path(os.environ.get("WERKSTATT_MODELLTEST_ENV") or "/run/laib/brett.env")
    if not all(env.values()) and datei.exists():
        try:
            for line in datei.read_text().splitlines():
                k, _, v = line.partition("=")
                if k in env and not env[k]:
                    env[k] = v.strip().strip("'\"")
        except OSError:
            pass
    env["MODEL_URL"] = (env["MODEL_URL"] or "http://host.containers.internal:11435/v1").rstrip("/")
    if not env["MODEL_LEASE"]:
        env["MODEL_LEASE"] = re.sub(r"/v1$", "", env["MODEL_URL"]) + "/api/model-lease"
    if not env["MODEL_KEY"]:
        raise Abgelehnt("Der Schlüssel der Modelle fehlt (MODEL_KEY, auch nicht in /run/laib/brett.env).")
    return env


def http(url: str, method: str = "GET", key: str = "", body=None, timeout: float = 30) -> tuple[int, dict]:
    """(status, body); status 0 when nothing answered, the reason in body["fehler"]"""
    data = json.dumps(body).encode() if body is not None else None
    h = {"Content-Type": "application/json", "X-Laib-Background": HOLDER}   # unattended work, not a person (ADR 0011 #550)
    if key:
        h["Authorization"] = "Bearer " + key
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, method=method, headers=h), timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}
    except (OSError, ValueError) as e:
        return 0, {"fehler": str(e)[:300]}


def uhr(t) -> str:
    try:
        return datetime.fromtimestamp(int(t)).strftime("%H:%M")
    except (TypeError, ValueError, OSError):
        return "?"


# --- the GPU lease (laib ADR 0011, its contract) -----------------------------

class Lease:
    """take: POST until ready with our alias; renew: POST again within every renew_after; give back: DELETE, always"""

    def __init__(self, url: str, key: str, say=print, sleep=time.sleep, wait_s: float = 1200, poll_s: float = 10):
        self.url, self.key, self.say, self.sleep, self.wait_s, self.poll_s = url, key, say, sleep, wait_s, poll_s
        self.modell, self.genommen, self.verloren, self.erneuert = "", False, "", 0
        self.stop = threading.Event()
        self.thread = None

    def nehmen(self, modell: str):
        self.modell = modell
        st, cur = http(self.url)
        if st == 200 and cur.get("holder") == HOLDER and cur.get("state") != "none":
            http(self.url, "DELETE", self.key, {"holder": HOLDER})       # our own leftover window first (the contract)
        st, b = http(self.url, "POST", self.key, {"model": modell, "ttl_s": LEASE_TTL_S, "holder": HOLDER})
        if st == 409:
            raise Abgelehnt(f"Die Grafikkarte ist belegt: {b.get('holder') or 'jemand'} hält sie bis {uhr(b.get('expires_at'))}.")
        if st == 400:
            raise Abgelehnt(f"Die Grafikkarte kennt {modell} nicht ({b.get('reason', '?')}).")
        if st == 401:
            raise Abgelehnt("Die Grafikkarte nimmt den Schlüssel der Werkstatt (MODEL_KEY) nicht an.")
        if st not in (200, 202):
            raise Abgelehnt(f"Die Grafikkarte antwortet nicht ({st or b.get('fehler')}).")
        self.genommen = True
        ende = time.monotonic() + self.wait_s
        while not (b.get("state") == "ready" and b.get("alias") == modell):
            if b.get("holder") not in (None, HOLDER) and b.get("state") != "preparing":
                raise Abgelehnt(f"Die Grafikkarte hat jetzt {b.get('holder')}.")
            if time.monotonic() > ende:
                raise Abgelehnt(f"{modell} war nach {int(self.wait_s / 60)} Minuten nicht geladen (Zustand {b.get('state')}).")
            self.say(f"  {modell} lädt auf der Grafikkarte …")
            self.sleep(self.poll_s)
            st, b = http(self.url)
        every = max(1.0, int(b.get("renew_after") or 300) * 0.8)
        self.thread = threading.Thread(target=self._erneuern, args=(every,), daemon=True)
        self.thread.start()

    def _erneuern(self, every: float):
        while not self.stop.wait(every):
            st, b = http(self.url, "POST", self.key, {"model": self.modell, "ttl_s": LEASE_TTL_S, "holder": HOLDER})
            if st == 409 or (st == 200 and b.get("alias") not in (None, self.modell)):
                self.verloren = f"Die Grafikkarte ging während des Laufs an {b.get('holder') or b.get('alias') or 'jemand anderen'}."
                return
            if st in (200, 202):
                self.erneuert += 1

    def zurueckgeben(self):
        self.stop.set()
        if self.genommen:
            http(self.url, "DELETE", self.key, {"holder": HOLDER})
            self.genommen = False


# --- what was measured ------------------------------------------------------

def katalog(env: dict) -> list[dict]:
    st, b = http(env["MODEL_URL"] + "/models", key=env["MODEL_KEY"])
    if st != 200:
        raise Abgelehnt(f"llama nennt seine Modelle nicht ({st or b.get('fehler')}).")
    return b.get("data") or []


def arg(args: list[str], *names: str) -> str:
    for i, a in enumerate(args):
        if a in names and i + 1 < len(args):
            return args[i + 1]
    return ""


def preset(e: dict) -> dict:
    """the exact preset llama runs for this alias: file, quant, context, draft, CPU MoE; its text and hash"""
    st = e.get("status") or {}
    args = [str(a) for a in st.get("args") or []]
    text = st.get("preset") or ""
    datei = os.path.basename(arg(args, "--model", "-m") or (re.search(r"^model\s*=\s*(\S+)", text, re.M) or [None, ""])[1])
    quant = re.search(r"(UD-)?(I?Q\d+_[A-Z0-9_]+|Q\d+_\d|BF16|F16|F32)", datei, re.I)
    return {"id": e.get("id"), "label": e.get("label"), "short": e.get("short"), "household": bool(e.get("household")),
            "datei": datei, "quant": quant.group(0) if quant else "", "ctx": int(arg(args, "--ctx-size", "-c") or e.get("ctx") or 0),
            "draft": os.path.basename(arg(args, "--model-draft", "-md")), "draft_max": arg(args, "--spec-draft-n-max", "--draft-max"),
            "n_cpu_moe": arg(args, "--n-cpu-moe", "-ncmoe") or ("alle" if "--cpu-moe" in args else ""),
            "reasoning": arg(args, "--reasoning"), "args": args, "text": text,
            "hash": hashlib.sha256((text or " ".join(args)).encode()).hexdigest()[:10]}


def version(suite: str) -> str:
    return hashlib.sha256((HERE / "suiten" / f"{suite}.py").read_bytes()).hexdigest()[:12]


def pruefer_version() -> str:
    return hashlib.sha256((HERE / "pruefen.py").read_bytes() + (HERE / "spiel.mjs").read_bytes()).hexdigest()[:12]


def aufgaben(suite: str) -> list[dict]:
    ns: dict = {}
    exec(compile((HERE / "suiten" / f"{suite}.py").read_text(), f"suiten/{suite}.py", "exec"), ns)
    return [dict(a, suite=suite) for a in ns["AUFGABEN"]]


def gewaehlt(s: str) -> list[str]:
    return list(SUITEN) if s == "alle" else [s]


def schreiben(p: Path, data: dict):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    tmp.replace(p)


# --- one run ----------------------------------------------------------------

def fragen(env: dict, modell: str, a: dict, think: bool, timeout: float, seed: int = SEED) -> tuple[dict, str, str]:
    """(record, answer, reasoning); a request that failed is an error in the record, never a wrong answer"""
    body = {"model": modell, "messages": [{"role": "user", "content": a["prompt"]}],
            "max_tokens": a["max_tokens"] + (DENKEN_EXTRA if think else 0), "temperature": TEMPERATUR,
            "seed": seed, "cache_prompt": False, "chat_template_kwargs": {"enable_thinking": think}}
    t0 = time.monotonic()
    st, r = http(env["MODEL_URL"] + "/chat/completions", "POST", env["MODEL_KEY"], body, timeout)
    rec = {"zeit_s": round(time.monotonic() - t0, 1), "max_tokens": body["max_tokens"], "seed": seed}
    if st != 200:
        rec["fehler"] = f"HTTP {st}: {str(r.get('error') or r.get('fehler') or r)[:300]}" if st else f"keine Antwort: {r.get('fehler')}"
        return rec, "", ""
    try:
        ch = r["choices"][0]
        msg = ch.get("message") or {}
    except (KeyError, IndexError, TypeError):
        rec["fehler"] = "Antwort ohne choices"
        return rec, "", ""
    tm, us = r.get("timings") or {}, r.get("usage") or {}
    rec.update(served=r.get("model"), finish=ch.get("finish_reason"),
               tokens={"prompt": us.get("prompt_tokens", tm.get("prompt_n")), "antwort": us.get("completion_tokens", tm.get("predicted_n"))},
               gen_ms=tm.get("predicted_ms"), prompt_ms=tm.get("prompt_ms"),
               tok_s=round(tm["predicted_n"] / tm["predicted_ms"] * 1000, 1) if tm.get("predicted_ms") else None)
    if r.get("model") and r["model"] != modell:
        rec["fehler"] = f"geantwortet hat {r['model']}, nicht {modell}"
    return rec, msg.get("content") or "", msg.get("reasoning_content") or ""


def denken_name(think) -> str:
    return "wie die Arbeiter" if think is None else "an" if think else "aus"


def lauf(env: dict, modell: str, suiten: list[str], think: bool | None, say=print, sleep=time.sleep, n: int = WIEDERHOLUNGEN,
         modus: str = "einmal") -> dict:
    """one model, every task n times, then the scores. einmal: one request per task, the test holds the GPU lease.
    agent: each task a card on the Auftragsbrett, worked by the model's lane, which takes the lease itself;
    think is then the lane's (None), `claude` the Claude lane's reference run"""
    alle = katalog(env) if modell != agent.CLAUDE or modus != "agent" else []
    eintrag = {"id": modell, "lane": "claude"} if modell == agent.CLAUDE and modus == "agent" else \
        next((e for e in alle if e.get("id") == modell), None)
    if eintrag is None:
        raise Abgelehnt(f"llama kennt kein Modell {modell}." + (" claude gibt es nur agentisch." if modell == agent.CLAUDE else ""))
    if modus == "agent" and think is not None:
        raise Abgelehnt("--think gibt es nur mit --modus einmal: agentisch denkt das Modell, wie die Spur es fragt.")
    if modus == "einmal" and think is None:
        think = False
    fenster = int(eintrag.get("ctx") or eintrag.get("context_length") or 0)
    if modus == "agent" and modell != agent.CLAUDE and fenster < agent.MIN_FENSTER:
        raise Abgelehnt(f"{modell} hat ein Fenster von {fenster} Tokens; Hermes' Arbeiter braucht mindestens "
                        f"{agent.MIN_FENSTER}. Agentisch nicht messbar, nur --modus einmal.")
    jetzt = datetime.now().astimezone()
    lid = f"{jetzt:%Y%m%d-%H%M%S}-{re.sub(r'[^A-Za-z0-9.-]+', '_', modell)}-{modus}-{'denken' if think else 'direkt' if think is False else 'arbeiter'}"
    datei, antworten = ablage() / "laeufe" / f"{lid}.json", ablage() / "antworten" / lid
    antworten.mkdir(parents=True, exist_ok=True)
    liste = [(a, k) for s in suiten for a in aufgaben(s) for k in range(n)]
    erg = {"format": 1, "id": lid, "datum": jetzt.isoformat(timespec="seconds"), "ende": None, "modell": modell, "think": think,
           "modus": modus, "harness": agent.harness(modell) if modus == "agent" else "eine Anfrage je Aufgabe (chat/completions)",
           "budget": agent.grenzen() if modus == "agent" else None,
           "suiten": {s: {"version": version(s)} for s in suiten}, "pruefer": pruefer_version(),
           "anfrage": {"wiederholungen": n, "temperature": TEMPERATUR, "seeds": [SEED + k for k in range(n)], "cache_prompt": False,
                       "denken_extra_tokens": DENKEN_EXTRA if think else 0},
           "preset": preset(eintrag), "lease": None, "vollstaendig": False, "abbruch": None, "aufgaben": []}
    lease = brett = None
    try:
        if modus == "agent":
            say(f"{modell}: Karten auf dem Auftragsbrett, Spur {'claude' if modell == agent.CLAUDE else 'qwen'} "
                "(sie nimmt die Grafikkarte selbst) …")
            try:
                brett = agent.Brett(ablage() / "karten" / lid, modell)
            except RuntimeError as e:
                raise Abgelehnt(str(e)) from None
        elif not eintrag.get("household"):
            say(f"{modell}: nimmt die Grafikkarte (holder {HOLDER}) …")
            lease = Lease(env["MODEL_LEASE"], env["MODEL_KEY"], say=say, sleep=sleep)
            lease.nehmen(modell)
            eintrag = next((e for e in katalog(env) if e.get("id") == modell), eintrag)   # loaded now: its args
            erg["preset"], erg["lease"] = preset(eintrag), {"holder": HOLDER}
        timeout = float(os.environ.get("WERKSTATT_MODELLTEST_TIMEOUT") or 1800)
        for i, (a, k) in enumerate(liste, 1):
            stamm = f"{a['suite']}-{a['id']}-{k + 1}"
            if lease and lease.verloren:
                rec, text, denken = {"fehler": lease.verloren}, "", ""
            elif brett:
                say(f"  [{i}/{len(liste)}] {a['suite']}/{a['id']} ({k + 1}/{n}) als Karte …")
                rec, text = agent.aufgabe(brett, a, k, stamm, say=say, sleep=sleep)
                denken = ""
            else:
                say(f"  [{i}/{len(liste)}] {a['suite']}/{a['id']} ({k + 1}/{n}) …")
                rec, text, denken = fragen(env, modell, a, think, timeout, SEED + k)
                if lease and lease.verloren and not rec.get("fehler"):
                    rec["fehler"] = lease.verloren + " Diese Antwort zählt nicht."
            if text:
                (antworten / f"{stamm}.md").write_text(text)
                rec["antwort"] = f"antworten/{lid}/{stamm}.md"
            if denken:
                (antworten / f"{stamm}.denken.md").write_text(denken)
            erg["aufgaben"].append({"suite": a["suite"], "id": a["id"], "art": a["art"], "probe": k, **rec})
            schreiben(datei, erg)
            if brett and brett.abbruch:
                say("  " + brett.abbruch)
                break
    finally:
        if brett:
            brett.wegraeumen()
            if modell != agent.CLAUDE:   # the lane loaded it: the preset llama ran
                eintrag = next((e for e in katalog(env) if e.get("id") == modell), eintrag)
                erg["preset"] = preset(eintrag)
        if lease:
            lease.zurueckgeben()
            erg["lease"] = {"holder": HOLDER, "erneuert": lease.erneuert, "verloren": lease.verloren or None}
            say(f"{modell}: Grafikkarte zurückgegeben.")
        erg["ende"] = datetime.now().astimezone().isoformat(timespec="seconds")
        if lease and lease.verloren:
            erg["abbruch"] = lease.verloren
        elif brett and brett.abbruch:
            erg["abbruch"] = brett.abbruch
        elif len(erg["aufgaben"]) < len(liste):
            erg["abbruch"] = f"abgebrochen nach {len(erg['aufgaben'])} von {len(liste)} Aufgaben"
        if erg["aufgaben"]:
            schreiben(datei, erg)
        else:   # refused before the first task: nothing was measured, nothing is kept
            shutil.rmtree(antworten, ignore_errors=True)
    bewerten(erg, say=say)
    erg["vollstaendig"] = len(erg["aufgaben"]) == len(liste) and not any(t.get("fehler") for t in erg["aufgaben"])
    schreiben(datei, erg)
    return erg


def bewerten(erg: dict, say=print):
    """scores every answer of a run with today's checks; the GPU is free by then"""
    alle = {(a["suite"], a["id"]): a for s in SUITEN for a in aufgaben(s)}
    p = erg.get("preset") or {}
    namen = [erg["modell"], p.get("label") or "", p.get("short") or ""]
    for t in erg["aufgaben"]:
        a = alle.get((t["suite"], t["id"]))
        if t.get("fehler") or not t.get("antwort") or a is None:
            t["bewertung"] = None
            continue
        if t.get("blick_in_loesung"):
            t["bewertung"] = pruefen.bewertung(0.0, "gesperrt", grund="der Arbeiter las die Dateien des Modelltests: "
                                               + t["blick_in_loesung"])
            continue
        pfad = ablage() / t["antwort"]
        say(f"  bewertet {t['suite']}/{t['id']} ({'Richter' if a['art'] == 'rubrik' else 'Maschine'}) …")
        t["bewertung"] = pruefen.pruefen(a, pfad.read_text(), ablage=pfad.parent, namen=namen, stamm=pfad.stem)
    erg["bewertet"] = {"pruefer": pruefer_version(), "datum": datetime.now().astimezone().isoformat(timespec="seconds")}


def je_aufgabe(erg: dict, suite: str) -> dict:
    """task id → the scores of its samples (None: an error or not scored) and how it is scored"""
    out: dict = {}
    for t in erg["aufgaben"]:
        if t["suite"] == suite:
            b = t.get("bewertung") or {}
            d = out.setdefault(t["id"], {"punkte": [], "wie": b.get("wie"), "fehler": 0})
            d["punkte"].append(None if t.get("fehler") else b.get("punkte"))
            d["fehler"] += bool(t.get("fehler"))
            d["wie"] = d["wie"] or b.get("wie")
    return out


def mittel(xs: list) -> float | None:
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def streuung(xs: list) -> float:
    xs = [x for x in xs if x is not None]
    if len(xs) < 2:
        return 0.0
    m = sum(xs) / len(xs)
    return (sum((x - m) ** 2 for x in xs) / (len(xs) - 1)) ** 0.5


def summe(erg: dict, suite: str) -> dict:
    """per suite: the sum of each task's mean over its samples, split machine / judge; the spread is the
    standard deviation of the per-sample totals (sample k of every task as one pass)"""
    ts = [t for t in erg["aufgaben"] if t["suite"] == suite]
    pk = {"maschine": 0.0, "richter": 0.0}
    n = {"maschine": 0, "richter": 0}
    for d in je_aufgabe(erg, suite).values():
        m = mittel(d["punkte"])
        if m is not None and d["wie"] in pk:
            pk[d["wie"]] += m
            n[d["wie"]] += 1
    proben = sorted({t.get("probe", 0) for t in ts})
    durchgaenge = [sum((t.get("bewertung") or {}).get("punkte") or 0 for t in ts if t.get("probe", 0) == k and not t.get("fehler"))
                   for k in proben]
    tok = sum((t.get("tokens") or {}).get("antwort") or 0 for t in ts if t.get("gen_ms"))
    ms = sum(t.get("gen_ms") or 0 for t in ts)
    return {"punkte": round(pk["maschine"] + pk["richter"], 2), "streuung": round(streuung(durchgaenge), 2), "proben": len(proben),
            "von": len({t["id"] for t in ts}), "maschine": round(pk["maschine"], 2),
            "n_maschine": n["maschine"], "richter": round(pk["richter"], 2), "n_richter": n["richter"],
            "fehler": sum(1 for t in ts if t.get("fehler")),
            "offen": sum(1 for t in ts if not t.get("fehler") and (t.get("bewertung") or {}).get("punkte") is None),
            "tok_s": round(tok / ms * 1000, 1) if ms else erg.get("tok_s_gesamt"),
            "zuege": round(sum(t.get("zuege") or 0 for t in ts) / len(ts), 1) if ts and erg.get("modus") == "agent" else None,
            "repariert": sum(1 for t in ts if t.get("selbst_repariert")), "geprueft": sum(1 for t in ts if t.get("pruefungen")),
            "zeit_min": round(sum(t.get("zeit_s") or 0 for t in ts) / 60, 1) or erg.get("minuten")}


# --- the comparison ---------------------------------------------------------

def laeufe() -> list[dict]:
    out = []
    for p in sorted((ablage() / "laeufe").glob("*.json")):
        try:
            out.append(json.loads(p.read_text()))
        except (OSError, ValueError):
            pass
    return out


def preset_kurz(p: dict) -> str:
    if not p or p.get("unbekannt"):
        return "nicht aufgezeichnet"
    teile = [p.get("quant") or p.get("datei") or "?", f"ctx {p['ctx'] // 1024}k" if p.get("ctx") else ""]
    if p.get("draft"):
        teile.append(f"draft {p.get('draft_max') or '?'}")
    if p.get("n_cpu_moe"):
        teile.append(f"cpu-moe {p['n_cpu_moe']}")
    return " · ".join(t for t in teile if t) + f" ({p.get('hash', '?')})"


def tabelle(suite: str, alle: list[dict]) -> tuple[list[dict], list[dict]]:
    """(the latest run per model, preset and think at today's version, ranked; the latest at older versions).
    A complete run wins over a later incomplete one; an incomplete one stands only where nothing complete does."""
    v = version(suite)
    neu, alt = {}, {}
    for e in alle:
        if suite not in e.get("suiten", {}) or not any(t["suite"] == suite for t in e["aufgaben"]):
            continue
        key = (e["modell"], (e.get("preset") or {}).get("hash", "?"), e.get("think"), e.get("modus", "einmal"))
        ziel = neu if e["suiten"][suite]["version"] == v else alt
        if key not in ziel or (bool(e.get("vollstaendig")), e["datum"]) > (bool(ziel[key].get("vollstaendig")), ziel[key]["datum"]):
            ziel[key] = e
    zeile = lambda e: {"lauf": e, "s": summe(e, suite)}   # noqa: E731
    rang = sorted(map(zeile, neu.values()), key=lambda z: -z["s"]["punkte"])
    return rang, sorted(map(zeile, alt.values()), key=lambda z: z["lauf"]["datum"], reverse=True)


KOPF = ["Modell", "Preset", "Modus", "Denken", "Punkte (Mittel ± Streuung)", "Proben", "Maschine", "Richter", "Fehler / offen",
        "Züge Ø", "selbst repariert", "Tok/s", "Minuten", "Datum", "vollständig"]


def zellen(z: dict, alt: str = "") -> list[str]:
    e, s = z["lauf"], z["s"]
    return [e["modell"], preset_kurz(e.get("preset")), e.get("modus", "einmal"), denken_name(e.get("think")),
            f"{s['punkte']:g} ± {s['streuung']:g} / {s['von']}", str(s["proben"]),
            f"{s['maschine']:g} / {s['n_maschine']}", f"{s['richter']:g} / {s['n_richter']}" if s["n_richter"] else "–",
            f"{s['fehler']} / {s['offen']}", f"{s['zuege']:g}" if s["zuege"] is not None else "–",
            f"{s['repariert']} von {s['geprueft']}" if s["zuege"] is not None else "–", f"{s['tok_s']:g}" if s["tok_s"] else "–", f"{s['zeit_min']:g}" if s["zeit_min"] else "–",
            e["datum"][:16].replace("T", " "), ("ja" if e.get("vollstaendig") else "nein") + (f" ⚠ ältere Version {e['suiten'][alt]['version']}"
                                                                                if alt else "") + (" (importiert)" if e.get("importiert") else "")]


def matrix(suite: str, rang: list[dict]) -> tuple[list[str], list[list[str]]]:
    ids = [a["id"] for a in aufgaben(suite)]
    kopf = ["Aufgabe", "Art"] + [f"{z['lauf']['modell']} ({z['lauf'].get('modus', 'einmal')}{', denken' if z['lauf'].get('think') else ''})"
                                 for z in rang]
    arten = {a["id"]: ("Richter" if a["art"] == "rubrik" else "Maschine") for a in aufgaben(suite)}
    rows = []
    for i in ids:
        row = [i, arten[i]]
        for z in rang:
            d = je_aufgabe(z["lauf"], suite).get(i)
            gut = [x for x in (d or {}).get("punkte", []) if x is not None]
            if not d:
                row.append("–")
            elif not gut:
                row.append("Fehler" if d["fehler"] else "offen")
            else:   # mean (min–max over the samples), and how many samples failed
                row.append(f"{mittel(gut):.2f}" + (f" ({min(gut):.2f}–{max(gut):.2f})" if len(gut) > 1 else "")
                           + (f" {d['fehler']}× Fehler" if d["fehler"] else ""))
        rows.append(row)
    return kopf, rows


def md(kopf: list[str], rows: list[list[str]]) -> str:
    esc = lambda s: str(s).replace("|", "\\|")   # noqa: E731
    return "\n".join(["| " + " | ".join(map(esc, kopf)) + " |", "|" + "---|" * len(kopf)] + ["| " + " | ".join(map(esc, r)) + " |" for r in rows])


def htm(kopf: list[str], rows: list[list[str]]) -> str:
    th = "".join(f"<th>{html.escape(k)}</th>" for k in kopf)
    return f"<table><tr>{th}</tr>" + "".join("<tr>" + "".join(f"<td>{html.escape(str(c))}</td>" for c in r) + "</tr>" for r in rows) + "</table>"


ERKLAERUNG = ("Punkte: je Aufgabe 0 bis 1, gemittelt über die Proben (Temperatur 0.3, je Probe ein anderer Seed); "
              "± ist die Standardabweichung der Summen je Probe, in der Tabelle je Aufgabe steht Mittel (kleinster–größter Wert). „Maschine“ ist automatisch geprüft (Code mit Tests, Zahlen, JSON, Units, SQL, "
              "Spiel im Browser), „Richter“ blind nach Rubrik von Claude Code bewertet (das Modell als „Modell A“). "
              "„Fehler“ sind Anfragen, die keine Antwort brachten (zählen nicht als falsch, der Lauf ist dann unvollständig); "
              "„offen“ sind Antworten, die nicht bewertet werden konnten. Modus „agent“: jede Aufgabe als Karte für den "
              "Hermes-Arbeiter der Werkstatt (Werkzeuge, eigene Prüfung, Budget Züge und Zeit); „Züge Ø“ sind seine Anfragen an "
              "llama je Aufgabe, „selbst repariert“ zählt Proben, deren eigene Prüfung erst rot, später grün war (von denen, die "
              "geprüft haben). Je Modell, Preset und Denken steht der neueste vollständige "
              "Lauf (ein unvollständiger nur, wo es keinen vollständigen gibt). Direkt verglichen wird nur dieselbe Version einer Suite.")


def vergleich(suite: str, say=print) -> str:
    alle = laeufe()
    md_teile, html_teile = [f"# Modelltest — Vergleich ({datetime.now():%Y-%m-%d %H:%M})", ERKLAERUNG], []
    for s in gewaehlt(suite):
        rang, alt = tabelle(s, alle)
        kopf = ["#"] + KOPF
        rows = [[str(i)] + zellen(z) for i, z in enumerate(rang, 1)]
        teil = [f"## Suite {s} (Version {version(s)})", md(kopf, rows) if rows else "Noch kein Lauf mit dieser Version."]
        hteil = [f"<h2>Suite {html.escape(s)} <small>Version {version(s)}</small></h2>", htm(kopf, rows) if rows else "<p>Noch kein Lauf mit dieser Version.</p>"]
        if rang:
            mk, mr = matrix(s, rang)
            teil += [f"### {s}: je Aufgabe", md(mk, mr)]
            hteil += [f"<h3>{html.escape(s)}: je Aufgabe</h3>", htm(mk, mr)]
        if alt:
            ar = [zellen(z, alt=s) for z in alt]
            teil += [f"### {s}: ältere Versionen (nicht direkt vergleichbar)", md(KOPF, ar)]
            hteil += [f"<h3>{html.escape(s)}: ältere Versionen (nicht direkt vergleichbar)</h3>", htm(KOPF, ar)]
        if any(z["lauf"].get("importiert") for z in rang + alt):
            teil.append("Importiert: " + VORLAUF)
            hteil.append(f"<p>Importiert: {html.escape(VORLAUF)}</p>")
        md_teile += teil
        html_teile += hteil
        say("\n\n".join(teil) + "\n")
    text = "\n\n".join(md_teile) + "\n"
    (ablage()).mkdir(parents=True, exist_ok=True)
    (ablage() / "bericht.md").write_text(text)
    (ablage() / "bericht.html").write_text(
        "<!DOCTYPE html><html lang=de><meta charset=utf-8><meta name=viewport content='width=device-width'><title>Modelltest</title>"
        "<style>body{font:14px system-ui,sans-serif;margin:1em}table{border-collapse:collapse;margin:.5em 0 1.5em}"
        "td,th{border:1px solid #ccc;padding:.25em .5em;text-align:left}th{background:#f2f2f2}small{color:#666}</style>"
        f"<h1>Modelltest — Vergleich</h1><p>{html.escape(ERKLAERUNG)}</p>" + "".join(html_teile) + "</html>\n")
    say(f"Bericht: {ablage() / 'bericht.md'} und bericht.html")
    return text


# --- the prototype's results ------------------------------------------------

VORLAUF = ("Vorlauf vom 2026-12-05 (/workspace/modell-vergleich): Preset nicht aufgezeichnet, Temperatur 0.2/0.3 ohne Seed; "
           "basis ohne gespeicherte Antworten und Token nur für den ganzen Lauf; real neu bewertet mit den heutigen Prüfungen.")


def importieren(ordner: Path, say=print) -> list[str]:
    ids = []

    def lauf_neu(modell, think, suite, n):
        return {"format": 1, "id": f"vorlauf-{n:02d}-{modell}-{'denken' if think else 'direkt'}-{suite}", "datum": "2026-12-05T00:00:00",
                "ende": None, "modell": modell, "think": think, "suiten": {suite: {"version": "vorlauf-2026-12-05"}},
                "pruefer": None, "anfrage": {}, "preset": {"unbekannt": True, "hash": "vorlauf"}, "lease": None,
                "vollstaendig": True, "abbruch": None, "aufgaben": [], "importiert": True, "vorbehalt": VORLAUF}

    zeilen = (ordner / "ergebnisse.jsonl").read_text().splitlines() if (ordner / "ergebnisse.jsonl").exists() else []
    cur, fehler, n = None, "", 0
    for line in zeilen:
        try:
            j = json.loads(line)
        except ValueError:
            continue
        if "err" in j:
            fehler = j["err"]
            continue
        if "model" not in j:
            continue
        if cur is None:
            n += 1
            cur = lauf_neu(j["model"], j.get("think", False), "basis", n)
        if j.get("summary"):
            cur["minuten"], tok = j.get("minutes"), j.get("tokens")
            cur["tok_s_gesamt"] = round(tok / (j["minutes"] * 60), 1) if tok and j.get("minutes") else None
            cur["datum"] = f"2026-12-05T00:{n:02d}:00"
            cur["vollstaendig"] = not any(t.get("fehler") for t in cur["aufgaben"])
            schreiben(ablage() / "laeufe" / f"{cur['id']}.json", cur)
            ids.append(cur["id"])
            cur = None
            continue
        t = {"suite": "basis", "id": j["name"], "art": "code" if j.get("kind") == "code" else "zahl"}
        if fehler:
            t.update(fehler=fehler, bewertung=None)
        else:
            t["bewertung"] = pruefen.bewertung(1.0 if j.get("ok") else 0.0, pruefen.MASCHINE, grund="Vorlauf: nur ok/nicht ok")
        fehler = ""
        cur["aufgaben"].append(t)
    real = ordner / "real"
    meta = {}
    for line in (real / "lauf.jsonl").read_text().splitlines() if (real / "lauf.jsonl").exists() else []:
        try:
            j = json.loads(line)
            meta[(j["model"], j["case"])] = j
        except (ValueError, KeyError):
            pass
    for n, d in enumerate(sorted(p for p in real.iterdir() if p.is_dir()) if real.exists() else [], 1):
        erg = lauf_neu(d.name, False, "real", n)
        erg["datum"] = f"2026-12-05T01:{n:02d}:00"
        ziel = ablage() / "antworten" / erg["id"]
        ziel.mkdir(parents=True, exist_ok=True)
        for a in aufgaben("real"):
            m, f = meta.get((d.name, a["id"])) or {}, d / f"{a['id']}.md"
            t = {"suite": "real", "id": a["id"], "art": a["art"], "served": m.get("served"), "finish": m.get("finish"),
                 "zeit_s": m.get("s"), "tokens": {"antwort": m.get("tokens")}}
            if m.get("err") or not f.exists():
                t["fehler"] = m.get("err") or "keine Antwort gespeichert"
            else:
                shutil.copyfile(f, ziel / f"real-{a['id']}.md")
                t["antwort"] = f"antworten/{erg['id']}/real-{a['id']}.md"
            erg["aufgaben"].append(t)
        say(f"{erg['id']}: bewertet die Antworten …")
        bewerten(erg, say=say)
        erg["vollstaendig"] = not any(t.get("fehler") for t in erg["aufgaben"])
        schreiben(ablage() / "laeufe" / f"{erg['id']}.json", erg)
        ids.append(erg["id"])
    return ids


# --- the command ------------------------------------------------------------

def kurz(erg: dict) -> str:
    teile = []
    for s in erg["suiten"]:
        z = summe(erg, s)
        teile.append(f"{s} {z['punkte']:g} ± {z['streuung']:g}/{z['von']}" + (f" ({z['fehler']} Fehler)" if z["fehler"] else ""))
    return f"{erg['modell']} ({erg.get('modus', 'einmal')}, denken {denken_name(erg['think'])}): " + ", ".join(teile) + \
        ("" if erg["vollstaendig"] else " — UNVOLLSTÄNDIG" + (f": {erg['abbruch']}" if erg.get("abbruch") else ""))


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="werkstatt modelltest", description="Die Modelle der Box testen und vergleichen.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("modelle", nargs="+")
    r.add_argument("--suite", choices=SUITEN + ("alle",), default="alle")
    r.add_argument("--modus", choices=("agent", "einmal"), default="agent",
                   help="agent: jede Aufgabe als Karte für den Hermes-Arbeiter (Standard); einmal: eine Anfrage je Aufgabe")
    r.add_argument("--think", choices=("an", "aus"), default=None,
                   help="Standard: einmal aus; agent wie die Arbeiter der Spur (nichts hinzugefügt)")
    r.add_argument("--wiederholungen", type=int, default=WIEDERHOLUNGEN, help="Proben je Aufgabe (Standard 3)")
    v = sub.add_parser("vergleich")
    v.add_argument("--suite", choices=SUITEN + ("alle",), default="alle")
    b = sub.add_parser("bewerten")
    b.add_argument("laeufe", nargs="+")
    i = sub.add_parser("import")
    i.add_argument("ordner")
    sp = sub.add_parser("spiel")
    sp.add_argument("datei")
    a = ap.parse_args(argv)
    say = lambda s: print(s, flush=True)   # noqa: E731
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))   # the lease is given back in lauf's finally
    try:
        if a.cmd == "run":
            env, code = umgebung(), 0
            for m in a.modelle:
                try:
                    erg = lauf(env, m, gewaehlt(a.suite), None if a.think is None else a.think == "an", say=say,
                               n=max(1, a.wiederholungen), modus=a.modus)
                except Abgelehnt as e:
                    say(f"{m}: {e}")
                    code = 3 if code == 0 else code
                    continue
                say(kurz(erg))
                say(f"  Ergebnis: {ablage() / 'laeufe' / (erg['id'] + '.json')}")
                code = code or (0 if erg["vollstaendig"] else 1)
            return code
        if a.cmd == "vergleich":
            vergleich(a.suite, say=say)
            return 0
        if a.cmd == "bewerten":
            for lid in a.laeufe:
                p = ablage() / "laeufe" / f"{Path(lid).stem}.json"
                erg = json.loads(p.read_text())
                bewerten(erg, say=say)
                schreiben(p, erg)
                say(kurz(erg))
            return 0
        if a.cmd == "import":
            ids = importieren(Path(a.ordner), say=say)
            say(f"{len(ids)} Läufe importiert, als Vorlauf markiert.")
            return 0
        f = Path(a.datei)
        got = pruefen.spiel_urteil(pruefen.spiel_pruefen(f, f.with_suffix(".png")))
        say(json.dumps(got, ensure_ascii=False, indent=1))
        return 0 if got["punkte"] is not None else 1
    except Abgelehnt as e:
        print("werkstatt modelltest:", e, file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

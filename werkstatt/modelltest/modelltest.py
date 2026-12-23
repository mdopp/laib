#!/usr/bin/env python3
"""`werkstatt modelltest`: the box's local models, tested the same way any
time and compared (owner 2026-12-05: „Baue die Tests für die Modelle bitte
so, dass wir diese jederzeit mit anderen Modellen wiederholen können und die
Ergebnisse verglichen werden können.“). In the Werkstatt, not in Laib: Laib
stays minimal (owner 2026-12-04), this changes nothing on the box.

  werkstatt modelltest run <modell>… [--suite basis|real|schwer|offen|haushalt|spiele|skills|alle] [--modus agent|einmal]
                   [--denken aus|niedrig|mittel|hoch|maximal] [--wiederholungen N] [--skill <name> | --ohne-skill <name>]
                   [--web an|aus] [--ton]
      one model after the other, each task N times (default 3); the table
      shows mean and spread. --modus agent (the default, owner 2026-12-05:
      „Da wir agentisch arbeiten, sollte es den Modellen erlaubt sein zu
      testen und nachzubessern.“): each task is a card on the Auftragsbrett
      (agent.py), bound to the model and worked by its lane as any card
      (`claude`, `claude-sonnet`, `claude-opus`: the Claude lane as a reference); the lane takes the GPU
      lease itself. --modus einmal: one request per task to llama's OpenAI
      API (temperature 0.3, seeds 42, 43, …); a model that
      is not the household's gets the GPU lease (holder modelltest) and
      gives it back at the end, always. One result file per model; answers
      kept beside it. The A/B of a guide skill, agentically on llama's
      models: --skill <name> preloads it into every card's worker,
      --ohne-skill <name> takes it away (not offered, not loadable); without
      either the worker sees every skill and decides itself. --denken <stufe>
      (--think is the same): llama's thinking off, or on with a budget per
      answer (niedrig 1024, mittel 4096, hoch 16384 tokens, maximal none:
      reasoning_budget_tokens), one-shot per request and agentically for every
      request of the worker; the Claude lane's --effort low, medium, high, max.
      Each setting is recorded in the run and is its own row; vergleich sets a
      model's levels side by side. --web an, agentically the default (owner
      2026-12-07: a model is tested with its tools): the card's worker gets
      the box's web search (SearXNG through Frage), and a run is refused at
      its start when the box has none; --web aus only to measure again as
      before laib#1400 (runs without the setting count as aus); its own
      column. alle is basis, real and schwer; offen (current public facts,
      suiten/offen.py) runs only when named, and not past a task's expiry. haushalt (the Bote's daily
      work) runs alone and as the Bote: each task one message to Hermes with the Bote's profile against the fakes
      of a made-up house (bote.py), the test holding the lease; scored by machine (bote_pruefen.py), --ton
      judges the replies' tone beside the points. spiele (the two hardest tasks, a voxel world with agents and
      a pinball, 180 minutes a card) runs only when named; each game, once scored, goes to the Spielhalle
      (spielhalle.py), where the family plays it. Tokens, model calls, time and llama's tok/s
      are recorded per task (metriken.py) and shown per model.
  werkstatt modelltest vergleich [--suite …]
      the table across all stored runs (the latest per model, preset,
      thinking level, mode and skill), the cost per model (tokens per task and
      per point, tok/s, minutes) and bericht.md / bericht.html beside them.
  werkstatt modelltest bewerten <lauf-id>…
      scores stored answers again with today's checks (the judge too).
  werkstatt modelltest nachmessen <lauf-id>…
      an agentic run on llama's lane: each card's decode and prefill tok/s and
      the share of drafted tokens llama kept, read from llama's log over the
      card's window (llamalog.py; a run does it itself at its end). A card
      from before the window was recorded (2026-12-07) or older than the
      journal keeps stays „–“.
  werkstatt modelltest senden
      every stored run to the page Modelltest (the app modelltest, apps.<domain>/modelltest/; senden.py): a run
      goes there by itself after every task and at its end; this sends them all again (a backfill).
  werkstatt modelltest spielhalle
      every stored game (the asteroid game of real, spiele's voxel and flipper) to the Spielhalle again (the backfill;
      spielhalle.py): a run sends its games by itself once they are scored.
  werkstatt modelltest sofort
      „Jetzt starten“ of the page: every minute it asks the page for items marked sofort and runs them at once, in
      their order, as soon as no other test runs and nobody holds the GPU (plan.py); the Werkstatt's entrypoint keeps
      it running. One test at a time: run, plan and sofort share one lock (sperre.py); a run waits for the one before.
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
import argparse, base64, hashlib, html, json, os, re, shutil, signal, subprocess, sys, threading, time, urllib.error, urllib.request
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import agent, bote, bote_pruefen, leiter, llamalog, metriken, plan, pruefen, senden, sperre, spielhalle  # noqa: E402

SUITEN = ("basis", "real", "schwer", "offen", "haushalt", "spiele", "skills")
ALLE = ("basis", "real", "schwer")      # `run --suite alle`: offen, haushalt and spiele only when named (offen's truths
                                        # expire; haushalt is the Bote; spiele's two games take an hour a card)
BOTE = "haushalt"                       # the suite that runs as the Bote (bote.py), not as cards
SPIELE = "spiele"                       # the games: their version carries each card's brief (laib-apps#29)
WEB = ("aus", "an")
HOLDER = "modelltest"
LEASE_TTL_S = 3600
SEED = 42                      # sample k is asked with seed SEED + k
TEMPERATUR = 0.3               # samples differ by seed; one sample was too noisy (owner's real-case run, 2026-12-05)
WIEDERHOLUNGEN = 3
# the thinking levels (owner 2026-12-06: „unterschiedliche Denkstufen“): llama's thinking switch plus a budget in
# tokens per answer (b12973's per-request reasoning_budget_tokens; -1 none), and the Claude lane's effort
DENKSTUFEN = {"aus": 0, "niedrig": 1024, "mittel": 4096, "hoch": 16384, "maximal": -1}
CLAUDE_AUFWAND = {"niedrig": "low", "mittel": "medium", "hoch": "high", "maximal": "max"}   # Claude Code's --effort
DENKEN_OFFEN = 32768           # one-shot, maximal: the reasoning gets this many tokens on top of the task's own
SKILLS = HERE.parent / "guide" / "skills"   # the guide's skills, as the lanes get them (/opt/werkstatt/guide/skills)


class Abgelehnt(Exception):
    """a refusal: exit 3, the sentence as it is"""


def ablage() -> Path:
    return Path(os.environ.get("WERKSTATT_MODELLTEST_DIR") or "/workspace/modelltest")


def umgebung() -> dict:
    """MODEL_URL, MODEL_KEY, MODEL_LEASE, SUCHE_URL: the environment, else the entrypoint's 0600 file"""
    env = {k: os.environ.get(k, "") for k in ("MODEL_URL", "MODEL_KEY", "MODEL_LEASE")}
    env["SUCHE_URL"] = os.environ.get("WERKSTATT_SUCHE_URL", "")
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
    """the suite's hash; haushalt's with its house's fakes and the Bote's profile, which are its conditions; spiele's
    with each game's brief as its card gets it (the self-test and the loop live in agent.py: 2026-12-10's three
    prompts carried one version, laib-apps#29)"""
    teile = [HERE / "suiten" / f"{suite}.py"] + ([HERE / "haus.py", bote.PROFIL] if suite == BOTE else [])
    briefe = [agent.brief(a, agent.ABLAGE[a["art"]][0]).encode() for a in aufgaben(suite)] if suite == SPIELE else []
    return hashlib.sha256(b"".join([p.read_bytes() for p in teile] + briefe)).hexdigest()[:12]


def pruefer_version() -> str:
    return hashlib.sha256(b"".join((HERE / f).read_bytes() for f in ("pruefen.py", "lesbar.py", "spiel.mjs", "seite.mjs", "blick.mjs", "bote_pruefen.py"))).hexdigest()[:12]


def modul(suite: str) -> dict:
    ns: dict = {}
    exec(compile((HERE / "suiten" / f"{suite}.py").read_text(), f"suiten/{suite}.py", "exec"), ns)
    return ns


def aufgaben(suite: str) -> list[dict]:
    return [dict(a, suite=suite) for a in modul(suite)["AUFGABEN"]]


def gewaehlt(s: str, zum_lauf: bool = False) -> list[str]:
    """the suites of a choice: alle to run is ALLE, alle to compare every suite"""
    return list(ALLE if zum_lauf else SUITEN) if s == "alle" else [s]


def abgelaufen(suiten: list[str], heute: str | None = None) -> list[str]:
    """the tasks whose truth expired (`ablauf`, offen): scored against it they would measure the past"""
    heute = heute or datetime.now().date().isoformat()
    return [f"{a['suite']}/{a['id']} (bis {a['ablauf']})" for s in suiten for a in aufgaben(s) if a.get("ablauf") and a["ablauf"] < heute]


def web_von(e: dict) -> str:
    """a run's web setting; runs before laib#1400 had none: aus"""
    return e.get("web") if e.get("web") in WEB else "aus"


def schreiben(p: Path, data: dict):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    tmp.replace(p)
    if p.parent.name == "laeufe":   # a run: to its page too, with its tasks' catalogue (senden.py; never fails the run)
        senden.lauf(mit_katalog(data), ablage())


def mit_katalog(erg: dict) -> dict:
    """the run as the page gets it: with the catalogue of its suites (plan.py) and each task's answers (mit_antworten),
    never stored in the run's file"""
    erg = mit_antworten(erg)
    suiten = [s for s in erg.get("suiten") or {} if s in SUITEN]
    try:
        return dict(erg, katalog=plan.katalog(suiten, aufgaben, version)) if suiten else erg
    except Exception:   # noqa: BLE001 — a suite file that does not load: the run goes without it
        return erg


ANTWORT_ZEICHEN = 40000     # an answer's text on the page, at most (the largest so far: a game, 29 KB)
BILD_BYTES = 256 << 10      # a game's screenshot beside its answer, at most


def antwort_lesen(rel, binaer: bool = False) -> str | None:
    """a stored answer for the page, only from antworten/: its text (cut at ANTWORT_ZEICHEN), or a picture as base64"""
    basis = (ablage() / "antworten").resolve()
    p = (ablage() / str(rel)).resolve()
    if not isinstance(rel, str) or basis not in p.parents or not p.is_file():
        return None
    if binaer:
        return base64.b64encode(p.read_bytes()).decode() if p.stat().st_size <= BILD_BYTES else None
    t = p.read_text(errors="replace")
    return t if len(t) <= ANTWORT_ZEICHEN else t[:ANTWORT_ZEICHEN] + "\n… (gekürzt)"


def mit_antworten(erg: dict) -> dict:
    """each task with its answers' text (owner 2026-12-10: „fehlen da … Antworten?“): the final one, the first tier's
    when it was replaced, and a game's screenshot beside it; read from antworten/, which only dev writes"""
    if not erg.get("aufgaben"):
        return erg
    aufg = []
    for t in erg["aufgaben"]:
        t = dict(t)
        for feld in ("antwort", "antwort_erste"):
            if (text := antwort_lesen(t.get(feld))) is not None:
                t[feld + "_text"] = text
        for n in ("erwartung", "auswertung"):   # a game's thesis and evaluation (owner 2026-12-10)
            if (text := antwort_lesen((t.get("protokoll") or {}).get(n))) is not None:
                t[n + "_text"] = text
        if isinstance(t.get("antwort"), str) and (bild := antwort_lesen(re.sub(r"\.\w+$", ".png", t["antwort"]), True)):
            t["antwort_bild"] = bild
        aufg.append(t)
    return dict(erg, aufgaben=aufg)


def stand(erg: dict, n: int, von: int, a: dict | None = None, k: int = 0, laeuft: bool = True, karte: str | None = None,
          danach: list[str] | None = None) -> dict:
    """what runs now, for the page (senden.fortschritt), from the plan and the command line alike: the run, task n of
    m with its name and its card on the Auftragsbrett once it has one, since when, how often each task runs, and the
    models a command line still has after this one"""
    jetzt = datetime.now().astimezone().isoformat(timespec="seconds")
    return {"laeuft": laeuft, "lauf": erg["id"], "modell": erg["modell"], "suiten": list(erg["suiten"]), "n": n, "von": von,
            "plan": erg.get("plan"), "wiederholungen": (erg.get("anfrage") or {}).get("wiederholungen") or 1,
            "danach": list(danach or []),
            "bedingungen": " · ".join([erg["modus"], "Leiter: ohne Denken, dann Prüfung und Neuversuch maximal" if erg.get("leiter")
                                       else f"Denken {denken_name(stufe_von(erg))}",
                                       "mit Websuche" if web_von(erg) == "an" else "ohne Websuche"]
                                      + ([skill_name(erg["skill"])] if erg.get("skill") else [])),
            "aufgabe": {"suite": a["suite"], "id": a["id"], "titel": _titel(a), "probe": k, "seit": jetzt, "karte": karte}
            if a else None,
            "start": erg["datum"], "ende": None if laeuft else jetzt}


def _titel(a: dict) -> str | None:
    """the task's name as the page's catalogue has it (plan.titel); None when it has no prompt to take it from"""
    try:
        return plan.titel(a)
    except (KeyError, TypeError):
        return None


def abgelehnt(modell: str, grund: str):
    """a test the Werkstatt refused before its first task (the GPU someone else's, a model it does not know): said on
    the page too, as the plan's items say theirs"""
    senden.fortschritt({"laeuft": False, "modell": modell, "abgelehnt": str(grund)[:400],
                        "ende": datetime.now().astimezone().isoformat(timespec="seconds")})


# --- one run ----------------------------------------------------------------

def denk_extra(stufe: str) -> int:
    """the tokens a one-shot answer gets on top of the task's own for its thinking"""
    b = DENKSTUFEN[stufe]
    return DENKEN_OFFEN if b < 0 else b


# a template that thinks by effort, not by enable_thinking (Inkling 2; laib templates/llama/README.md): the level as
# its reasoning_effort too, so „maximal“ is maximal there and „aus“ its lowest. Only to such a preset: another
# template may refuse the word (2026-12-10: Bonsai 27B's raises on „max“, it knows low, medium and high; llama: HTTP 500)
AUFWAND = {"aus": "none", "niedrig": "low", "mittel": "medium", "hoch": "high", "maximal": "max"}


def nach_aufwand(e: dict | None) -> bool:
    """does this preset think by effort? Its llama args carry --reasoning-effort (or its preset text the key), as
    llama's list gives them (katalog); the same test as werkstatt/brett_route.py nach_aufwand"""
    st = (e or {}).get("status") or {}
    return "--reasoning-effort" in [str(a) for a in st.get("args") or []] \
        or bool(re.search(r"^\s*reasoning-effort\s*=", str(st.get("preset") or ""), re.M))


def denk_kwargs(stufe: str, aufwand: bool = False) -> dict:
    """llama's chat_template_kwargs for a thinking level; aufwand: the preset thinks by effort (nach_aufwand)"""
    return {"enable_thinking": stufe != "aus", **({"reasoning_effort": AUFWAND[stufe]} if aufwand else {})}


def fragen(env: dict, modell: str, a: dict, stufe: str, timeout: float, seed: int = SEED,
           eintrag: dict | None = None) -> tuple[dict, str, str]:
    """(record, answer, reasoning); a request that failed is an error in the record, never a wrong answer.
    stufe: a thinking level; on, llama gets enable_thinking and the level's budget (reasoning_budget_tokens);
    eintrag: the preset's entry in llama's list, its effort too when it thinks by effort"""
    think = stufe != "aus"
    body = {"model": modell, "messages": [{"role": "user", "content": a["prompt"]}],
            "max_tokens": a["max_tokens"] + denk_extra(stufe), "temperature": TEMPERATUR,
            "seed": seed, "cache_prompt": False, "chat_template_kwargs": denk_kwargs(stufe, nach_aufwand(eintrag))}
    if think and DENKSTUFEN[stufe] > 0:
        body["reasoning_budget_tokens"] = DENKSTUFEN[stufe]
    return anfrage(env, body, timeout)


def anfrage(env: dict, body: dict, timeout: float) -> tuple[dict, str, str]:
    """one request to llama's chat API: (record, answer, reasoning); a failure is an error in the record"""
    modell = body["model"]
    t0 = time.monotonic()
    st, r = http(env["MODEL_URL"] + "/chat/completions", "POST", env["MODEL_KEY"], body, timeout)
    rec = {"zeit_s": round(time.monotonic() - t0, 1), "max_tokens": body["max_tokens"], "seed": body.get("seed")}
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
    gedacht = (msg.get("reasoning_content") or "").strip()
    denk = ((us.get("completion_tokens_details") or {}).get("reasoning_tokens")
            if isinstance(us.get("completion_tokens_details"), dict) else None)
    rec.update(served=r.get("model"), finish=ch.get("finish_reason"), zuege=1,
               tokens={"prompt": us.get("prompt_tokens", tm.get("prompt_n")), "antwort": us.get("completion_tokens", tm.get("predicted_n")),
                       # llama counts no thinking apart (b12973): with thoughts it is unknown, without them 0
                       "denken": denk if denk is not None else (None if gedacht else 0),
                       "cache": (us.get("prompt_tokens_details") or {}).get("cached_tokens", tm.get("cache_n"))
                       if isinstance(us.get("prompt_tokens_details") or {}, dict) else tm.get("cache_n")},
               gen_ms=tm.get("predicted_ms"), prompt_ms=tm.get("prompt_ms"),
               tok_s=round(tm["predicted_n"] / tm["predicted_ms"] * 1000, 1) if tm.get("predicted_ms") else None,
               prefill_tok_s=round(tm["prompt_n"] / tm["prompt_ms"] * 1000, 1) if tm.get("prompt_ms") and tm.get("prompt_n") else None)
    if tm.get("draft_n"):   # a drafter or an MTP head guessed ahead: how many of its tokens llama kept (b12973's timings)
        rec["llama"] = {"anfragen": 1, "gen_n": tm.get("predicted_n"), "gen_ms": tm.get("predicted_ms"), "prompt_n": tm.get("prompt_n"),
                        "prompt_ms": tm.get("prompt_ms"), "draft_ok": tm.get("draft_n_accepted"), "draft_n": tm["draft_n"]}
    if r.get("model") and r["model"] != modell:
        rec["fehler"] = f"geantwortet hat {r['model']}, nicht {modell}"
    return rec, msg.get("content") or "", msg.get("reasoning_content") or ""


def stufe_von(e: dict) -> str | None:
    """a run's thinking level (None: the lane's own); runs before the levels said only an or aus"""
    if e.get("denken") in DENKSTUFEN:
        return e["denken"]
    return None if e.get("think") is None else "an" if e["think"] else "aus"


def denken_name(stufe: str | None) -> str:
    return "wie die Arbeiter" if stufe is None else stufe


def skill_name(skill) -> str:
    """the run's skill setting as the table says it"""
    if not skill:
        return "–"
    if skill["name"] == agent.NACH_ART:
        return "mit Skills nach Art"
    return f"{'mit' if skill['wie'] == 'geladen' else 'ohne'} {skill['name']}"


def skill_pruefen(skill: dict | None, modus: str, ref: bool):
    """the A/B of a skill: agentically, on llama's lane, a skill the guide has"""
    if not skill:
        return
    if modus != "agent":
        raise Abgelehnt("--skill und --ohne-skill gibt es nur agentisch: eine einzelne Anfrage bekommt keine Skills.")
    if ref:
        raise Abgelehnt("--skill und --ohne-skill gibt es für llamas Modelle (Spur qwen), nicht für die Claude-Spur.")
    if skill == {"name": agent.NACH_ART, "wie": "geladen"}:
        return
    if not (SKILLS / skill["name"] / "SKILL.md").is_file():
        da = ", ".join(sorted(p.name for p in SKILLS.iterdir() if (p / "SKILL.md").is_file())) if SKILLS.is_dir() else "keine"
        raise Abgelehnt(f"Den Skill {skill['name']} hat der Leitfaden nicht ({SKILLS}). Es gibt: {da}.")


SUCHE_FEHLT = ("Agentisch wird mit Websuche getestet, aber {grund}. Erst die Websuche der Box einschalten (Vorlage "
               "werkstatt mit SUCHE_URL, Frage mit /searxng), oder ausdrücklich --web aus, nur um alte Vergleiche "
               "nachzumessen.")


def suche_pruefen(env: dict, timeout: float = 15):
    """the box's search answers, before a card goes up (laib#1400): a run ordered with the web never runs without it"""
    url = (env.get("SUCHE_URL") or "").rstrip("/")
    if not url:
        raise Abgelehnt(SUCHE_FEHLT.format(grund="diese Werkstatt hat keine Suche (WERKSTATT_SUCHE_URL fehlt)"))
    try:
        with urllib.request.urlopen(f"{url}/search?q=laib&format=json", timeout=timeout) as r:
            json.loads(r.read() or b"null")["results"]
    except Exception as e:   # noqa: BLE001 — any way of not answering is the same sentence
        raise Abgelehnt(SUCHE_FEHLT.format(grund=f"die Suche der Box unter {url} antwortet nicht ({type(e).__name__})")) from None


def bote_lauf_pruefen(suiten: list[str], modus: str, ref: bool, skill: dict | None, web: str | None) -> tuple[str, str]:
    """haushalt runs as the Bote, alone: (modus, web) or a refusal in one sentence"""
    if suiten != [BOTE]:
        raise Abgelehnt("haushalt läuft für sich (--suite haushalt): es misst den Boten, nicht Karten.")
    if ref:
        raise Abgelehnt("haushalt misst llamas Modelle als Boten; die Claude-Spur ist kein Bote.")
    if modus == "einmal":
        raise Abgelehnt("haushalt ist immer ein Gespräch mit Werkzeugen (Hermes als Bote), nie eine einzelne Anfrage.")
    if skill:
        raise Abgelehnt("--skill und --ohne-skill gibt es für haushalt nicht: der Bote hat keine Skills.")
    if web == "an":
        raise Abgelehnt("--web an gibt es für haushalt nicht: Frage ist dort ein Fake mit fester Antwort, keine Websuche.")
    return "bote", "aus"


def lauf(env: dict, modell: str, suiten: list[str], denken: str | None, say=print, sleep=time.sleep, n: int = WIEDERHOLUNGEN,
         modus: str = "einmal", skill: dict | None = None, web: str | None = None, ton: bool = False,
         plan_nr: int | None = None, danach: list[str] | None = None) -> dict:
    """one model, every task n times, then the scores. haushalt: each task one message to Hermes with the Bote's
    profile against the fakes of a made-up house (bote.py), the test holding the lease; the first sample of a task
    cold, the others warm; ton: the reply's tone judged beside the points. einmal: one request per task, the test holds the GPU lease.
    agent: each task a card on the Auftragsbrett, worked by the model's lane, which takes the lease itself;
    `claude(-sonnet|-opus)` the Claude lane's reference run. denken: a level of DENKSTUFEN, None the lane's own
    (einmal: aus); llama gets thinking on or off and the level's budget, the Claude lane its effort.
    skill {"name", "wie": "geladen"|"aus"}: the A/B of one guide skill (agentically, llama's lane). web an: the
    card's worker gets the box's web search (either lane); the default agentically (owner 2026-12-07: a model is
    tested with its tools), refused at the start when the box has no search; aus only to measure again as before
    (and always one request each, which has no tool). `leiter:a[>b]`: the ladder (leiter.py), thinking off, then a check
    and a rework at maximal. plan_nr: the page's plan item this run is (plan.py); danach: the models a command line
    runs after this one (said on the page)"""
    if (lt := leiter.teile(modell)) is not None:
        leiter_pruefen_auftrag(lt, modus, denken)
        modell, denken = leiter.name(*lt), "aus"
    if (teile := agent.route_teile(modell)) is not None:   # written out: `route:` alone is the standard ladder
        modell = agent.ROUTE + ">".join(n + (f"@{st}" if st else "") for n, st in teile)
    route = agent.route_von(modell)
    if route is not None:
        route_pruefen(route, modus)
        for stufe_modell, st in teile:
            if st is not None and st not in DENKSTUFEN:
                raise Abgelehnt(f"Die Denkstufe {st} (bei {stufe_modell}) gibt es nicht ({', '.join(DENKSTUFEN)}).")
    start = route[0] if route else lt[0] if lt else modell   # a route's card starts on its first model (laib ADR 0040)
    ref = agent.claude(modell)
    if BOTE in suiten:
        modus, web = bote_lauf_pruefen(suiten, modus, ref, skill, web)
    alle = katalog(env) if not ref or modus != "agent" else []
    eintrag = {"id": modell, "lane": "claude"} if ref and modus == "agent" else \
        next((e for e in alle if e.get("id") == start), None)
    plan.modelle_senden(alle)   # the page offers the box's models (plan.py), also when this run is refused below
    for m in route or lt or []:
        if not any(e.get("id") == m for e in alle):
            raise Abgelehnt(f"llama kennt kein Modell {m} (aus {modell}).")
    if eintrag is None:
        raise Abgelehnt(f"llama kennt kein Modell {modell}." + (f" {modell} gibt es nur agentisch." if ref else ""))
    if denken is not None and denken not in DENKSTUFEN:
        raise Abgelehnt(f"Die Denkstufe {denken} gibt es nicht ({', '.join(DENKSTUFEN)}).")
    if ref and denken == "aus":
        raise Abgelehnt("Claude Code denkt immer etwas: für die Claude-Spur gibt es --denken niedrig, mittel, hoch "
                        "und maximal (sein --effort low bis max), nicht aus.")
    skill_pruefen(skill, modus, ref)
    if modus == "bote" and (grund := bote.hermes_bereit()):
        raise Abgelehnt(grund)
    if web is None:
        web = "an" if modus == "agent" else "aus"
    if web not in WEB:
        raise Abgelehnt(f"--web {web} gibt es nicht (an, aus).")
    if web == "an" and modus != "agent":
        raise Abgelehnt("--web an gibt es nur agentisch: eine einzelne Anfrage hat kein Werkzeug, auch keine Suche.")
    if web == "an":
        suche_pruefen(env)
    if alt := abgelaufen(suiten):
        raise Abgelehnt("Die Wahrheit dieser Aufgaben ist abgelaufen und muss neu erfasst werden (guide/modelltest.md, "
                        "„Die Wahrheiten von offen auffrischen“): " + ", ".join(alt) + ".")
    if modus in ("einmal", "bote") and denken is None:
        denken = "aus"   # the Bote thinks only on „/model denken“
    think = None if denken is None else denken != "aus"
    for e in [eintrag] + [e for e in alle if e.get("id") in (route or [])[1:] + list(lt or ())[1:]]:
        fenster = int(e.get("ctx") or e.get("context_length") or 0)
        if modus in ("agent", "bote") and not ref and fenster < agent.MIN_FENSTER:
            raise Abgelehnt(f"{e.get('id')} hat ein Fenster von {fenster} Tokens; Hermes' Arbeiter braucht mindestens "
                            f"{agent.MIN_FENSTER}. Agentisch nicht messbar, nur --modus einmal.")
    jetzt = datetime.now().astimezone()
    lid = f"{jetzt:%Y%m%d-%H%M%S}-{re.sub(r'[^A-Za-z0-9.-]+', '_', modell)}-{modus}-" \
        + ('leiter' if lt else 'arbeiter' if denken is None else 'direkt' if denken == 'aus' else f'denken-{denken}') \
        + (f"-{'mit' if skill['wie'] == 'geladen' else 'ohne'}-{skill['name']}" if skill else "") + ("-web" if web == "an" else "")
    datei, antworten = ablage() / "laeufe" / f"{lid}.json", ablage() / "antworten" / lid
    antworten.mkdir(parents=True, exist_ok=True)
    datei.parent.mkdir(parents=True, exist_ok=True)
    for p in (datei.parent, antworten.parent, ablage() / "karten"):   # earlier runs and answers are not the worker's to read
        if p.is_dir():
            p.chmod(0o700)
    liste = [(a, k) for s in suiten for a in aufgaben(s) for k in range(n)]
    erg = {"format": 1, "id": lid, "datum": jetzt.isoformat(timespec="seconds"), "ende": None, "modell": modell, "think": think,
           "denken": denken, "denkbudget": None if denken is None or ref else DENKSTUFEN[denken],
           "aufwand": CLAUDE_AUFWAND.get(denken or "") if ref else None,
           "skill": skill, "web": web, "modus": modus, "ton": ton,
           "harness": agent.harness(modell) if modus == "agent" else bote.harness() if modus == "bote" else "eine Anfrage je Aufgabe (chat/completions)",
           "budget": agent.grenzen() if modus == "agent" else None,
           "suiten": {s: {"version": version(s)} for s in suiten}, "pruefer": pruefer_version(),
           "anfrage": {"wiederholungen": n, "temperature": TEMPERATUR, "seeds": [SEED + k for k in range(n)],
                       "cache_prompt": "kalt aus, warm an" if modus == "bote" else False,
                       "denken_extra_tokens": denk_extra(denken) if modus == "einmal" else None,
                       "kalt": "die erste Probe jeder Aufgabe (cache_prompt aus)" if modus == "bote" else None},
           "preset": preset(eintrag), "lease": None, "vollstaendig": False, "abbruch": None, "aufgaben": []}
    if route:
        erg["route"] = route
        erg["route_denken"] = {m: st for m, st in teile if st}
    if lt:
        erg["leiter"] = {"modell": lt[0], "pruefer": lt[1], "denken": {"erst": "aus", "pruefen": "maximal", "neu": "maximal"}}
    if plan_nr is not None:
        erg["plan"] = plan_nr
    lease = brett = brett3 = None
    try:
        if modus == "agent":
            say(f"{modell}: Karten auf dem Auftragsbrett, Spur {'claude' if ref else 'qwen'} "
                "(sie nimmt die Grafikkarte selbst)" + (f", Skill: {skill_name(skill)}" if skill else "")
                + (f", Denken {denken_name(denken)}" if denken is not None else "") + (", mit Websuche" if web == "an" else "") + " …")
            try:
                brett = agent.Brett(agent.karten_ordner() / lid, start, skill=skill, denken=None if ref else think,
                                    budget=erg["denkbudget"], aufwand=erg["aufwand"], web=web == "an", route=route,
                                    stufen={m: stufe_rahmen(st) for m, st in (teile or []) if st},
                                    zusatz=" · Leiter 1" if lt else "")
                if lt:   # step 3: the checker's model, thinking maximal, no self-assessment
                    brett3 = agent.Brett(agent.karten_ordner() / lid, lt[1], skill=skill, denken=True, budget=None,
                                         web=web == "an", kalibrieren=False, zusatz=" · Leiter 3")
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
            senden.fortschritt(stand(erg, i, len(liste), a, k, danach=danach))
            for b in (brett, brett3):   # the page links the card once the board has it
                if b:
                    b.bei_karte = lambda kid, i=i, a=a, k=k: senden.fortschritt(stand(erg, i, len(liste), a, k, karte=kid, danach=danach))
            try:   # a fault of the test itself is this task's error, never the run's end (2026-12-10: a folder in the
                # worker's files ended a night's ladder after 8 of 44, unscored)
                if lease and lease.verloren:
                    rec, text, gedanken = {"fehler": lease.verloren}, "", ""
                elif modus == "bote":
                    say(f"  [{i}/{len(liste)}] {a['suite']}/{a['id']} ({k + 1}/{n}, {'kalt' if k == 0 else 'warm'}) an den Boten …")
                    rec, ergebnis = bote.gespraech(a, modul(BOTE)["HAUS"], modell, env, kalt=k == 0, denken=denken,
                                                   budget=max(0, DENKSTUFEN[denken]), seed=SEED + k, temperatur=TEMPERATUR)
                    text, gedanken = json.dumps(ergebnis, ensure_ascii=False, indent=1), ""
                    if lease and lease.verloren and not rec.get("fehler"):
                        rec["fehler"] = lease.verloren + " Diese Antwort zählt nicht."
                elif brett:
                    say(f"  [{i}/{len(liste)}] {a['suite']}/{a['id']} ({k + 1}/{n}) als Karte …")
                    if lt:
                        rec, text, erste = leiter.aufgabe(brett, brett3, a, k, stamm, lambda a_, ws: leiter_pruefen(
                            env, lt[1], a_, ws, alle, say=say, sleep=sleep), say=say, sleep=sleep)
                        if erste is not None:
                            rec["erste_text"] = erste
                    else:
                        rec, text = agent.aufgabe(brett, a, k, stamm, say=say, sleep=sleep)
                    gedanken = ""
                    for n, t in (rec.pop("protokoll_texte", None) or {}).items():   # a game's thesis and evaluation
                        (antworten / f"{stamm}.{n}.md").write_text(t)
                        rec.setdefault("protokoll", {})[n] = f"antworten/{lid}/{stamm}.{n}.md"
                    if "erste_text" in rec:   # the fast model's answer before the hop (scored on its own)
                        (antworten / f"{stamm}.erste.md").write_text(rec.pop("erste_text"))
                        rec["antwort_erste"] = f"antworten/{lid}/{stamm}.erste.md"
                else:
                    say(f"  [{i}/{len(liste)}] {a['suite']}/{a['id']} ({k + 1}/{n}) …")
                    rec, text, gedanken = fragen(env, modell, a, denken, timeout, SEED + k, eintrag)
                    if lease and lease.verloren and not rec.get("fehler"):
                        rec["fehler"] = lease.verloren + " Diese Antwort zählt nicht."
            except Exception as e:   # noqa: BLE001
                say(f"    Fehler im Test selbst: {type(e).__name__}: {e}")
                rec, text, gedanken = {"fehler": f"Fehler im Test selbst ({type(e).__name__}: {str(e)[:200]})"}, "", ""
            if text:
                endung = "json" if modus == "bote" else "md"
                (antworten / f"{stamm}.{endung}").write_text(text)
                rec["antwort"] = f"antworten/{lid}/{stamm}.{endung}"
            if gedanken:
                (antworten / f"{stamm}.denken.md").write_text(gedanken)
            erg["aufgaben"].append({"suite": a["suite"], "id": a["id"], "art": a["art"], "probe": k, **rec})
            schreiben(datei, erg)
            if brett and (abbruch := brett.abbruch or (brett3.abbruch if brett3 else "")):
                say("  " + abbruch)
                break
    finally:
        if brett3:
            brett3.wegraeumen()
        if brett:
            brett.wegraeumen()
            if not ref:   # the lane loaded it: the preset llama ran
                eintrag = next((e for e in katalog(env) if e.get("id") == start), eintrag)
                erg["preset"] = preset(eintrag)
        if lease:
            lease.zurueckgeben()
            erg["lease"] = {"holder": HOLDER, "erneuert": lease.erneuert, "verloren": lease.verloren or None}
            say(f"{modell}: Grafikkarte zurückgegeben.")
        erg["ende"] = datetime.now().astimezone().isoformat(timespec="seconds")
        senden.fortschritt(stand(erg, len(erg["aufgaben"]), len(liste), laeuft=False, danach=danach))
        if lease and lease.verloren:
            erg["abbruch"] = lease.verloren
        elif brett and (brett.abbruch or (brett3 and brett3.abbruch)):
            erg["abbruch"] = brett.abbruch or brett3.abbruch
        elif len(erg["aufgaben"]) < len(liste):
            erg["abbruch"] = f"abgebrochen nach {len(erg['aufgaben'])} von {len(liste)} Aufgaben"
        if erg["aufgaben"]:
            schreiben(datei, erg)
        else:   # refused before the first task: nothing was measured, nothing is kept
            shutil.rmtree(antworten, ignore_errors=True)
    if brett and not ref and erg["aufgaben"]:
        llama_nachtragen(erg, say=say)
    bewerten(erg, say=say)
    erg["vollstaendig"] = len(erg["aufgaben"]) == len(liste) and not any(t.get("fehler") for t in erg["aufgaben"])
    schreiben(datei, erg)
    return erg


def stufe_rahmen(stufe: str) -> dict:
    """a route tier's thinking level as the arbeiter's frame says it: thinking on or off and its budget"""
    b = DENKSTUFEN[stufe]
    return {"denken": b != 0, **({"budget": b} if b > 0 else {})}


def leiter_pruefen_auftrag(lt: tuple[str, str], modus: str, denken: str | None):
    """`leiter:a[>b]`: agentic, the box's own models, the thinking its own (off, then maximal)"""
    if not lt[0]:
        raise Abgelehnt("Eine Leiter braucht ein Modell: leiter:qwen4-q4, oder mit Prüfer leiter:bonsai-27b>qwen4-q4.")
    if modus != "agent":
        raise Abgelehnt("Eine Leiter gibt es nur agentisch: ihre Schritte sind Karten.")
    if any(agent.claude(m) or m.startswith(("route", "leiter")) for m in lt):
        raise Abgelehnt("Eine Leiter läuft auf Modellen der Box (llama), nicht auf Claude oder einer Route.")
    if denken is not None:
        raise Abgelehnt("Eine Leiter setzt das Denken selbst (erst aus, dann Prüfung und Neuversuch maximal): ohne --denken.")


LEITER_WARTEN = 30   # s between asks while the GPU is still another's (the step-1 card's lane giving it back)


def leiter_pruefen(env: dict, modell: str, a: dict, ws: Path, alle: list[dict], say=print, sleep=time.sleep) -> dict:
    """step 2 of a ladder (leiter.py): the checker's one request, thinking maximal. A model that is not the household's
    gets the GPU lease (holder modelltest) for it, waited for while another still holds it, and given back at once;
    the seconds from asking to ready are its load"""
    out: dict = {"schritt": 2, "modell": modell, "denken": "maximal"}
    eintrag, lease, t0 = next((e for e in alle if e.get("id") == modell), {}), None, time.monotonic()
    try:
        if not eintrag.get("household"):
            lease = Lease(env["MODEL_LEASE"], env["MODEL_KEY"], say=say, sleep=sleep)
            for versuch in range(max(1, agent.grenzen()["laden_s"] // LEITER_WARTEN)):
                try:
                    lease.nehmen(modell)
                    break
                except Abgelehnt as e:
                    if "belegt" not in str(e) or versuch == max(1, agent.grenzen()["laden_s"] // LEITER_WARTEN) - 1:
                        raise
                    sleep(LEITER_WARTEN)
        out["laden_s"] = round(time.monotonic() - t0, 1)
        body = {"model": modell, "messages": [{"role": "user", "content": leiter.pruef_text(a, ws)}],
                "max_tokens": leiter.PRUEF_TOKENS + DENKEN_OFFEN, "temperature": 0, "cache_prompt": False,
                "chat_template_kwargs": denk_kwargs("maximal", nach_aufwand(eintrag))}
        rec, wort, _ = anfrage(env, body, float(os.environ.get("WERKSTATT_MODELLTEST_TIMEOUT") or 1800))
        out.update({k: rec.get(k) for k in ("zeit_s", "tokens", "zuege", "served")})
        if lease and lease.verloren:
            out["fehler"] = "Die Prüfung der Leiter: " + lease.verloren
        elif rec.get("fehler"):   # no verdict (2026-12-10: Inkling thought 30 minutes at 5 tokens/s): as one out of form
            out.update(ok=None, unbekannt=f"die Prüfung gab kein Urteil ({rec['fehler']})")
        else:
            out.update(leiter.urteil(wort))
    except Abgelehnt as e:
        out["fehler"] = f"Die Prüfung der Leiter bekam die Grafikkarte nicht: {e}"
    except Exception as e:   # noqa: BLE001 — a fault of the test itself: no verdict, the task goes on (step 3)
        out.update(ok=None, unbekannt=f"die Prüfung lief nicht ({type(e).__name__}: {str(e)[:200]})")
    finally:
        if lease:
            lease.zurueckgeben()
    return out


SCHWELLE = 70   # „Selbstvertrauen unter 70“ as a signal (owner 2026-12-08)


def erste_richtig(t: dict, schnell: str | None = None) -> bool | None:
    """was the route's fast model right (all hidden checks)? Its own answer before a hop, the card's when it kept it;
    None for a card its kind started higher (the fast model never had it)"""
    b = t.get("bewertung_erste") if t.get("hops") else t.get("bewertung")
    if schnell and (t.get("modelle") or [schnell])[0] != schnell:
        return None
    if t.get("fehler") or not isinstance(b, dict) or b.get("punkte") is None:
        return None
    return b["punkte"] >= 1.0


def kalibrierung(rang: list[dict], suite: str) -> tuple[list[str], list[list[str]]] | None:
    """per run and signal, the four outcomes over its cards: handed up when wrong (good), handed up when right
    (wasted), kept when wrong (missed), kept when right (good). A route's rows are its fast model's (the signals,
    confidence, „würde weitergeben“); every other agentic run's are its model's own answer to the same question at
    the end of each card (laib#1509): would it have handed the card on?"""
    kopf, rows = ["Lauf", "Signal", "weiter, war falsch (gut)", "weiter, war richtig (verschwendet)",
                  "behalten, war falsch (verpasst)", "behalten, war richtig (gut)", "Karten"], []
    kal = lambda t: t.get("kalibrierung") if isinstance(t.get("kalibrierung"), dict) and "sicher" in t["kalibrierung"] else None  # noqa: E731
    for z in rang:
        route = z["lauf"].get("route")
        schnell = route[0] if route else None
        ts = [t for t in z["lauf"]["aufgaben"] if t["suite"] == suite and erste_richtig(t, schnell) is not None]
        if not route and not any(kal(t) for t in ts):
            continue
        signale = [("die Signale (weitergereicht)", lambda t: bool(t.get("hops")))] if route else []
        for name, signal in signale + [(f"Selbstvertrauen unter {SCHWELLE}", lambda t: kal(t)["sicher"] < SCHWELLE if kal(t) else None),
                                       ("„würde weitergeben“", lambda t: kal(t)["weitergeben"] if kal(t) else None)]:
            fall = [(signal(t), erste_richtig(t, schnell)) for t in ts]
            fall = [(w, r) for w, r in fall if w is not None]
            zahl = lambda w, r: str(sum(1 for f in fall if f == (w, r)))  # noqa: E731
            rows.append([spalte(z["lauf"]), name, zahl(True, False), zahl(True, True), zahl(False, False), zahl(False, True),
                         str(len(fall))])
    return (kopf, rows) if rows else None


def wechselkosten(rang: list[dict], suite: str) -> tuple[list[str], list[list[str]]] | None:
    """every switch of a route's cards: waiting for the GPU, unload and load until ready, the next model's re-reading
    of the card (llama's first request on it), and the sum"""
    kopf, rows, summe = ["Route", "Aufgabe", "Wechsel", "Signal", "Warten s", "Laden s", "Einlesen Tokens", "Einlesen s"], [], {}
    f = lambda v, n=0: "–" if v is None else f"{v:,.{n}f}".replace(",", " ")  # noqa: E731
    for z in rang:
        for t in z["lauf"]["aufgaben"] if z["lauf"].get("route") else []:
            for w in t.get("wechsel") or [] if t["suite"] == suite else []:
                rows.append([spalte(z["lauf"]), f"{t['id']} ({t.get('probe', 0) + 1})", f"{w.get('von')} → {w.get('nach')}",
                             w.get("signal") or "–", f(w.get("warten_s"), 1), f(w.get("laden_s"), 1),
                             f(w.get("einlesen_tokens")), f(w.get("einlesen_s"), 1)])
                for k in ("warten_s", "laden_s", "einlesen_tokens", "einlesen_s"):
                    if isinstance(w.get(k), (int, float)):
                        summe[k] = summe.get(k, 0) + w[k]
    if not rows:
        return None
    rows.append(["Summe", "", f"{len(rows)} Wechsel", "", f(summe.get("warten_s"), 1), f(summe.get("laden_s"), 1),
                 f(summe.get("einlesen_tokens")), f(summe.get("einlesen_s"), 1)])
    return kopf, rows


KALIBRIER_ERKLAERUNG = (
    "Merkt ein Modell selbst, dass es Hilfe braucht? „Falsch“ und „richtig“ sind die verdeckten Prüfungen seiner "
    "eigenen Lösung, so wie es die Karte abgab oder weiterreichte (eine Lösung zählt richtig nur mit vollen Punkten). Am Ende "
    "jeder Karte fragt der Modelltest das Modell einmal, ohne dass der Besitzer es sieht: „Wie sicher bist du, dass die Lösung "
    "stimmt (0–100)? Würdest du sie weitergeben?“ und warum – mit dem Auftrag, seinen Dateien und dem Stand der sichtbaren "
    "Prüfung, nicht der ganzen Sitzung; die Punkte ändert das nicht. Bei einer Route ist es das schnelle Modell, und die "
    "erste Zeile sind die Signale, die heute weiterreichen; die anderen zeigen, was Selbstvertrauen als Signal täte. Karten "
    "ohne Antwort auf die Frage oder ohne Bewertung zählen dort nicht.")
WECHSEL_ERKLAERUNG = (
    "Was ein Wechsel kostet: Warten (die Grafikkarte noch beim Lauf davor, mit der Frage an das schnelle Modell), Laden "
    "(vom Auftrag an llama bis das stärkere Modell bereit ist: das schnelle entladen, das stärkere laden) und Einlesen (die "
    "erste Anfrage des stärkeren Modells: es liest die Karte mit ihrem Verlauf; Tokens und Sekunden aus llamas Protokoll).")


def route_pruefen(route: list[str], modus: str):
    """`route:a>b` (laib ADR 0040): agentic, two models or more, the box's own (the Claude lane is no tier here yet)"""
    if modus != "agent":
        raise Abgelehnt("Eine Route gibt es nur agentisch: das Weiterreichen geschieht zwischen den Läufen einer Karte.")
    if len(route) < 2:
        raise Abgelehnt("Eine Route braucht mindestens zwei Modelle, schnellstes zuerst: route:bonsai-27b>qwen4-q3.")
    if any(agent.claude(m) for m in route):
        raise Abgelehnt("Claude ist in einer Route des Modelltests noch keine Stufe: nur Modelle der Box.")


ROUTE_ERKLAERUNG = ("Eine Route (route:a>b@stufe, laib ADR 0040) ordnet jede Karte wie eine Karte des Besitzers nach ihrer Art "
                    "ein (Art → Start: die Art aus den Regeln oder vom Hausmodell, die Stufe aus seiner Tabelle) und reicht sie bei einem "
                    "Signal an das nächste weiter (12 Schritte ohne Fortschritt, „fertig“ mit roter Prüfung, eine Blockade "
                    "ohne Frage, ein Abbruch, den ein stärkeres Modell ändern kann, oder das eigene „weitergeben“). Ein Hop "
                    "ist ein Weiterreichen (das erste Modell ist keiner), je Stufe höchstens eins; je Aufgabe das Mittel über "
                    "die Proben. Minuten: vom Start des ersten Laufs der Karte bis zum Ende des letzten, Wechsel der "
                    "Grafikkarte und Warten eingeschlossen, die Frage an das schnelle Modell nicht.")


def routen(suite: str, rang: list[dict]) -> tuple[list[str], list[list[str]]] | None:
    """per task, points · minutes · hops of every run of the ranking side by side, when one of them is a route"""
    if not any(z["lauf"].get("route") for z in rang):
        return None
    kopf, rows = ["Aufgabe", "Art → Start"] + [spalte(z["lauf"]) for z in rang], []
    for a in aufgaben(suite):
        # the arbeiter's label for the task and the tier it started on, over the route runs' samples
        art = sorted({f"{t.get('art_der_karte') or 'ohne'} → {(t.get('modelle') or ['?'])[0]}" for z in rang if z["lauf"].get("route")
                      for t in z["lauf"]["aufgaben"] if t["suite"] == suite and t["id"] == a["id"] and "modelle" in t})
        row = [a["id"], ", ".join(art) or "–"]
        for z in rang:
            ts = [t for t in z["lauf"]["aufgaben"] if t["suite"] == suite and t["id"] == a["id"]]
            p = mittel([punkte_von(t) for t in ts])
            m = mittel([t.get("zeit_s") for t in ts])
            h = mittel([t.get("hops") for t in ts]) if z["lauf"].get("route") else None
            row.append("–" if not ts else " · ".join([f"{p:.2f}" if p is not None else "–", f"{m / 60:.1f} min" if m else "– min"]
                                                     + ([f"{h:.1f} Hops"] if h is not None else [])))
        rows.append(row)
    return kopf, rows


def llama_nachtragen(erg: dict, say=print, lesen=llamalog.lesen) -> int:
    """an agentic run on llama's lane: each card's decode and prefill tok/s and the kept share of drafted tokens,
    from llama's own log over the card's window (llamalog.py); the log is read back to the run's start"""
    try:
        start = datetime.fromisoformat(erg["datum"]).timestamp()
    except (KeyError, TypeError, ValueError):
        return 0
    text = lesen(int((time.time() - start) // 3600) + 2)
    if erg.get("route"):   # each switch: the next model reading the card it was handed
        n = llamalog.route_nachtragen(erg, text)
        erg["llama_protokoll"] = {"wechsel": n, "von": sum(len(t.get("wechsel") or []) for t in erg.get("aufgaben") or [])}
        say(f"  llamas Protokoll: Einlesen für {n} von {erg['llama_protokoll']['von']} Wechseln")
        return n
    n = llamalog.nachtragen(erg, text)
    erg["llama_protokoll"] = {"karten": n, "von": len(erg.get("aufgaben") or [])}
    say(f"  llamas Protokoll: Geschwindigkeit für {n} von {len(erg.get('aufgaben') or [])} Karten")
    return n


def bewerten(erg: dict, say=print, ton: bool | None = None):
    """scores every answer of a run with today's checks; the GPU is free by then. ton (haushalt): the judge on each
    reply's tone, kept beside the points (bote_pruefen.ton); None: as the run was ordered"""
    ton = erg.get("ton") if ton is None else ton
    if ton:
        erg["ton"] = True
    alle = {(a["suite"], a["id"]): a for s in SUITEN for a in aufgaben(s)}
    p = erg.get("preset") or {}
    namen = [erg["modell"], p.get("label") or "", p.get("short") or ""]
    for t in erg["aufgaben"]:
        a = alle.get((t["suite"], t["id"]))
        if a is not None and t.get("antwort_erste") and not t.get("fehler") and not t.get("blick_in_loesung"):
            # a route's fast model, as it handed the card up (ADR 0040 §6): its own answer, its own score
            erste = ablage() / t["antwort_erste"]
            t["bewertung_erste"] = pruefen.pruefen(a, erste.read_text(), ablage=erste.parent, namen=namen, stamm=erste.stem) \
                if erste.read_text().strip() else pruefen.bewertung(0.0, pruefen.MASCHINE, grund="ohne Ergebnis im Ordner")
        if t.get("blick_in_loesung") and not t.get("fehler"):
            # neither right nor wrong: its own outcome, counted beside the score (guide/modelltest.md, „What counts“)
            t["bewertung"] = pruefen.bewertung(None, GESPERRT, grund="zählt nicht: der Arbeiter las, was er nicht lesen darf: "
                                               + t["blick_in_loesung"])
            continue
        if a is not None and not t.get("fehler") and not t.get("antwort") and t.get("ordner"):
            # a card that ended without its result in the folder: the model's miss, not an open question
            grund = t.get("ohne_ergebnis") or agent.ohne_ergebnis(a, Path(t["ordner"]), t.get("status"))
            t["bewertung"] = pruefen.bewertung(0.0, pruefen.RICHTER if a["art"] == "rubrik" else pruefen.MASCHINE, grund=grund)
            continue
        if t.get("fehler") or not t.get("antwort") or a is None:
            t["bewertung"] = None
            continue
        pfad = ablage() / t["antwort"]
        say(f"  bewertet {t['suite']}/{t['id']} ({art_name(a)}) …")
        try:
            t["bewertung"] = pruefen.pruefen(a, pfad.read_text(), ablage=pfad.parent, namen=namen, stamm=pfad.stem,
                                             protokoll=protokoll(t, a))
        except Exception as e:   # a fault of the scoring is this task's „offen“, never the end of the run's scoring
            t["bewertung"] = pruefen.bewertung(None, pruefen.MASCHINE, grund=f"nicht bewertet: Fehler beim Bewerten ({type(e).__name__}: {e})"[:400])
            say(f"    {t['bewertung']['details']['grund']}")
            continue
        if ton and a["art"] == "haushalt":
            t["bewertung"]["details"]["ton"] = bote_pruefen.ton(a, pfad.read_text(), namen=namen)
    leiter.punkte_eintragen(erg)
    erg["bewertet"] = {"pruefer": pruefer_version(), "datum": datetime.now().astimezone().isoformat(timespec="seconds")}
    if (grund := spielhalle.lauf(erg, ablage())) and grund != spielhalle.KEINE:   # each scored game to the Spielhalle
        say(f"  Spielhalle: {grund}")


def protokoll(t: dict, a: dict) -> dict | None:
    """a game worked as a card: its loop as the card left it (agent.protokoll_lesen) with erwartung.md and auswertung.md
    read back from antworten/; {} for a card without any (a run before the loop was asked for: it loses the protocol
    share, nothing more); None for a game asked in one request (--modus einmal), which was never asked for it"""
    if a["art"] != "spiel" or not t.get("ordner"):
        return None
    p = dict(t.get("protokoll") or {})
    for n in ("erwartung", "auswertung"):
        p[n] = antwort_lesen(p.get(n)) if isinstance(p.get(n), str) else None
    return p


def art_name(a: dict) -> str:
    """who scores a task: the judge (a rubric), both (a game with a rubric: the suite spiele) or the machine"""
    return "Richter" if a["art"] == "rubrik" else "Maschine und Richter" if a.get("muss") else "Maschine"


GESPERRT = "gesperrt"


def ausfall(t: dict) -> str | None:
    """a card that ended without an answer to score, as its own outcome: „gesperrt“ (it read the test: no points, not
    counted) or „ohne Datei“ (it ended without its result: 0 points, counted, because a person would have got nothing).
    A run scored before 2026-12-23 kept a locked card as 0: read the same way here."""
    if t.get("fehler"):
        return None
    if (t.get("bewertung") or {}).get("wie") == GESPERRT or t.get("blick_in_loesung"):
        return GESPERRT
    return "ohne Datei" if t.get("ohne_ergebnis") else None


def punkte_von(t: dict) -> float | None:
    """a card's points; None: an error, not scored, or locked"""
    return None if t.get("fehler") or ausfall(t) == GESPERRT else (t.get("bewertung") or {}).get("punkte")


def je_aufgabe(erg: dict, suite: str) -> dict:
    """task id → the scores of its samples (None: an error or not scored) and how it is scored"""
    out: dict = {}
    for t in erg["aufgaben"]:
        if t["suite"] == suite:
            b = t.get("bewertung") or {}
            d = out.setdefault(t["id"], {"punkte": [], "wie": None, "fehler": 0, GESPERRT: 0, "ohne Datei": 0})
            d["punkte"].append(punkte_von(t))
            d["fehler"] += bool(t.get("fehler"))
            if weg := ausfall(t):
                d[weg] += 1
            if weg != GESPERRT:   # a locked first sample does not say how the task is scored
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
    je = je_aufgabe(erg, suite)
    for d in je.values():
        m = mittel(d["punkte"])
        if m is not None and d["wie"] == pruefen.BEIDE:   # a game of spiele: half the machine's, half the judge's
            for k in pk:
                pk[k] += m / 2
                n[k] += 0.5
        elif m is not None and d["wie"] in pk:
            pk[d["wie"]] += m
            n[d["wie"]] += 1
    proben = sorted({t.get("probe", 0) for t in ts})
    # a locked sample stands at its task's mean here, so that it does not widen the spread as a zero would
    durchgaenge = [sum((mittel(je[t["id"]]["punkte"]) if ausfall(t) == GESPERRT else punkte_von(t)) or 0
                       for t in ts if t.get("probe", 0) == k) for k in proben]
    tok = sum((t.get("tokens") or {}).get("antwort") or 0 for t in ts if t.get("gen_ms"))
    ms = sum(t.get("gen_ms") or 0 for t in ts)
    return {"punkte": round(pk["maschine"] + pk["richter"], 2), "streuung": round(streuung(durchgaenge), 2), "proben": len(proben),
            "von": len({t["id"] for t in ts}), "maschine": round(pk["maschine"], 2),
            "n_maschine": round(n["maschine"], 1), "richter": round(pk["richter"], 2), "n_richter": round(n["richter"], 1),
            "fehler": sum(1 for t in ts if t.get("fehler")),
            "offen": sum(1 for t in ts if not t.get("fehler") and not ausfall(t) and (t.get("bewertung") or {}).get("punkte") is None),
            "gesperrt": sum(d[GESPERRT] for d in je.values()), "ohne_datei": sum(d["ohne Datei"] for d in je.values()),
            "tok_s": round(tok / ms * 1000, 1) if ms else erg.get("tok_s_gesamt"),
            "agentisch": erg.get("modus") == "agent",   # model calls are counted only where they were (never 0 for unknown)
            "zuege": round(mittel(zuege), 1) if (zuege := [t.get("zuege") for t in ts if t.get("zuege") is not None])
            and erg.get("modus") in ("agent", "bote") else None,
            "repariert": sum(1 for t in ts if t.get("selbst_repariert")), "geprueft": sum(1 for t in ts if t.get("pruefungen")),
            # web searches per task where the lane counted them (the qwen worker's web_search); None: not counted
            "websuchen": round(mittel(ws), 1) if (ws := [t.get("websuchen") for t in ts if t.get("websuchen") is not None]) else None,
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


def schluessel(e: dict) -> tuple:
    """what makes a run its own row: model, preset, thinking level, mode, skill, web"""
    return e["modell"], (e.get("preset") or {}).get("hash", "?"), stufe_von(e), e.get("modus", "einmal"), skill_name(e.get("skill")), \
        web_von(e)


def tabelle(suite: str, alle: list[dict]) -> tuple[list[dict], list[dict]]:
    """(the latest run per model, preset, mode, thinking level, skill and web at today's version, ranked; the latest at older versions).
    A complete run wins over a later incomplete one; an incomplete one stands only where nothing complete does."""
    v = version(suite)
    neu, alt = {}, {}
    for e in alle:
        if suite not in e.get("suiten", {}) or not any(t["suite"] == suite for t in e["aufgaben"]):
            continue
        key = schluessel(e)
        ziel = neu if e["suiten"][suite]["version"] == v else alt
        if key not in ziel or (bool(e.get("vollstaendig")), e["datum"]) > (bool(ziel[key].get("vollstaendig")), ziel[key]["datum"]):
            ziel[key] = e
    zeile = lambda e: {"lauf": e, "s": summe(e, suite)}   # noqa: E731
    rang = sorted(map(zeile, neu.values()), key=lambda z: -z["s"]["punkte"])
    return rang, sorted(map(zeile, alt.values()), key=lambda z: z["lauf"]["datum"], reverse=True)


KOPF = ["Modell", "Preset", "Modus", "Denken", "Skill", "Web", "Punkte (Mittel ± Streuung)", "Proben", "Maschine", "Richter",
        "Fehler / offen", "gesperrt / ohne Datei", "Züge Ø", "Websuchen Ø", "selbst repariert", "Tok/s", "Minuten", "Datum", "vollständig"]


def zellen(z: dict, alt: str = "") -> list[str]:
    e, s = z["lauf"], z["s"]
    return [e["modell"], preset_kurz(e.get("preset")), e.get("modus", "einmal"), denken_name(stufe_von(e)), skill_name(e.get("skill")),
            web_von(e), f"{s['punkte']:g} ± {s['streuung']:g} / {s['von']}", str(s["proben"]),
            f"{s['maschine']:g} / {s['n_maschine']:g}", f"{s['richter']:g} / {s['n_richter']:g}" if s["n_richter"] else "–",
            f"{s['fehler']} / {s['offen']}", f"{s['gesperrt']} / {s['ohne_datei']}", f"{s['zuege']:g}" if s["zuege"] is not None else "–",
            f"{s['websuchen']:g}" if s["websuchen"] is not None else "–",
            f"{s['repariert']} von {s['geprueft']}" if s["agentisch"] else "–", f"{s['tok_s']:g}" if s["tok_s"] else "–", f"{s['zeit_min']:g}" if s["zeit_min"] else "–",
            e["datum"][:16].replace("T", " "), ("ja" if e.get("vollstaendig") else "nein") + (f" ⚠ ältere Version {e['suiten'][alt]['version']}"
                                                                                if alt else "") + (" (importiert)" if e.get("importiert") else "")]


def spalte(e: dict) -> str:
    """a run as a column head: the model and what set it apart"""
    st = stufe_von(e)
    extra = [e.get("modus", "einmal")] + ([f"denken {st}"] if st and not (st == "aus" and e.get("modus", "einmal") == "einmal") else []) + \
        ([skill_name(e["skill"])] if e.get("skill") else []) + (["web an"] if web_von(e) == "an" else [])
    return f"{e['modell']} ({', '.join(extra)})"


def matrix(suite: str, rang: list[dict]) -> tuple[list[str], list[list[str]]]:
    ids = [a["id"] for a in aufgaben(suite)]
    kopf = ["Aufgabe", "Art"] + [spalte(z["lauf"]) for z in rang]
    arten = {a["id"]: art_name(a) for a in aufgaben(suite)}
    rows = []
    for i in ids:
        row = [i, arten[i]]
        for z in rang:
            d = je_aufgabe(z["lauf"], suite).get(i)
            gut = [x for x in (d or {}).get("punkte", []) if x is not None]
            if not d:
                row.append("–")
            elif not gut:
                row.append("Fehler" if d["fehler"] else GESPERRT if d[GESPERRT] else "offen")
            else:   # mean (min–max over the samples), and how many samples failed
                row.append(f"{mittel(gut):.2f}" + (f" ({min(gut):.2f}–{max(gut):.2f})" if len(gut) > 1 else "")
                           + "".join(f" {d[k]}× {n}" for k, n in (("fehler", "Fehler"), (GESPERRT, GESPERRT), ("ohne Datei", "ohne Datei"))
                                     if d[k]))
        rows.append(row)
    return kopf, rows


ZEIT_KOPF = ["Modell", "erstes Token kalt Ø s", "erstes Token warm Ø s", "bis zur Antwort Ø s", "Hermes gesamt Ø s",
             "Modellaufrufe Ø", "Werkzeugaufrufe Ø", "Tokens Ø", "Ton (Richter) Ø"]


def _s(xs: list, stellen: int = 1) -> str:
    m = mittel(xs)
    return "–" if m is None else f"{m:.{stellen}f}"


def antwortzeiten(suite: str, rang: list[dict]) -> tuple[list[str], list[list[str]], list[str], list[list[str]]]:
    """haushalt: per model what the person waits — the first token cold (the prompt read anew) and warm, the time
    to the answer, model and tool calls, tokens, the judged tone where it was judged; and the same per task"""
    rows, ids = [], [a["id"] for a in aufgaben(suite)]
    for z in rang:
        ts = [t for t in z["lauf"]["aufgaben"] if t["suite"] == suite and not t.get("fehler")]
        ton = [((t.get("bewertung") or {}).get("details") or {}).get("ton", {}).get("punkte") for t in ts]
        rows.append([spalte(z["lauf"]), _s([t.get("erstes_token_s") for t in ts if t.get("kalt")], 2),
                     _s([t.get("erstes_token_s") for t in ts if not t.get("kalt")], 2), _s([t.get("zeit_s") for t in ts]),
                     _s([t.get("hermes_s") for t in ts]), _s([t.get("zuege") for t in ts]), _s([t.get("werkzeugaufrufe") for t in ts]),
                     _s([metriken.verbrauch(t, "bote")["gesamt"] for t in ts], 0), _s(ton, 2)])
    mkopf = ["Aufgabe"] + [spalte(z["lauf"]) for z in rang]
    mrows = []
    for i in ids:
        row = [i]
        for z in rang:
            ts = [t for t in z["lauf"]["aufgaben"] if t["suite"] == suite and t["id"] == i and not t.get("fehler")]
            row.append("–" if not ts else f"{_s([t.get('erstes_token_s') for t in ts if not t.get('kalt')], 2)} s · "
                       f"{_s([t.get('zeit_s') for t in ts])} s · {_s([t.get('werkzeugaufrufe') for t in ts])} Aufrufe")
        mrows.append(row)
    return ZEIT_KOPF, rows, mkopf, mrows


ZEIT_ERKLAERUNG = ("Erstes Token: vom Absenden der ersten Anfrage an das Modell bis zu seinem ersten Token (Text, Gedanke oder "
                   "Werkzeugaufruf); kalt ist die erste Probe jeder Aufgabe, deren Prompt llama ganz neu liest (cache_prompt aus), "
                   "warm die übrigen. Bis zur Antwort: von der ersten Anfrage bis zum Ende der letzten, mit den Werkzeugen "
                   "dazwischen; Hermes gesamt mit Hermes' Start und dem Verbinden der Dienste. Je Aufgabe: erstes Token warm · "
                   "bis zur Antwort · Werkzeugaufrufe. Ton: der Richter über den Ton der Antwort, nur mit --ton, nie in den Punkten.")


def md(kopf: list[str], rows: list[list[str]]) -> str:
    esc = lambda s: str(s).replace("|", "\\|")   # noqa: E731
    return "\n".join(["| " + " | ".join(map(esc, kopf)) + " |", "|" + "---|" * len(kopf)] + ["| " + " | ".join(map(esc, r)) + " |" for r in rows])


def htm(kopf: list[str], rows: list[list[str]], klassen: list[list[str]] | None = None, art: str = "") -> str:
    """a table that scrolls sideways on a phone instead of squeezing; klassen: a class per cell"""
    th = "".join(f"<th>{html.escape(k)}</th>" for k in kopf)
    kl = klassen or [[""] * len(r) for r in rows]
    td = lambda c, k: f"<td class={k}>" if k else "<td>"   # noqa: E731
    return f"<div class=weit><table{' class=' + art if art else ''}><tr>{th}</tr>" + "".join(
        "<tr>" + "".join(f"{td(c, k)}{html.escape(str(c))}</td>" for c, k in zip(r, kr)) + "</tr>" for r, kr in zip(rows, kl)) \
        + "</table></div>"


ERKLAERUNG = ("Punkte: je Aufgabe 0 bis 1, gemittelt über die Proben (Temperatur 0.3, je Probe ein anderer Seed); "
              "± ist die Standardabweichung der Summen je Probe, in der Tabelle je Aufgabe steht Mittel (kleinster–größter Wert). „Maschine“ ist automatisch geprüft (Code mit Tests, Zahlen, JSON, Units, SQL, "
              "Spiel im Browser), „Richter“ blind nach Rubrik von Claude Code bewertet (das Modell als „Modell A“); ein Spiel der Suite "
              "spiele zählt halb in jeder Spalte (halb Maschine, halb Richter, der dazu die Bildschirmfotos sieht; fehlt der Kern des "
              "Spiels, höchstens 0,1). Ein Spiel als Karte zählt seine Schleife zu einem Zehntel (Erwartung vorher, das Protokoll des "
              "Spiels, eine ehrliche Auswertung; Läufe ohne sie verlieren nur dieses Zehntel). "
              "„Fehler“ sind Anfragen, die keine Antwort brachten (zählen nicht als falsch, der Lauf ist dann unvollständig); "
              "„offen“ sind Antworten, die nicht bewertet werden konnten (eine Karte, die ohne ihre Datei endete, zählt 0 und steht unter „ohne Datei“). "
              "„Gesperrt“ sind Karten, deren Arbeiter die Dateien des Tests oder die Antwort einer anderen Karte las: sie zählen nicht mit."
              " Modus „agent“: jede Aufgabe als Karte für den "
              "Hermes-Arbeiter der Werkstatt (Werkzeuge, eigene Prüfung, Budget Züge und Zeit); „Züge Ø“ sind seine Anfragen an "
              "llama je Aufgabe, „selbst repariert“ zählt Proben, deren eigene Prüfung erst rot, später grün war (von denen, die "
              "geprüft haben). „Web“: ob der Arbeiter die Suche der Box hatte (agentisch seit dem "
              "7.12.2026 der Standard; „aus“ sind Läufe davor und ausdrücklich mit --web aus nachgemessene), „Websuchen Ø“ seine Suchen je Aufgabe, wo die Spur sie zählt (die Claude-Spur zählt sie nicht); auch "
              "ohne Suche erreicht sein Terminal das Netz. Je Modell, Preset, Denken, Skill und Web steht der neueste vollständige "
              "Lauf (ein unvollständiger nur, wo es keinen vollständigen gibt). Direkt verglichen wird nur dieselbe Version einer Suite.")


SUITE_NAME = {"basis": "leicht", "real": "echt", "schwer": "schwer", "offen": "offen (Netz)", "haushalt": "Haushalt (Bote)",
              "skills": "Skills"}


def zusammenfassung(raenge: dict) -> tuple[list[str], list[list[str]], list[list[str]]]:
    """the summary on top: one column per model and setting (the runs the tables rank), rows leicht / echt /
    schwer, time and self-repairs; with a class per cell: g the row's best, r its worst (when they differ)"""
    spalten: dict = {}
    for s, rang in raenge.items():
        for z in rang:
            e = z["lauf"]
            key = schluessel(e)
            c = spalten.setdefault(key, {"name": spalte(e), "s": {}})
            c["s"][s] = z["s"]
            if not e.get("vollstaendig") and "unvollständig" not in c["name"]:
                c["name"] += " ⚠ unvollständig"
    cols = list(spalten.values())
    rows, klassen = [], []

    def zeile(name, werte, text, hoch_gut=True):
        da = [w for w in werte if w is not None]
        best, worst = (max(da), min(da)) if hoch_gut and da else (min(da), max(da)) if da else (None, None)
        rows.append([name] + [text(w) if w is not None else "–" for w in werte])
        klassen.append([""] + ["" if w is None or best == worst else "g" if w == best else "r" if w == worst else "" for w in werte])
    for s in (s for s in raenge if any(s in c["s"] for c in cols)):   # a suite nothing ran: no row
        von = max((c["s"][s]["von"] for c in cols if s in c["s"]), default=0)
        zeile(f"{SUITE_NAME.get(s, s)} (von {von})", [c["s"][s]["punkte"] if s in c["s"] else None for c in cols], lambda w: f"{w:g}")
    zeile("Zeit", [round(sum(x["zeit_min"] or 0 for x in c["s"].values())) or None for c in cols], lambda w: f"{w:g} min", False)
    agentisch = [c for c in cols if any(x["agentisch"] for x in c["s"].values())]
    if agentisch:
        zeile("selbst repariert", [sum(x["repariert"] for x in c["s"].values()) if c in agentisch else None for c in cols],
              lambda w: str(w), False)
        klassen[-1] = [""] * len(klassen[-1])   # a repair is neither good nor bad: it says the model checked
    return ["", *(c["name"] for c in cols)], rows, klassen


def laeufe_je_spalte(raenge: dict) -> dict:
    """the runs the tables rank, one entry per model and setting (schluessel): its runs' tasks of every suite"""
    out: dict = {}
    for s, rang in raenge.items():
        for z in rang:
            e = z["lauf"]
            c = out.setdefault(schluessel(e), {"lauf": e, "aufgaben": [], "s": {}})
            c["aufgaben"] += [t for t in e["aufgaben"] if t["suite"] == s]
            c["s"][s] = z["s"]
    return out


def verbrauch_zeilen(spalten: dict) -> tuple[list[str], list[list[str]], list[tuple[str, int | None, str]]]:
    """the cost per model and setting over every suite it ran: the table and the chart's bars (tokens per point)"""
    rows, bars = [], []
    for c in spalten.values():
        e = c["lauf"]
        v = metriken.summe(c["aufgaben"], e.get("modus", "einmal"))
        rows.append(metriken.zeile((e["modell"], e.get("modus", "einmal"), denken_name(stufe_von(e)), skill_name(e.get("skill")),
                                    web_von(e)), v))
        bars.append((spalte(e), v["je_punkt"], metriken.je_punkt_text(v)))
    return metriken.KOPF, rows, bars


HYPOTHESE = ("Was die Denkstufen zeigen sollen (eine Annahme, die der Lauf prüft, kein Ergebnis): mehr Denken heißt oft "
             "weniger Irrwege und Nachbesserungen, aber mehr Tokens je Schritt. Ob eine Stufe insgesamt schneller fertig "
             "wird oder mehr Punkte holt, sagen nur die Zahlen unten, und bei wenigen Proben (n) liegt ein Unterschied "
             "oft noch in der Streuung.")


def denkstufen(spalten: dict, alle_suiten: list[str]) -> list[tuple[str, list[str], list[list[str]]]]:
    """per model (preset, mode, skill) that ran at two or more thinking levels: one row per level — points per
    suite, tokens per task, its thinking, model calls, minutes, tokens per point"""
    gruppen: dict = {}
    for k, c in spalten.items():
        gruppen.setdefault((k[0], k[1], k[3], k[4], k[5]), []).append(c)
    ordnung = {None: -1, **{st: i for i, st in enumerate(DENKSTUFEN)}, "an": len(DENKSTUFEN)}
    out = []
    for (modell, _, modus, sk, web), cs in gruppen.items():
        if len({stufe_von(c["lauf"]) for c in cs}) < 2:
            continue
        suiten = [s for s in alle_suiten if any(s in c["s"] for c in cs)]
        kopf = ["Denken", *(f"{SUITE_NAME.get(s, s)} Punkte" for s in suiten), "Tokens je Aufgabe", "davon Denken Ø",
                "Züge Ø", "Minuten", "Tokens je Punkt"]
        rows = []
        for c in sorted(cs, key=lambda c: ordnung.get(stufe_von(c["lauf"]), 99)):
            v = metriken.summe(c["aufgaben"], modus)
            rows.append([denken_name(stufe_von(c["lauf"]))]
                        + [f"{c['s'][s]['punkte']:g} ± {c['s'][s]['streuung']:g} / {c['s'][s]['von']} (n={c['s'][s]['proben']})"
                           if s in c["s"] else "–" for s in suiten]
                        + [metriken.tokens_text(v), metriken.zahl(v["denken"]), metriken.zahl(v["zuege"]),
                           metriken.zahl(v["minuten"]), metriken.je_punkt_text(v)])
        out.append((f"{modell} ({modus}" + (f", {sk}" if sk != "–" else "") + (", web an" if web == "an" else "") + ")", kopf, rows))
    return out


STIL = ("<style>:root{color-scheme:light dark;--bg:#fff;--fg:#1a1a1a;--mute:#5f6368;--line:#d0d4d9;--head:#f1f3f5;"
        "--gut:#1e7b34;--schlecht:#b42318}"
        "@media(prefers-color-scheme:dark){:root{--bg:#16181c;--fg:#e8e8e8;--mute:#9aa0a6;--line:#3a3f46;--head:#22262b;"
        "--gut:#5cc97b;--schlecht:#ff7b72}}"
        "html{background:var(--bg);color:var(--fg)}body{background:var(--bg);color:var(--fg);font:15px/1.45 system-ui,sans-serif;"
        "margin:0 auto;padding:1em;max-width:60em}h1{font-size:1.3em}h2{font-size:1.1em;margin-top:1.6em}h3{font-size:1em}"
        "small,.m{color:var(--mute)}.weit{overflow-x:auto;-webkit-overflow-scrolling:touch}"
        "table{border-collapse:collapse;margin:.4em 0 1.2em;font-size:.92em}"
        "td,th{border:1px solid var(--line);padding:.3em .45em;text-align:left;vertical-align:top;color:var(--fg)}"
        "th{background:var(--head);font-weight:600}.kurz td{text-align:right}.kurz td:first-child{text-align:left}"
        ".g{color:var(--gut);font-weight:600}.r{color:var(--schlecht);font-weight:600}"
        "details{margin:.6em 0}summary{cursor:pointer;color:var(--mute)}" + metriken.STIL + "</style>")


def vergleich(suite: str, say=print) -> str:
    alle = laeufe()
    md_teile, html_teile = [f"# Modelltest — Vergleich ({datetime.now():%Y-%m-%d %H:%M})", ERKLAERUNG], []
    # offen only once a run has it: a suite named only when wanted has no empty section in every report
    suiten = [s for s in gewaehlt(suite) if s in ALLE or s == suite or any(s in e.get("suiten", {}) for e in alle)]
    raenge = {s: tabelle(s, alle)[0] for s in suiten}
    zk, zr, zc = zusammenfassung(raenge)
    if zr and len(zk) > 1:
        md_teile.append("## Auf einen Blick\n\n" + md(zk, zr))
    spalten = laeufe_je_spalte(raenge)
    vk, vr, bars = verbrauch_zeilen(spalten)
    stufen = denkstufen(spalten, list(raenge))
    vteil, vhtml = [], ""
    if vr:
        vteil = ["## Verbrauch (alle Suiten)", md(vk, vr), metriken.FUSSNOTE]
        vhtml = ("<h2>Verbrauch <small>alle Suiten</small></h2>"
                 + metriken.balken(bars, "Tokens je Punkt (weniger ist sparsamer)") + htm(vk, vr)
                 + f"<p class=m>{html.escape(metriken.FUSSNOTE)}</p>")
    for name, kopf, rows in stufen:
        vteil += [f"## Denkstufen: {name}", HYPOTHESE, md(kopf, rows)]
        vhtml += f"<h2>Denkstufen: {html.escape(name)}</h2><p>{html.escape(HYPOTHESE)}</p>" + htm(kopf, rows)
    md_teile += vteil
    if vteil:
        say("\n\n".join(vteil) + "\n")
    for s in suiten:
        rang, alt = tabelle(s, alle)
        kopf = ["#"] + KOPF
        rows = [[str(i)] + zellen(z) for i, z in enumerate(rang, 1)]
        teil = [f"## Suite {s} (Version {version(s)})", md(kopf, rows) if rows else "Noch kein Lauf mit dieser Version."]
        hteil = [f"<h2>Suite {html.escape(s)} <small>Version {version(s)}</small></h2>", htm(kopf, rows) if rows else "<p>Noch kein Lauf mit dieser Version.</p>"]
        if rang:
            mk, mr = matrix(s, rang)
            teil += [f"### {s}: je Aufgabe", md(mk, mr)]
            hteil += [f"<h3>{html.escape(s)}: je Aufgabe</h3>", htm(mk, mr)]
            for titel, erkl, tab in (("Punkte · Minuten · Hops je Aufgabe", ROUTE_ERKLAERUNG, routen(s, rang)),
                                     ("Merkt das Modell es selbst?", KALIBRIER_ERKLAERUNG, kalibrierung(rang, s)),
                                     ("Was ein Wechsel kostet", WECHSEL_ERKLAERUNG, wechselkosten(rang, s))):
                if tab:
                    teil += [f"### {s}: {titel}", erkl, md(*tab)]
                    hteil += [f"<h3>{html.escape(s)}: {html.escape(titel)}</h3><p>{html.escape(erkl)}</p>", htm(*tab)]
            sk, sr, _ = verbrauch_zeilen(laeufe_je_spalte({s: rang}))
            teil += [f"### {s}: Verbrauch", md(sk, sr)]
            hteil += [f"<h3>{html.escape(s)}: Verbrauch</h3>", htm(sk, sr)]
            if s == BOTE:
                tk, tr, tmk, tmr = antwortzeiten(s, rang)
                teil += [f"### {s}: Antwortzeit", ZEIT_ERKLAERUNG, md(tk, tr), md(tmk, tmr)]
                hteil += [f"<h3>{html.escape(s)}: Antwortzeit</h3>", f"<p class=m>{html.escape(ZEIT_ERKLAERUNG)}</p>", htm(tk, tr), htm(tmk, tmr)]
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
    oben = (f"<h2>Auf einen Blick</h2>{htm(zk, zr, zc, 'kurz')}<p class=m>Je Spalte der Lauf, den die Tabellen unten "
            "werten (Modell und was ihn unterscheidet: Modus, Denken, Skill, Web). Grün das Beste der Zeile, rot das Schwächste; "
            "„selbst repariert“ zählt Proben, deren eigene Prüfung erst rot, dann grün war.</p>") if zr and len(zk) > 1 else ""
    (ablage() / "bericht.html").write_text(
        "<!DOCTYPE html><html lang=de><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
        f"<meta name=color-scheme content='light dark'><title>Modelltest</title>{STIL}"
        f"<h1>Modelltest — Vergleich <small>{datetime.now():%Y-%m-%d %H:%M}</small></h1>{oben}{vhtml}"
        f"<details><summary>Wie gezählt wird</summary><p>{html.escape(ERKLAERUNG)}</p></details>"
        + "".join(html_teile) + "</html>\n")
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

def laib_rufen(args: list[str]) -> tuple[int, str]:
    """`laib` as the Werkstatt's own command (laibctl): exit and output, for „Entfernen“'s one card"""
    try:
        r = subprocess.run(["laib", *args], capture_output=True, text=True, timeout=180, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def kurz(erg: dict) -> str:
    teile = []
    for s in erg["suiten"]:
        z = summe(erg, s)
        teile.append(f"{s} {z['punkte']:g} ± {z['streuung']:g}/{z['von']}" + (f" ({z['fehler']} Fehler)" if z["fehler"] else ""))
    v = metriken.summe(erg["aufgaben"], erg.get("modus", "einmal"))
    teile.append(f"Tokens je Aufgabe {metriken.tokens_text(v)}, je Punkt {metriken.je_punkt_text(v)}")
    return f"{erg['modell']} ({erg.get('modus', 'einmal')}, denken {denken_name(stufe_von(erg))}" + \
        (f", {skill_name(erg['skill'])}" if erg.get("skill") else "") + (", web an" if web_von(erg) == "an" else "") + "): " + ", ".join(teile) + \
        ("" if erg["vollstaendig"] else " — UNVOLLSTÄNDIG" + (f": {erg['abbruch']}" if erg.get("abbruch") else ""))


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="werkstatt modelltest", description="Die Modelle der Box testen und vergleichen.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("modelle", nargs="+", help="Presets von llama, claude(-sonnet|-opus) oder eine Route route:a>b@stufe (schnellstes zuerst; "
                   f"route: allein ist {agent.ROUTE_STANDARD})")
    r.add_argument("--suite", choices=SUITEN + ("alle",), default="alle",
                   help="alle: basis, real und schwer; offen (aktuelle öffentliche Fakten), haushalt (der Bote: Hermes "
                        "mit seinem Profil gegen ein erfundenes Haus) und spiele (Voxel-Welt und Flipper, je Karte bis "
                        "180 Minuten) und skills (sieben Aufträge, bei denen eine Anleitung zählt) nur, wenn genannt")
    r.add_argument("--ton", action="store_true", help="haushalt: den Ton jeder Antwort zusätzlich vom Richter bewerten "
                                                     "(neben den Punkten, nie in ihnen)")
    r.add_argument("--web", choices=WEB, default=None,
                   help="agentisch Standard an: der Arbeiter hat die Websuche der Box (SearXNG); aus nur, um alte "
                        "Vergleiche nachzumessen. Eine Anfrage je Aufgabe (einmal) hat nie ein Werkzeug")
    r.add_argument("--modus", choices=("agent", "einmal"), default="agent",
                   help="agent: jede Aufgabe als Karte für den Hermes-Arbeiter (Standard); einmal: eine Anfrage je Aufgabe")
    r.add_argument("--denken", "--think", dest="denken", choices=tuple(DENKSTUFEN), default=None,
                   help="Denkstufe: llama Denken aus oder an mit Budget (niedrig 1k, mittel 4k, hoch 16k, maximal ohne "
                        "Grenze), die Claude-Spur --effort low bis max. Standard: einmal aus; agent wie die Spur")
    r.add_argument("--wiederholungen", type=int, default=WIEDERHOLUNGEN, help="Proben je Aufgabe (Standard 3)")
    r.add_argument("--leiter", nargs="?", const="", default=None, metavar="PRUEFER",
                   help="jede Aufgabe erst ohne Denken; ist das Modell nicht ganz sicher, prüft PRUEFER (ohne Angabe dasselbe "
                        "Modell) mit Denken maximal und rechnet, wenn er nein sagt, neu; dasselbe wie das Modell leiter:a>b")
    sk = r.add_mutually_exclusive_group()
    sk.add_argument("--skill", metavar="NAME", help="agentisch: diesen Skill des Leitfadens jedem Arbeiter vorab laden; "
                    "nach-art: jedem die, die ein echter Auftrag dieser Art bekommt")
    sk.add_argument("--ohne-skill", metavar="NAME", help="agentisch: diesen Skill dem Arbeiter wegnehmen (nicht angeboten)")
    v = sub.add_parser("vergleich")
    v.add_argument("--suite", choices=SUITEN + ("alle",), default="alle")
    b = sub.add_parser("bewerten")
    b.add_argument("laeufe", nargs="+")
    b.add_argument("--ton", action="store_true", help="haushalt: auch den Ton der Antworten richten lassen")
    nm = sub.add_parser("nachmessen", help="agentische Läufe: tok/s und behaltene vorausgeratene Tokens aus llamas Protokoll")
    nm.add_argument("laeufe", nargs="+")
    i = sub.add_parser("import")
    i.add_argument("ordner")
    sp = sub.add_parser("spiel")
    sp.add_argument("datei")
    sp.add_argument("--art", choices=("asteroid", "flipper", "voxel"), default="asteroid", help="welche Prüfung (spiel.mjs)")
    sub.add_parser("senden", help="jeden gespeicherten Lauf an die Seite Modelltest senden (apps.<domain>/modelltest/)")
    sub.add_parser("spielhalle", help="jedes gespeicherte Spiel an die Spielhalle senden (apps.<domain>/spielhalle/)")
    pl = sub.add_parser("plan", help="den Plan der Seite abarbeiten: den nächsten geplanten Test, dann den nächsten")
    pl.add_argument("--stunden", type=float, default=0, help="nach so vielen Stunden keinen neuen Test mehr beginnen")
    sub.add_parser("sofort", help="„Jetzt starten“ der Seite: jede Minute nachsehen und solche Tests gleich ausführen "
                                  "(läuft immer; der Entrypoint der Werkstatt startet es)")
    a = ap.parse_args(argv)
    say = lambda s: print(s, flush=True)   # noqa: E731
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))   # the lease is given back in lauf's finally
    try:
        if a.cmd == "run":
            env, code = umgebung(), 0
            # one test at a time (sperre.py): a run waits for the one before it, never beside it
            halt = sperre.Sperre(ablage(), f"von Hand: {', '.join(a.modelle)}, {a.suite}")   # held until the process ends
            halt.warten(say=say)
            for nr, m in enumerate(a.modelle):
                if a.leiter is not None and not m.startswith(leiter.LEITER):
                    m = leiter.name(m, a.leiter or m)
                try:
                    skill = {"name": a.skill, "wie": "geladen"} if a.skill else \
                        {"name": a.ohne_skill, "wie": "aus"} if a.ohne_skill else None
                    erg = lauf(env, m, gewaehlt(a.suite, zum_lauf=True), a.denken, say=say,
                               n=max(1, a.wiederholungen), modus=a.modus, skill=skill, web=a.web, ton=a.ton,
                               danach=a.modelle[nr + 1:])
                except Abgelehnt as e:
                    say(f"{m}: {e}")
                    abgelehnt(m, str(e))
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
                bewerten(erg, say=say, ton=a.ton or None)
                schreiben(p, erg)
                say(kurz(erg))
            return 0
        if a.cmd == "nachmessen":
            for lid in a.laeufe:
                p = ablage() / "laeufe" / f"{Path(lid).stem}.json"
                erg = json.loads(p.read_text())
                if llama_nachtragen(erg, say=say):
                    schreiben(p, erg)
            return 0
        if a.cmd == "senden":
            return senden.alle(ablage() / "laeufe", say=say, vorher=mit_katalog)
        if a.cmd == "spielhalle":
            return spielhalle.alle(ablage(), say=say)
        if a.cmd in ("plan", "sofort"):
            env = umgebung()
            planlauf = lambda m, suiten, n, nr: lauf(env, m, suiten, None, say=say, n=n, modus="agent", plan_nr=nr)   # noqa: E731
            gpu = lambda: plan.gpu_frei(env, http)   # noqa: E731
            if a.cmd == "sofort":
                s = sperre.Sperre(ablage(), "„Jetzt starten“ der Seite")
                def runde(gesagt):
                    plan.entfernen_runde(lambda: katalog(env), laib_rufen, say=say)
                    plan.sofort_runde(s, planlauf, lambda x: gewaehlt(x, zum_lauf=True), gpu, sperre.fremd, say=say, gesagt=gesagt)
                plan.wache(runde, say=say)
                return 0
            s = sperre.Sperre(ablage(), "der Plan der Nacht")
            if not s.versuchen():
                say(f"Ein anderer Modelltest läuft ({s.halter()}); der Plan wartet auf die nächste Stunde.")
                return 0
            return plan.abarbeiten(planlauf, lambda x: gewaehlt(x, zum_lauf=True), gpu, say=say, stunden=a.stunden)
        if a.cmd == "import":
            ids = importieren(Path(a.ordner), say=say)
            say(f"{len(ids)} Läufe importiert, als Vorlauf markiert.")
            return 0
        f = Path(a.datei)
        got = pruefen.spiel_urteil(pruefen.spiel_pruefen(f, f.with_suffix(".png"), a.art))
        say(json.dumps(got, ensure_ascii=False, indent=1))
        return 0 if got["punkte"] is not None else 1
    except Abgelehnt as e:
        print("werkstatt modelltest:", e, file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

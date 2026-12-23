#!/opt/hermes/src/.venv/bin/python
"""werkstatt-brett-arbeiter (ADR 0038): how the Werkstatt's dispatcher starts a worker.

werkstatt-brett sets HERMES_BIN to this file, so Hermes' dispatcher runs
`<this> -p qwen --cli … chat -q "work kanban task <id>"` (kanban_db_dispatch
_worker_argv) instead of hermes itself. Anything without HERMES_KANBAN_TASK
passes straight to hermes. For a worker it adds the three things stock Hermes
does not do here:

1. **The card's model and the GPU.** A card works on its own model: Hermes'
   per-card `model_override` (set in Homes through the Bote's door, one of
   llama's presets), else the lane's (BRETT_PRESET, qwen4-35b-a3b), which
   is then written on the card. A preset outside the household window takes
   the box's GPU lease (MODEL_LEASE, laib ADR 0011) as the holder
   `werkstatt`, renewed while the worker runs and given back at the end.
   **No fallback** (owner 2026-12-05: „a card's model is assigned because
   the card should work with it“): while the lease is someone else's (409)
   or the model is loading, the worker waits, says once on the card who
   holds the GPU until when, and keeps the run alive (Hermes' heartbeat); a model switched on
   the card while it waits is taken at once. A model llama does not list
   any more blocks the card with a question; a model the household window
   allows runs without a lease.
2. **The end of a run.** Every run ends with complete, a question (block)
   or comment + block. A worker that exited without one of them leaves its
   card running; this blocks it with one plain German sentence (deuten():
   the exit code and the tail of the worker's output, laib Ablauf L-158):
   what happened, why in everyday words, the next step. Posted once, by
   one author: a sentence the card already says last is not said again,
   and after three runs ending alike on the same model the worker is not
   started again until the card changes model (owner 2026-12-08: „Und
   Fehler muss man sauber anzeigen!“). A model whose window is below
   Hermes' floor (MIN_FENSTER) never starts: the card goes back to the
   lane's model, says so once and runs on it.
3. **„Anhalten“** (owner 2026-12-05, „Besprechung als Normalfall“): the
   owner puts a running card back into Besprechung (Hermes' triage) from
   the Homes app. Hermes ends the run (reclaimed) and frees the claim, but
   it signals a worker only on its own host, and the door is in the bote
   pod. So the arbeiter looks at the card every WACHE_S while the worker
   runs; once the run is no longer this one's it stops the worker
   (SIGTERM), and the lease goes back as at any end. Nothing is blocked:
   the card is the owner's again.
4. **The context gauge.** The lane's config is rendered again first
   (werkstatt-brett profil), so Hermes knows the card's model's real window
   from llama's list (laib#1348). laib-kontext (brett_kontext.py) writes the
   run's `kontext` while it runs; Hermes' complete and block replace the
   run's metadata, so the last value is written into the ended run here.
5. **A card's frame** (werkstatt modelltest's A/B, guide/modelltest.md): a
   file `<the card's folder>.rahmen.json` beside the card's workspace (not
   in it: the worker does not see it) takes a skill away or switches the
   model's thinking for this worker (werkstatt-brett's rahmen_lesen). The
   lane's config is rendered with it before the worker and without it
   after, so the next card gets the lane as it is. A model test's card has
   no web search unless its frame says `web: true` (`--web an`, laib#1400).
6. **A model test card's session.** werkstatt modelltest counts the worker's model calls, tools,
   tokens, served model, compressions, skills opened and thoughts from Hermes' state.db, which is
   arbeiter's (#1407). At the end of a card the model test put up (author `modelltest`) this sums the
   session up (modelltest/sitzung.py) into the run's `sitzung_auszug`; dev reads only that. No
   message text leaves; a failure is written as „unknown“ and never stops the card's end.

7. **Routing and escalation** (laib ADR 0040, off unless BRETT_ROUTING=an, or a model test's frame names a
   `route`): a card of the lane that names no model gets one by its kind (brett_route.py: rules, else one
   short question to the household model; the owner's table), said on the card in one sentence. While it
   runs, the objective signals (N steps without progress, a red check when the worker says done, a block
   that asks nothing, an end of laib#1500's kinds a stronger model can change, the worker's own
   `werkstatt-weitergeben`) hand it to the next tier up, once per tier, never down: the run is reclaimed,
   the card gets the next model (or the Claude lane, only while the owner allows it), sinks behind the
   cards still waiting for the model on the GPU (one swap for a batch, not one per card), and says who
   works now and why. The GPU stays with its model for a moment when the next card waits for the same one.

8. **Until „Fertig, wenn“ is measured** (laib#1566 §5): laib-kontext's gate keeps a worker from ending the card
   while its check (pruefe.py) is red and sends it on, within a budget (werkstatt-fertig); while the worker runs,
   every new check in the card's folder becomes a „Zwischenstand“ on the card (Melder), at most one every 90 s.
   A model test's card runs without both (BRETT_FERTIG=aus): its measurement compares with earlier runs.

9. **The order's skills** (owner 2026-12-22): which of the guide's skills fit the order says a table (brett_skills.py,
   by its text and its kind); their short forms go into this worker's SOUL through the frame, and the run records
   what it was given and what the worker opened (`skills`, laib-kontext adds each one). A model test's card gets
   them only when its frame asks for it (`skills_nach_art`): earlier runs had none.

Runs with Hermes' own interpreter (the shebang), so it reads and writes the
board with hermes_cli.kanban_db, never the SQL of its own. The lease talks
plain HTTP (urllib).
"""
import importlib.util, json, os, re, signal, subprocess, sys, tempfile, threading, time, urllib.error, urllib.request
from pathlib import Path

HOLDER = "werkstatt"               # the service's name (laib's lease contract)
LEASE_TTL_S = 3600
WAIT_POLL_S = 60                   # how often a waiting worker asks the lease again
HEARTBEAT_S = 600                  # Hermes reclaims a run whose heartbeat is older than an hour
WACHE_S = 15                       # how often a running worker's card is looked at („Anhalten“)
AUTHOR = "werkstatt"
PROBE = "probe"                    # a trial's card: Hermes' tenant the Bote's door sets from metadata.probe (laib ADR 0039 §6)
LANE_PRESET = "qwen4-35b-a3b"      # the lane's model when the card names none (BRETT_PRESET overrides)
MODELLTEST = "modelltest"          # the model test's cards (their author), whose session is summed up at the end
MODELLTEST_DIR = "/opt/werkstatt/modelltest"
MIN_FENSTER = 64000                # Hermes' MINIMUM_CONTEXT_LENGTH: a worker refuses a smaller window at its start
GLEICH_STOPP = 3                   # runs ending alike on one model, then the worker is not started again
SCHWANZ = 16384                    # how much of the worker's output is kept to read its end
NACHLAUF_S = 120                   # how long the GPU keeps its model for the next card that waits for it (ADR 0040)
ROUTE_DIR = "/opt/werkstatt"       # brett_route.py in the image


def http(url, method="GET", key="", body=None, timeout=15):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    if key:
        req.add_header("Authorization", "Bearer " + key)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}
    except (OSError, ValueError):
        return 0, {}


def catalogue(models_url, http=http):
    """llama's presets as its proxy lists them (laib-lease's catalogue): {id: entry}, None when it does not answer."""
    status, body = http(models_url)
    if status != 200:
        return None
    return {str(m["id"]): m for m in (body.get("data") or []) if isinstance(m, dict) and m.get("id")}


def name_of(entry, preset):
    """The preset as a person reads it: its short name (Qwen 4), its label, else its id."""
    entry = entry or {}
    return entry.get("short") or entry.get("label") or preset


def uhr(epoch):
    return time.strftime("%H:%M", time.localtime(epoch)) if isinstance(epoch, (int, float)) else ""


def belegt(name, wer, bis):
    return "Wartet auf die Grafikkarte — %s, belegt von %s%s." % (name, wer or "jemand anderem", " bis " + bis if bis else "")


class Lease:
    """The GPU for one run: try_take() until it is ours, then give_back(); renews in between."""

    def __init__(self, url, key, http=http):
        self.url, self.key, self.http = url, key, http
        self.held, self.stop = False, threading.Event()
        self.posted = ""
        self.zeiten = {}   # when it began to wait, when llama took the order, when the model was ready (monotonic)

    def try_take(self, preset, name, household=False):
        """("ok", "") when the run may start on preset; ("warten", sentence) while it must wait;
        ("nie", sentence) when waiting cannot help."""
        self.zeiten.setdefault("start", time.monotonic())
        status, cur = self.http(self.url) if self.url else (0, {})
        if household:
            # the household's model answers without a lease, unless someone's window leaves it out
            if not self.url or (status == 200 and (cur.get("state") == "none" or preset in (cur.get("allowed") or [preset]))):
                return "ok", ""
            return "warten", belegt(name, cur.get("holder"), uhr(cur.get("expires_at")))
        if not self.url:
            return "nie", "Für die Werkstatt ist kein Zugang zur Grafikkarte eingerichtet: %s läuft nur mit ihr" % name
        loading = "%s lädt auf der Grafikkarte; die Arbeit beginnt, sobald es bereit ist." % name
        if self.posted == preset and status == 200 and cur.get("holder") == HOLDER:
            body = cur   # our window, its weights loading: GET until ready, never POST again
        else:
            status, body = self.http(self.url, "POST", self.key, {"model": preset, "ttl_s": LEASE_TTL_S, "holder": HOLDER})
            if status == 409:
                return "warten", belegt(name, body.get("holder"), uhr(body.get("expires_at")))
            if status == 400:
                return "nie", "Die Grafikkarte kennt %s nicht" % name
            if status not in (200, 202):
                return "warten", "Wartet auf die Grafikkarte — sie antwortet gerade nicht (%s)." % (status or "keine Verbindung")
            self.posted = preset
            self.zeiten.setdefault("post", time.monotonic())
        if body.get("state") != "ready":
            return "warten", loading
        self.held = True
        self.zeiten["bereit"] = time.monotonic()
        renew = int(body.get("renew_after") or 0)
        if renew > 0:
            threading.Thread(target=self._renew, args=(preset, renew), daemon=True).start()
        return "ok", ""

    def gpu(self):
        """the switch's cost for the model test (ADR 0040 §6): waiting for the GPU (another holder, the run before),
        and from llama taking the order to the model ready (unload and load); {} for the household's model"""
        z = self.zeiten
        if "post" not in z or "bereit" not in z:
            return {}
        return {"warten_s": round(z["post"] - z["start"], 1), "laden_s": round(z["bereit"] - z["post"], 1)}

    def _renew(self, preset, every):
        while not self.stop.wait(every):
            self.http(self.url, "POST", self.key, {"model": preset, "ttl_s": LEASE_TTL_S, "holder": HOLDER})

    def give_back(self, halten=""):
        """The GPU back; halten: the preset the next card waits for, kept loaded NACHLAUF_S longer instead (the
        lease's own TTL ends it when no card comes), never longer than that."""
        self.stop.set()
        if self.held or self.posted:
            if halten and halten == self.posted:
                self.http(self.url, "POST", self.key, {"model": halten, "ttl_s": NACHLAUF_S, "holder": HOLDER})
            else:
                self.http(self.url, "DELETE", self.key, {"holder": HOLDER})
            self.held, self.posted = False, ""


def zu_klein(entry):
    """A model whose window llama lists below Hermes' floor: its worker would refuse to start (field bug 2026-12-08)."""
    ctx = entry.get("ctx")
    return isinstance(ctx, int) and not isinstance(ctx, bool) and 0 < ctx < MIN_FENSTER


def tausend(n):
    return "%dk" % ((int(n) + 500) // 1000) if isinstance(n, (int, float)) and n > 0 else ""


def klein(name, ctx):
    k = tausend(ctx)
    return "%s kann keine Aufträge bearbeiten – sein Gedächtnis ist zu klein (%sein Auftrag braucht 64k)." % (
        name, k + ", " if k else "")


def zurueckgestellt(name, ctx, lane_name):
    return klein(name, ctx) + " Ich habe auf %s zurückgestellt und starte neu." % lane_name


def bekommen(lease, karte, models, sleep=time.sleep, clock=time.monotonic):
    """Waits until the card's model may run and returns it; None when the run must not start (the card
    moved on, or it was blocked with a question). karte: model() (the card's model, None when the run is
    no longer this one's), say(text), block(text), beat(). models() is llama's catalogue or None."""
    said, beat = "", clock()
    while True:
        preset = karte.model()
        if preset is None:
            return None
        known = models()
        if known is not None and preset not in known:
            karte.block("Das Modell %s hat die Box nicht mehr. Tipp oben auf der Karte auf das Modell und wähl ein anderes, "
                        "oder gib den Auftrag an Claude; dann antworte hier, und es geht weiter." % preset)
            return None
        entry = (known or {}).get(preset) or {}
        if zu_klein(entry):
            lane = karte.lane_preset
            if preset != lane and not zu_klein((known or {}).get(lane) or {}):
                karte.umstellen(lane)
                karte.say(zurueckgestellt(name_of(entry, preset), entry.get("ctx"), name_of(known.get(lane), lane)))
                continue
            karte.block(klein(name_of(entry, preset), entry.get("ctx")) + " Wähl oben auf der Karte ein Modell mit "
                        "mindestens 64k oder gib den Auftrag an Claude.")
            return None
        state, sentence = lease.try_take(preset, name_of(entry, preset), bool(entry.get("household")))
        if state == "ok":
            return preset
        if state == "nie":
            karte.block(sentence + ". Wähl oben auf der Karte ein anderes Modell oder gib den Auftrag an Claude.")
            return None
        if sentence != said:
            karte.say(sentence + " Willst du nicht warten, wähl oben auf der Karte ein anderes Modell.")
            said = sentence
        if clock() - beat >= HEARTBEAT_S:
            karte.beat()
            beat = clock()
        sleep(WAIT_POLL_S)


def with_model(argv, model):
    """Hermes' worker argv with `-m model` before the subcommand `chat`, the dispatcher's own `-m`
    (the card's model_override) replaced."""
    if not model or "chat" not in argv:
        return list(argv)
    i = argv.index("chat")
    head = list(argv[:i])
    if "-m" in head:
        j = head.index("-m")
        del head[j:j + 2]
    return head + ["-m", model] + list(argv[i:])


def hermes_argv():
    return [sys.executable, "-m", "hermes_cli.main"]


def profil(env, run=subprocess.run):
    """The lane's config again before the worker (werkstatt-brett profil): each model's real window from
    llama's list (laib#1348), so Hermes compresses at the card's model's window, not at a guess. A
    failure is said and the worker runs on the config it has."""
    try:
        p = run([env.get("BRETT_BIN") or "/usr/local/bin/werkstatt-brett", "profil"], env=env, capture_output=True, text=True, timeout=60)
        if p.returncode != 0:
            print("werkstatt-brett-arbeiter: profil: %s" % (p.stderr or p.stdout).strip()[-300:], file=sys.stderr)
    except (OSError, subprocess.SubprocessError) as e:
        print("werkstatt-brett-arbeiter: profil: %s" % e, file=sys.stderr)


def rahmen(env):
    """The card's frame beside its workspace folder, as text for BRETT_RAHMEN; "" when there is none."""
    ws = (env.get("HERMES_KANBAN_WORKSPACE") or "").rstrip("/")
    if not ws:
        return ""
    try:
        with open(ws + ".rahmen.json") as f:
            return f.read()
    except OSError:
        return ""


def ohne_web(frame):
    """A model test card's frame with the web off unless it says web: true (laib#1400): a run put up before
    `--web` existed, or with --web aus, is measured as it always was, without a search tool."""
    try:
        r = json.loads(frame or "{}")
    except ValueError:
        r = {}
    r = r if isinstance(r, dict) else {}
    r["web"] = r.get("web") is True
    return json.dumps(r)


def ohne_fertig(frame):
    """A model test card's frame with the loop against „Fertig, wenn“ out of its SOUL (laib#1566): its measurement
    compares with runs before the loop, and laib-kontext's gate is off for it (BRETT_FERTIG=aus) too."""
    try:
        r = json.loads(frame or "{}")
    except ValueError:
        r = {}
    r = r if isinstance(r, dict) else {}
    r["ohne_fertig"] = True
    return json.dumps(r)


def web_im_rahmen(frame):
    """False only when the card's frame says web: false; a frame that does not parse leaves the lane as it is"""
    try:
        r = json.loads(frame or "{}")
    except ValueError:
        return True
    return not (isinstance(r, dict) and r.get("web") is False)


class Ausgabe:
    """The worker's output passed on to the run's log as it comes, its last SCHWANZ bytes kept for deuten()."""

    def __init__(self, pipe, out=None):
        self.pipe, self.out, self.tail = pipe, out or sys.stdout.buffer, b""
        self.thread = threading.Thread(target=self._copy, daemon=True)
        self.thread.start()

    def _copy(self):
        for chunk in iter(lambda: self.pipe.read1(4096) if hasattr(self.pipe, "read1") else self.pipe.read(4096), b""):
            try:
                self.out.write(chunk)
                self.out.flush()
            except (OSError, ValueError):
                pass
            self.tail = (self.tail + chunk)[-SCHWANZ:]

    def text(self):
        self.thread.join(timeout=5)
        return self.tail.decode("utf-8", "replace")


def run_worker(argv, env, noch=lambda: True, every=WACHE_S, out=None):
    """The worker as a child (not exec: the lease and the end come after it); SIGTERM goes on to it. While it
    runs, noch() says whether the run is still this one's; once not („Anhalten“) the worker is stopped.
    (exit code, the tail of its output, whether this process was told to stop: Hermes' time limit)."""
    child = subprocess.Popen(argv, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    aus, gestoppt = Ausgabe(child.stdout, out), []

    def weiter(s, _f):
        gestoppt.append(s)
        child.send_signal(s)
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, weiter)
    code = warten(child, noch, every)
    return code, aus.text(), bool(gestoppt)


def warten(child, noch, every):
    while True:
        try:
            return child.wait(timeout=every)
        except subprocess.TimeoutExpired:
            pass
        try:
            mine = noch()
        except Exception:   # the board locked for a moment: look again next time
            mine = True
        if not mine:
            child.terminate()
            try:
                return child.wait(timeout=30)
            except subprocess.TimeoutExpired:
                child.kill()
                return child.wait()


def worker_env(env, datei, probe, web=True):
    """The worker's environment: the gauge's file, and LAIB_PROBE only on a trial's card (the card says so, nothing else).
    A frame with the web off (a model test's --web aus) also turns `werkstatt suche` off in its terminal, which
    otherwise finds the search in the entrypoint's file (laib#1489): WERKSTATT_SUCHE=aus, no address."""
    out = {k: v for k, v in env.items() if k not in ("LAIB_PROBE", "WERKSTATT_SUCHE")}
    out["BRETT_KONTEXT_DATEI"] = datei
    if probe:
        out["LAIB_PROBE"] = "1"
    if not web:
        out = {k: v for k, v in out.items() if k not in ("SUCHE_URL", "WERKSTATT_SUCHE_URL")}
        out["WERKSTATT_SUCHE"] = "aus"
    return out


# What a run that ended without complete or block says on its card (laib Ablauf L-158): the first pattern of
# the worker's output that matches is its kind; each is one sentence, what happened, why, the next step.
MUSTER = (
    ("kreis", r"I stopped retrying because I kept running|Tool guardrail halted"),   # brett.py's tool_loop_guardrails
    ("fenster", r"context window of [\d,.]+ tokens, which is below the minimum"),
    ("kontext", r"context[ _]length[ _]exceeded|maximum context length|exceeds? the (?:model'?s? )?context|"
                r"context (?:window )?(?:is )?full|too many tokens|prompt is too long"),
    ("verweigert", r"\b(?:HTTP(?: Error)?\s*|status(?: code)?[: ]\s*)?(403|401|429)\b.*?(?:forbidden|access denied|"
                   r"unauthori[sz]ed|too many requests|blocked)|(?:forbidden|access denied|blocked)\b.*?\b(403|401|429)\b"),
    ("zeit", r"timed out|timeout(?:error)?\b|deadline exceeded"),
    ("verbindung", r"couldn'?t start the model connection|connection refused|connecterror|apiconnectionerror|"
                   r"failed to establish a new connection|name or service not known|"
                   r"\b50[234]\b|service unavailable|model (?:is )?loading|loading model"),
    ("absturz", r"traceback \(most recent call last\)|segmentation fault|core dumped|killed|out of memory|memoryerror"),
)

LEER = ("goodbye", "initializing agent", "query:", "resume this session", "hermes --resume", "hermes -c", "session:",
        "title:", "duration:", "messages:", "[kanban-worker-exit]")


def flach(text):
    """The output on one line per line, Hermes' wrapping and box drawing gone, so a pattern matches across a wrap."""
    text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text or "")
    return re.sub(r"[ \t]*\n[ \t]*(?=[a-z0-9(,.])", " ", text)


def letzte_zeile(text):
    """The worker's last line that says something went wrong, short, no JSON, no path of the box; "" when none."""
    zeilen = [z.strip(" \t│╭╮╰╯─┊⚡") for z in flach(text).splitlines()]
    zeilen = [z for z in zeilen if z and not z.lower().startswith(LEER) and not re.fullmatch(r"[\W_]+", z)]
    wichtig = [z for z in zeilen if re.search(r"error|fehler|failed|couldn'?t|cannot|can'?t|refused|denied|exception|"
                                              r"invalid|not found|abort", z, re.I)]
    z = (wichtig or zeilen or [""])[-1]
    z = re.sub(r"\{.*\}|\[\{.*\}\]", "…", z)            # never raw JSON
    z = re.sub(r"(?:/[\w.@-]+){2,}", "…", z)                # nor a path
    z = re.sub(r"\s+", " ", z).strip()
    return z if len(z) <= 100 else z[:99].rstrip() + "…"


def wirt(text):
    """The site that refused, from the last address near a 403 (www. dropped): mobile.de; "" when none."""
    hosts = re.findall(r"https?://([A-Za-z0-9.-]+\.[A-Za-z]{2,})", text or "")
    return re.sub(r"^(?:www|m)\.", "", hosts[-1]) if hosts else ""


def deuten(code, tail, name, gestoppt=False, gpu=None, log=""):
    """The kind of a run's end and its one sentence for the card. code: the worker's exit code; tail: the end
    of its output; name: the card's model as a person reads it; gestoppt: this process was told to stop
    (Hermes' time limit); gpu: who holds the GPU now ({"holder", "expires_at"} from the lease) when not us;
    log: where the whole output is. Never Hermes' words, never raw JSON."""
    t = flach(tail)
    art = next((a for a, m in MUSTER if re.search(m, t, re.I | re.S)), "")
    if art == "zeit" and gestoppt or gestoppt and not art:
        return "zeit", ("Der Arbeiter hat zu lange gebraucht und wurde gestoppt. Teile den Auftrag in kleinere Schritte "
                        "und schreib den ersten auf die Karte, dann geht es weiter.")
    if art in ("verbindung", "zeit") and gpu and gpu.get("holder") and gpu.get("holder") != HOLDER:
        bis = uhr(gpu.get("expires_at"))
        return "belegt", ("%s hat die Grafikkarte verloren: %s braucht sie gerade%s. Schreib danach „weiter“ auf die "
                          "Karte, oder wähl oben ein anderes Modell." % (name, gpu["holder"], " bis " + bis if bis else ""))
    if code == 75 and not art:
        art = "verbindung"
    if art == "kreis":
        return art, ("%s hat sich im Kreis gedreht und immer wieder denselben Schritt gemacht, darum hat die Werkstatt "
                     "den Auftrag angehalten. Schreib auf die Karte, was er anders machen soll, oder wähl oben ein "
                     "anderes Modell." % name)
    if art == "fenster":
        return art, klein(name, 0) + " Wähl oben auf der Karte ein Modell mit mindestens 64k oder gib den Auftrag an Claude."
    if art == "kontext":
        return art, ("Der Auftrag wurde zu lang für das Gedächtnis von %s. Teile ihn in kleinere Schritte, oder wähl "
                     "oben auf der Karte ein Modell, das sich mehr merken kann." % name)
    if art == "verweigert":
        site = wirt(tail)
        wer = site or "Eine Webseite"
        return art, ("%s lässt die Box nicht hinein – automatische Abrufe sind dort gesperrt. Teile den Inhalt als "
                     "Screenshot oder Text auf der Karte, dann geht es weiter." % wer)
    if art == "zeit":
        return art, ("%s hat zu lange nicht geantwortet. Schreib „weiter“ auf die Karte, dann versucht er es noch "
                     "einmal; hilft das nicht, wähl oben ein anderes Modell." % name)
    if art == "verbindung":
        return art, ("Das Sprachmodell der Box war nicht erreichbar oder lud noch, %s kam nicht zu Wort. Schreib in ein "
                     "paar Minuten „weiter“ auf die Karte, dann versucht er es neu." % name)
    if art == "absturz" or code < 0 or code in (134, 137, 139):
        return "absturz", ("Der Arbeiter ist abgestürzt%s. Schreib „weiter“ auf die Karte, dann startet er neu; "
                           "passiert es wieder, gib den Auftrag an Claude." % zitat(letzte_zeile(tail)))
    if code == 0:
        return "ohne", ("Der Arbeiter hat aufgehört, ohne fertig zu werden oder dich etwas zu fragen. Schreib auf die "
                        "Karte, wie es weitergehen soll, dann macht er weiter.")
    return "unbekannt", ("Der Arbeiter ist unerwartet abgebrochen%s. Schreib „weiter“ auf die Karte, dann startet er "
                         "neu; passiert es wieder, gib den Auftrag an Claude.%s"
                         % (zitat(letzte_zeile(tail)), " Das ganze Protokoll: " + log if log else ""))


def zitat(zeile):
    return " – zuletzt stand da: „%s“" % zeile if zeile else ""


def gestoppt_text(satz):
    """The third run ending alike on one model: the sentence, and that it is not started again by itself."""
    return ("Dreimal hintereinander derselbe Fehler, deshalb startet der Arbeiter nicht mehr von selbst. " + satz +
            " Wählst du oben ein anderes Modell, geht es sofort weiter.")


def log_pfad(env, task_id):
    """Where Hermes' dispatcher writes this card's output: <board>/logs/<id>.log, beside the workspaces"""
    ws = (env.get("HERMES_KANBAN_WORKSPACE") or "").rstrip("/")
    return str(Path(ws).parent.parent / "logs" / (task_id + ".log")) if ws else ""


def block_with(kb, conn, task, text, run_id):
    """A comment and a block with text; not the card's last kind: a second block of one kind after an
    unblock is Hermes' loop (triage). The comment only when the card's last comment of the Werkstatt does
    not say it already (a retry says nothing new, laib Ablauf L-158). True when it blocked."""
    eigene = [c for c in (kb.list_comments(conn, task.id) if hasattr(kb, "list_comments") else []) if c.author == AUTHOR]
    if not eigene or eigene[-1].body.strip() != text.strip():
        kb.add_comment(conn, task.id, AUTHOR, text)
    kind = None if getattr(task, "block_kind", None) == "capability" else "capability"
    return kb.block_task(conn, task.id, reason=text, kind=kind, expected_run_id=int(run_id) if run_id else None)


class Karte:
    """The card of this run on the board, for bekommen(): its model, a line, a block, a heartbeat."""

    def __init__(self, kb, connect, task_id, run_id, lane_preset, beat_fn=None):
        self.kb, self.connect, self.id, self.run = kb, connect, task_id, run_id
        self.lane_preset, self.beat_fn = lane_preset, beat_fn

    def _with(self, fn):
        conn = self.connect()
        try:
            return fn(conn)
        finally:
            conn.close()

    def _mine(self, conn):
        t = self.kb.get_task(conn, self.id)
        if t is None or t.status != "running" or (self.run and t.current_run_id != int(self.run)) or t.assignee != "qwen":
            return None
        return t

    def model(self):
        """The card's model; the lane's written on a card that names none (the card carries what it works on)."""
        def read(conn):
            t = self._mine(conn)
            if t is None:
                return None
            if t.model_override:
                return t.model_override
            self.kb.set_model_override(conn, self.id, self.lane_preset)
            return self.lane_preset
        return self._with(read)

    def probe(self):
        """A card Homes' „Ausprobieren“ filed (laib ADR 0039 §6): the Bote's door keeps metadata.probe as Hermes'
        tenant "probe"; its worker runs with LAIB_PROBE, so every proposal it files is a Probe."""
        return self._with(lambda conn: getattr(self.kb.get_task(conn, self.id), "tenant", None) == PROBE)

    def modelltest(self):
        """A card werkstatt modelltest put up (its author): it works without the web unless its frame says web: true."""
        return self._with(lambda conn: getattr(self.kb.get_task(conn, self.id), "created_by", None) == MODELLTEST)

    def noch(self):
        """Is the run still this one's (not „Anhalten“, not taken back by Hermes)?"""
        return self._with(lambda conn: self._mine(conn) is not None)

    def say(self, text):
        self._with(lambda conn: self.kb.add_comment(conn, self.id, AUTHOR, text))

    def text(self):
        """the card's brief (also after it ended: the model test's calibration asks after the worker's complete)"""
        t = self._with(lambda conn: self.kb.get_task(conn, self.id))
        return (t.body or "") if t is not None else ""

    def auftrag(self):
        """title and brief, what the order's kind and skills are chosen by"""
        t = self._with(lambda conn: self.kb.get_task(conn, self.id))
        return "%s\n%s" % (t.title or "", t.body or "") if t is not None else ""

    def umstellen(self, preset):
        """The card to preset (a model whose window is too small goes back to the lane's)."""
        self._with(lambda conn: self._mine(conn) is not None and self.kb.set_model_override(conn, self.id, preset))

    def block(self, text):
        self._with(lambda conn: (lambda t: t is not None and block_with(self.kb, conn, t, text, self.run))(self._mine(conn)))

    def einteilen(self, route, R, frag=None, namen=lambda m: m, text=None):
        """The first choice of a card that names no model yet (ADR 0040): its kind by the rules (frag(text): the
        household model's word when none matched), the table's tier; claude reassigns it to the Claude lane (the
        run is given back, no worker here). The record for the run's `modellwahl`, None when the card has a model
        or is not this run's. text: what is classified instead of title and brief (a model test's task, without
        its bookkeeping)."""
        t = self._with(self._mine)
        if t is None or t.model_override:
            return None
        text = text or "%s\n%s" % (t.title or "", t.body or "")
        kind, wie = R.einordnen(text)
        if kind is None and frag is not None:
            kind, wie = frag(text), "modell"
            wie = wie if kind else ""
        ziel = route.ziel(kind)
        weiter = R.naechste(route.leiter, ziel)
        name = "Claude" if ziel == R.CLAUDE else namen(ziel)
        satz = R.start_satz(name, kind, ("Claude" if weiter == R.CLAUDE else namen(weiter)) if weiter else "")
        record = {"art": "einteilung", "nach": ziel, "art_der_karte": kind, "wie": wie or "standard", "satz": satz}
        if ziel == R.CLAUDE:
            self.an(R.CLAUDE, satz)
        else:
            self._with(lambda conn: self._mine(conn) is not None and self.kb.set_model_override(conn, self.id, ziel))
            self.say(satz)
        return record

    def an(self, nach, satz, prio=None):
        """The card to the next tier (ADR 0040): this run reclaimed (the worker is this process's child, so Hermes
        signals nothing), the model or the Claude lane set, its priority lowered behind the cards that wait for the
        model on the GPU, and its sentence. False when the run is no longer this one's."""
        def go(conn):
            t = self._mine(conn)
            if t is None:
                return False
            self.kb.reclaim_task(conn, self.id, reason="weitergegeben", signal_fn=lambda _pid, _sig: None)
            if nach == "claude":
                self.kb.set_model_override(conn, self.id, None)
                self.kb.assign_task(conn, self.id, "claude")
            else:
                self.kb.set_model_override(conn, self.id, nach)
            if prio is not None:
                self.kb.edit_task(conn, self.id, priority=prio)
            self.kb.add_comment(conn, self.id, AUTHOR, satz)
            return True
        return self._with(go)

    def prioritaet(self):
        return self._with(lambda conn: getattr(self.kb.get_task(conn, self.id), "priority", 0) or 0)

    def schritte(self):
        """the worker's tool calls so far in this run (laib-kontext's `stand`), 0 before the first"""
        meta = self._with(lambda conn: run_meta(conn, self.run)) if self.run else None
        stand = (meta or {}).get("stand")
        n = stand.get("schritte") if isinstance(stand, dict) else 0
        return n if isinstance(n, int) and not isinstance(n, bool) else 0

    def eigene(self):
        """how many lines the lane wrote on the card: a new one is progress"""
        return self._with(lambda conn: sum(1 for c in self.kb.list_comments(conn, self.id) if c.author == "qwen"))

    def wartende(self):
        """the models the lane's other ready cards wait for"""
        return self._with(lambda conn: {t.model_override for t in self.kb.list_tasks(conn, assignee="qwen", status="ready")
                                        if t.id != self.id and t.model_override})

    def wahlen(self):
        return self._with(lambda conn: wahlen(conn, self.id))

    def vermerken(self, neu):
        """neu merged into this run's metadata now, so Homes shows it while the card runs; finish() writes it again
        (Hermes' complete and block replace the run's metadata)"""
        def go(conn):
            with self.kb.write_txn(conn):
                meta = run_meta(conn, self.run)
                if meta is not None:
                    meta.update(neu)
                    conn.execute("UPDATE task_runs SET metadata = ? WHERE id = ?", (json.dumps(meta, ensure_ascii=False), int(self.run)))
        if self.run:
            self._with(go)

    def beat(self):
        if self.beat_fn:
            self._with(lambda conn: self.beat_fn(conn, self.id, note="wartet auf die Grafikkarte",
                                                 expected_run_id=int(self.run) if self.run else None))


def run_meta(conn, run_id):
    """the run's metadata as a dict; None when there is no such run"""
    row = conn.execute("SELECT metadata FROM task_runs WHERE id = ?", (int(run_id),)).fetchone()
    if row is None:
        return None
    try:
        meta = json.loads(row["metadata"]) if row["metadata"] else {}
    except ValueError:
        meta = {}
    return meta if isinstance(meta, dict) else {}


def fehler_vorher(conn, task_id, run_id):
    """The failures of the card's ended runs before this one, newest first: each run's `fehler`
    ({art, modell, satz, stopp}), None for a run that ended otherwise."""
    rows = conn.execute("SELECT id, metadata FROM task_runs WHERE task_id = ? AND id != ? ORDER BY id DESC",
                        (task_id, int(run_id or 0))).fetchall()
    out = []
    for row in rows:
        try:
            meta = json.loads(row["metadata"]) if row["metadata"] else {}
        except ValueError:
            meta = {}
        f = meta.get("fehler") if isinstance(meta, dict) else None
        out.append(f if isinstance(f, dict) else None)
    return out


def wahlen(conn, task_id):
    """the card's model choices so far, oldest first: each run's `modellwahl` (ADR 0040)"""
    out = []
    for row in conn.execute("SELECT metadata FROM task_runs WHERE task_id = ? ORDER BY id", (task_id,)).fetchall():
        try:
            meta = json.loads(row["metadata"]) if row["metadata"] else {}
        except ValueError:
            meta = {}
        w = meta.get("modellwahl") if isinstance(meta, dict) else None
        if isinstance(w, dict):
            out.append(w)
    return out


def route_gilt(route, model, bisher, aus_rahmen):
    """Is the card's model the routing's? A model test's frame: the model is on its ladder. The setting: the card's
    last choice was the routing's and is still its model (a model the owner chose is his, ADR 0040 §2)."""
    if route is None or model not in route.leiter:
        return False
    return aus_rahmen or bool(bisher) and bisher[-1].get("nach") == model


def gleich(vorher, art, modell):
    """How many runs before this one ended alike (same kind, same model), one after the other."""
    n = 0
    for f in vorher:
        if not f or f.get("art") != art or f.get("modell") != modell:
            break
        n += 1
    return n


def gesperrt(connect, task_id, run_id, modell):
    """The stop (GLEICH_STOPP runs ending alike) the card's last run left on this model, as its `fehler`; None
    when the worker may start."""
    conn = connect()
    try:
        vorher = fehler_vorher(conn, task_id, run_id)
    finally:
        conn.close()
    f = vorher[0] if vorher else None
    return f if f and f.get("stopp") and f.get("modell") == modell and f.get("satz") else None


def finish(kb, connect, task_id, run_id, code, kontext, auszug=None, ende=None, modell="", stopp=False, modellwahl=None,
           messung=None, skills=None):
    """After the worker: a card left running is blocked with ende's sentence (deuten(); a bare code says what
    it can), the third alike in a row with the stop; then the gauge and the failure go into the ended run
    (Hermes' block, like complete, replaces the run's metadata). On a card of the model test, auszug(session
    id) sums up the worker's session for it (`sitzung_auszug`, sitzung.py): the session is arbeiter's, and dev
    reads only this. stopp: ende is a stop already (no worker started), said as it is. True when it blocked."""
    conn = connect()
    try:
        task = kb.get_task(conn, task_id)
        blocked, fehler = False, None
        if task is not None and task.status == "running" and (not run_id or task.current_run_id == int(run_id)):
            art, satz = ende or deuten(code, "", modell or "Das Modell")
            fehler = {"art": art, "modell": modell, "satz": satz}
            if stopp or run_id and gleich(fehler_vorher(conn, task_id, run_id), art, modell) + 1 >= GLEICH_STOPP:
                fehler.update(satz=satz if stopp else gestoppt_text(satz), stopp=True)
            blocked = block_with(kb, conn, task, fehler["satz"], run_id)
        if not run_id:
            return blocked
        neu = {"kontext": kontext} if kontext else {}
        if modellwahl:   # who works on the card and why (ADR 0040): Homes shows its sentence, the model test counts hops
            neu["modellwahl"] = modellwahl
        if skills:   # what the order was given and what its worker opened: Homes shows the titles
            neu["skills"] = skills
        if messung and task is not None and getattr(task, "created_by", None) == MODELLTEST:
            neu.update(messung)   # a route's measurement: the GPU's switch, the fast model's calibration
        if fehler:   # Homes shows the card as failed with this sentence (its `ergebnis`, laib#1349)
            neu.update(fehler=fehler, ergebnis="gescheitert")
        if auszug and task is not None and getattr(task, "created_by", None) == MODELLTEST:
            # always written, so a summary the worker put on its run itself is never the one read
            neu["sitzung_auszug"] = auszug((run_meta(conn, run_id) or {}).get("worker_session_id"))
        if neu:
            with kb.write_txn(conn):
                meta = run_meta(conn, run_id)
                if meta is not None:
                    meta.update(neu)
                    conn.execute("UPDATE task_runs SET metadata = ? WHERE id = ?", (json.dumps(meta, ensure_ascii=False), int(run_id)))
        return blocked
    finally:
        conn.close()


def state_db(env):
    """the worker's Hermes state.db: its HERMES_HOME is the lane's profile (the dispatcher's), else the
    profile under the gateway's home"""
    home = Path(env.get("HERMES_HOME") or Path.home() / ".hermes")
    if home.parent.name == "profiles":
        return home / "state.db"
    return home / "profiles" / (env.get("HERMES_PROFILE") or "qwen") / "state.db"


def sitzung_modul(env):
    """werkstatt modelltest's sitzung.py (stdlib only): beside this file in the repo, /opt/werkstatt/modelltest
    in the image"""
    for d in (env.get("BRETT_MODELLTEST"), os.path.join(os.path.dirname(os.path.realpath(__file__)), "modelltest"), MODELLTEST_DIR):
        if d and os.path.isfile(os.path.join(d, "sitzung.py")):
            spec = importlib.util.spec_from_file_location("werkstatt_sitzung", os.path.join(d, "sitzung.py"))
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    raise FileNotFoundError("sitzung.py des Modelltests fehlt im Image")


def auszug_lesen(env, sid, ordner=""):
    """the session's summary for the model test; {"unbekannt": why} on any failure, never an exception"""
    try:
        return sitzung_modul(env).auszug(state_db(env), sid, ordner)
    except Exception as e:   # noqa: BLE001 — the card's end must not fail on it
        return {"unbekannt": ("%s: %s" % (type(e).__name__, e))[:300]}


def load_env(path, env):
    """env plus the KEY=value lines of the entrypoint's file (werkstatt-brett's load_env, the same file)"""
    out = dict(env)
    try:
        with open(path) as f:
            for line in f:
                k, sep, v = line.rstrip("\n").partition("=")
                if sep and k and not k.startswith("#"):
                    out.setdefault(k, v)
    except OSError:
        pass
    return out


def gpu_jetzt(lease):
    """Who holds the GPU now, when it is not the Werkstatt: the lease's answer, None otherwise (or unknown)."""
    status, cur = lease.http(lease.url) if lease.url else (0, {})
    if status == 200 and cur.get("state") != "none" and cur.get("holder") not in (None, "", HOLDER):
        return cur
    return None


def fenster_aus(tail):
    """The window Hermes refused, from its start error: 32768; 0 when it does not say."""
    m = re.search(r"context window of ([\d,.]+) tokens", flach(tail))
    return int(re.sub(r"\D", "", m.group(1)) or 0) if m else 0


def modul(env, name):
    """a module of the Werkstatt (stdlib only): beside this file in the repo, /opt/werkstatt in the image; None when
    it is missing"""
    for d in (env.get("BRETT_ROUTE_DIR"), os.path.dirname(os.path.realpath(__file__)), ROUTE_DIR):
        if d and os.path.isfile(os.path.join(d, name + ".py")):
            spec = importlib.util.spec_from_file_location("werkstatt_" + name, os.path.join(d, name + ".py"))
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    return None


def fertig_modul(env):
    """werkstatt-fertig (laib#1566 §5); without it the card runs without interim reports, as before"""
    return modul(env, "fertig")


def skills_geben(S, R, karte, frame, kind, test):
    """(the frame with the order's skills, the run's record of them): the table's choice (brett_skills.waehlen) by the
    card's words and its kind — the routing's, else the rules'. A model test's card gets them only when its frame
    says `skills_nach_art`, chosen by the task's own words (`auftrag`)."""
    try:
        r = json.loads(frame or "{}")
    except ValueError:
        r = {}
    r = r if isinstance(r, dict) else {}
    namen = []
    if not test or r.get("skills_nach_art") is True:
        text = r.get("auftrag") if test and isinstance(r.get("auftrag"), str) else karte.auftrag()
        weg = r.get("ohne_skills") if isinstance(r.get("ohne_skills"), list) else []
        namen = [n for n in S.waehlen(text, kind or R.einordnen(text)[0]) if n not in weg]
    if namen:
        frame = json.dumps(dict(r, skills=namen))
    return frame, {"gegeben": S.mit_titel([S.IMMER] + namen), "geoeffnet": []}


def melden(karte, melder):
    """a new check in the card's folder as a „Zwischenstand“ on the card (werkstatt-fertig's Melder), while the
    worker runs; never stops the watch"""
    try:
        text = melder.neu() if melder else None
        if text:
            karte.say(text)
    except Exception:   # the board locked for a moment, the log half written: next time
        pass
    return True


def route_modul(env):
    """brett_route.py, which every card needs"""
    mod = modul(env, "brett_route")
    if mod is None:
        raise FileNotFoundError("brett_route.py fehlt im Image")
    return mod


class Routing:
    """ADR 0040 for one run: whether it routes the card, the next tier, the watch while the worker runs, the hop.
    route: the owner's setting while it is on, or a model test's frame (`route`), which counts while it is off."""

    def __init__(self, R, karte, env, frame, namen):
        try:
            r = json.loads(frame or "{}")
        except ValueError:
            r = {}
        r = r if isinstance(r, dict) else {}
        einst = R.Einstellung.aus_env(env)
        rahmen_route = R.Einstellung.aus_rahmen(r, tabelle=einst.tabelle)   # the owner's table on the test's ladder
        self.R, self.karte, self.namen = R, karte, namen
        self.route = rahmen_route or (einst if einst.an else None)
        self.aus_rahmen = rahmen_route is not None
        self.wahl, self.weiter, self.kind, self.signal, self.datei, self.fort = None, None, None, {}, "", None
        # a model test's route: each tier's thinking, and the fast model's calibration at its end (ADR 0040 §6)
        self.rahmen_test = r if self.aus_rahmen else {}
        # every model test card ends with the same self-assessment, routed or not (laib#1509); the frame says it
        self.kalibrieren = r.get("kalibrieren") is True

    def einteilen(self, frag=None):
        """a card that names no model: its first tier by its kind, the setting's or a model test's route alike (a
        model test's card is classified on its task, `auftrag` in its frame: its brief's bookkeeping — pruefe.py,
        the folder, „nichts zu installieren“ — would make every card code)"""
        if self.route is not None:
            auftrag = self.rahmen_test.get("auftrag")
            self.wahl = self.karte.einteilen(self.route, self.R, frag, self.namen,
                                             auftrag if isinstance(auftrag, str) and auftrag.strip() else None)

    def vorbereiten(self, model):
        """the next tier for this run's model; the signal file the worker and the plugin's gate write to"""
        if self.route is None:   # off: not even the board is asked
            return
        bisher = self.karte.wahlen() + ([self.wahl] if self.wahl else [])
        if not route_gilt(self.route, model, bisher, self.aus_rahmen):
            return
        self.kind = next((w.get("art_der_karte") for w in reversed(bisher) if w.get("art_der_karte")), None)
        self.weiter = self.R.naechste(self.route.leiter, model, self.R.besucht(bisher))
        if self.weiter:
            fd, self.datei = tempfile.mkstemp(prefix="weiter-", suffix=".json")
            os.close(fd)
            self.fort = self.R.Fortschritt(self.route.schritte)

    def rahmen(self, frame, model=""):
        """the frame with `weitergeben` while there is a tier above (the SOUL names the command then), and a model
        test's tier with its own thinking level"""
        if not self.weiter and not self.rahmen_test.get("stufen"):
            return frame
        try:
            r = json.loads(frame or "{}")
        except ValueError:
            r = {}
        r = r if isinstance(r, dict) else {}
        if self.rahmen_test.get("stufen"):
            r = self.R.stufen_rahmen(dict(r, stufen=self.rahmen_test["stufen"]), model)
            r.pop("stufen", None)
        if self.weiter:
            r["weitergeben"] = True
        return json.dumps(r)

    def messen(self, model, ws, brief, env, eintrag=None):
        """a model test's card at the end of its run: the model asked how sure it is and whether someone else should
        do it (laib#1509), while it is still on the GPU. On a route only its first tier, whose folder is kept for the
        hidden checks too (before a hop); {} otherwise. eintrag: the model's preset in llama's list (its effort)"""
        if not self.kalibrieren or not ws:
            return {}
        if self.aus_rahmen and model != self.route.leiter[0]:
            return {}
        k = self.R.kalibrieren(brief, ws, env.get("MODEL_URL") or "", env.get("MODEL_KEY") or "", model, eintrag=eintrag)
        if self.aus_rahmen:
            k["stand"] = self.R.stand_sichern(ws)
        return {"kalibrierung": k}

    def wache(self, ws):
        """False once a signal says the card goes up (the worker is stopped then)"""
        if not self.weiter:
            return True
        s = self.R.signal_lesen(self.datei)
        if s:
            self.signal = s
            return False
        n = self.karte.schritte()
        if self.fort.tick(n, (self.R.fingerabdruck(ws), self.karte.eigene())):
            self.signal = {"art": "stillstand", "schritte": n - self.fort.marke}
            return False
        return True

    def nach_lauf(self, model, ende):
        """after the worker: the hop when a signal fired, else None. ende: deuten()'s kind and sentence"""
        if not self.weiter:
            return None
        s = self.signal or self.R.signal_lesen(self.datei)
        if not s and ende and ende[0] in self.R.ESKALIERBAR:
            s = {"art": "fehler", "fehler": ende[0]}
        if not s:
            return None
        nach = "Claude" if self.weiter == self.R.CLAUDE else self.namen(self.weiter)
        satz = self.R.satz(nach, self.kind, s, self.namen(model))
        if not self.karte.an(self.weiter, satz, self.karte.prioritaet() - 1):
            return None
        self.wahl = {"art": "weitergabe", "von": model, "nach": self.weiter, "signal": s.get("art"),
                     "art_der_karte": self.kind, "satz": satz}
        if s.get("schritte"):
            self.wahl["schritte"] = s["schritte"]
        return self.wahl

    def halten(self, model):
        """the model to keep on the GPU for the next card (only while routing; never the household's lease)"""
        try:
            return model if self.route is not None and self.R.warm_halten(model, self.karte.wartende()) else ""
        except Exception:   # the board locked for a moment: give the GPU back as always
            return ""

    def aufraeumen(self):
        if self.datei:
            try:
                os.unlink(self.datei)
            except OSError:
                pass


def frag_haus(env, R, known, lease):
    """the household model's word for a card no rule placed (ADR 0040 §1): only while no window holds the GPU, so a
    label never costs a swap; None otherwise"""
    def frag(text):
        haus = next((m for m, e in (known or {}).items() if e.get("household")), None)
        if lease.url:
            status, cur = lease.http(lease.url)
            if status != 200 or cur.get("state") != "none":
                return None
        return R.frag_modell(text, env.get("MODEL_URL"), env.get("MODEL_KEY"), haus)
    return frag


def main(argv, env=os.environ):
    env = load_env(env.get("BRETT_ENV") or "/run/arbeiter/brett.env", env)
    task_id = env.get("HERMES_KANBAN_TASK")
    if not task_id:
        os.execv(sys.executable, hermes_argv() + argv)
    from hermes_cli import kanban_db as kb
    from hermes_cli.kanban_db_connect import connect
    from hermes_cli.kanban_db_dispatch import heartbeat_worker
    signal.signal(signal.SIGTERM, lambda _s, _f: sys.exit(143))   # stopped while it waits: the lease goes back

    def neue_lease():
        return Lease(env.get("MODEL_LEASE", "").strip(), env.get("MODEL_KEY", "").strip())
    lease = neue_lease()
    run_id = env.get("HERMES_KANBAN_RUN_ID")
    lane = env.get("BRETT_PRESET") or LANE_PRESET
    karte = Karte(kb, connect, task_id, run_id, lane, heartbeat_worker)
    models_url = (env.get("MODEL_URL") or "").rstrip("/") + "/models"

    def katalog():
        return catalogue(models_url)
    frame = rahmen(env)
    known0 = katalog() or {}
    routing = Routing(route_modul(env), karte, env, frame, lambda m: name_of(known0.get(m), m))
    try:
        routing.einteilen(frag_haus(env, routing.R, known0, lease))
        if routing.wahl:
            karte.vermerken({"modellwahl": routing.wahl})
        model = bekommen(lease, karte, katalog)
    except BaseException:
        lease.give_back()
        raise
    stopp = gesperrt(connect, task_id, run_id, model) if model else None
    if model is None or stopp:   # the card moved on while it waited, or it asks which model; no worker this run
        lease.give_back()
        if stopp:   # three runs ended alike on this model: not again until the card changes model, said once
            finish(kb, connect, task_id, run_id, 1, None, None, (stopp["art"], stopp["satz"]), model, stopp=True)
        elif routing.wahl:   # handed to the Claude lane at its first choice: the run says why
            finish(kb, connect, task_id, run_id, 0, None, modellwahl=routing.wahl)
        return 0
    fd, datei = tempfile.mkstemp(prefix="kontext-", suffix=".json")
    os.close(fd)
    code, ende = 1, None
    test = karte.modelltest()
    if test:
        frame = ohne_web(frame)
        frame = ohne_fertig(frame)
    # what the worker had, for the model test's record: the search only with SearXNG and a frame that allows it
    web = bool(env.get("SUCHE_URL")) and json.loads(frame).get("web") is True if test else None
    routing.vorbereiten(model)
    frame = routing.rahmen(frame, model)
    messung = {"gpu": lease.gpu()} if test and lease.gpu() else {}
    ws = env.get("HERMES_KANBAN_WORKSPACE") or ""
    F = None if test else fertig_modul(env)   # a model test's card runs as before: its measurement compares runs
    melder = F.Melder(ws, time.time()) if F and ws else None
    S, skills_datei = modul(env, "brett_skills"), ""
    if S:
        frame, stand = skills_geben(S, routing.R, karte, frame, routing.kind, test)
        fd, skills_datei = tempfile.mkstemp(prefix="skills-", suffix=".json")
        with os.fdopen(fd, "w") as f:
            json.dump(stand, f)
        karte.vermerken({"skills": stand})
    try:
        profil(dict(env, BRETT_RAHMEN=frame) if frame else env)
        web_an = web_im_rahmen(frame)
        while model:
            wenv = worker_env(env, datei, karte.probe(), web_an)
            wenv["BRETT_SKILLS_DATEI"] = skills_datei
            if routing.datei:
                wenv[routing.R.DATEI] = routing.datei
            if test:
                wenv["BRETT_FERTIG"] = "aus"   # laib-kontext's loop against „Fertig, wenn“ (laib#1566) stays off
            code, tail, gestoppt = run_worker(hermes_argv() + with_model(argv, model), wenv,
                                              lambda: karte.noch() and routing.wache(ws) and melden(karte, melder))
            known = katalog() or {}
            name = name_of(known.get(model), model)
            ende = deuten(code, tail, name, gestoppt, gpu_jetzt(lease) if code else None, log_pfad(env, task_id))
            if ende[0] != "fenster" or model == lane or not karte.noch():
                break
            # the window too small after all (llama's list did not say): back to the lane's model, once, said
            karte.umstellen(lane)
            karte.say(zurueckgestellt(name, fenster_aus(tail), name_of(known.get(lane), lane)))
            lease.give_back()
            lease, ende = neue_lease(), None
            model = bekommen(lease, karte, katalog)
        if test and model:
            messung.update(routing.messen(model, ws, karte.text(), env, known.get(model)))   # its effort (llama's list)
        routing.nach_lauf(model, ende)
    finally:
        if frame:   # the next card gets the lane as it is
            profil(env)
        lease.give_back(routing.halten(model))
        routing.aufraeumen()
        try:
            with open(datei) as f:
                kontext = json.load(f)
        except (OSError, ValueError):
            kontext = None
        os.unlink(datei)
        skills = S.lesen(skills_datei) if S else None
        if skills_datei:
            os.unlink(skills_datei)
        finish(kb, connect, task_id, run_id, code, kontext, lambda sid: dict(auszug_lesen(env, sid, ws), web=web),
               ende, model or "", modellwahl=routing.wahl, messung=messung, skills=skills)
    return code


if __name__ == "__main__":
    os.umask(0o002)   # the board's files stay the group's (werkstatt-brett)
    sys.exit(main(sys.argv[1:]))

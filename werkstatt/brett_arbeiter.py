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
   `werkstatt`, renewed while the worker runs and given back at the end, as
   the autoloop does. **No fallback** (owner 2026-12-05: „a card's model is
   assigned because the card should work with it“): while the lease is
   someone else's (409), the autoloop's for another preset, or the model is
   loading, the worker waits, says once on the card who holds the GPU until
   when, and keeps the run alive (Hermes' heartbeat); a model switched on
   the card while it waits is taken at once. A model llama does not list
   any more blocks the card with a question; a model the household window
   allows runs without a lease.
2. **The end of a run.** Every run ends with complete, a question (block)
   or comment + block. A worker that exited without one of them leaves its
   card running; this blocks it, with a comment saying what happened and
   what to do next.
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

Runs with Hermes' own interpreter (the shebang), so it reads and writes the
board with hermes_cli.kanban_db, never the SQL of its own. The lease talks
plain HTTP (urllib).
"""
import importlib.util, json, os, signal, subprocess, sys, tempfile, threading, time, urllib.error, urllib.request
from pathlib import Path

HOLDER = "werkstatt"               # the service's name, as the autoloop's (laib's lease contract)
LEASE_TTL_S = 3600
WAIT_POLL_S = 60                   # how often a waiting worker asks the lease again
HEARTBEAT_S = 600                  # Hermes reclaims a run whose heartbeat is older than an hour
WACHE_S = 15                       # how often a running worker's card is looked at („Anhalten“)
AUTHOR = "werkstatt"
PROBE = "probe"                    # a trial's card: Hermes' tenant the Bote's door sets from metadata.probe (laib ADR 0039 §6)
LANE_PRESET = "qwen4-35b-a3b"      # the lane's model when the card names none (BRETT_PRESET overrides)
MODELLTEST = "modelltest"          # the model test's cards (their author), whose session is summed up at the end
MODELLTEST_DIR = "/opt/werkstatt/modelltest"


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

    def try_take(self, preset, name, household=False):
        """("ok", "") when the run may start on preset; ("warten", sentence) while it must wait;
        ("nie", sentence) when waiting cannot help."""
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
            if not self.posted and status == 200 and cur.get("holder") == HOLDER and cur.get("state") != "none" \
                    and cur.get("alias") not in ("", preset):
                # the autoloop (pi) holds the Werkstatt's window for its own preset: a POST would switch its model
                return "warten", belegt(name, "pi in der Werkstatt (Modell %s)" % cur.get("alias"), uhr(cur.get("expires_at")))
            status, body = self.http(self.url, "POST", self.key, {"model": preset, "ttl_s": LEASE_TTL_S, "holder": HOLDER})
            if status == 409:
                return "warten", belegt(name, body.get("holder"), uhr(body.get("expires_at")))
            if status == 400:
                return "nie", "Die Grafikkarte kennt %s nicht" % name
            if status not in (200, 202):
                return "warten", "Wartet auf die Grafikkarte — sie antwortet gerade nicht (%s)." % (status or "keine Verbindung")
            self.posted = preset
        if body.get("state") != "ready":
            return "warten", loading
        self.held = True
        renew = int(body.get("renew_after") or 0)
        if renew > 0:
            threading.Thread(target=self._renew, args=(preset, renew), daemon=True).start()
        return "ok", ""

    def _renew(self, preset, every):
        while not self.stop.wait(every):
            self.http(self.url, "POST", self.key, {"model": preset, "ttl_s": LEASE_TTL_S, "holder": HOLDER})

    def give_back(self):
        self.stop.set()
        if self.held or self.posted:
            self.http(self.url, "DELETE", self.key, {"holder": HOLDER})
            self.held, self.posted = False, ""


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


def web_im_rahmen(frame):
    """False only when the card's frame says web: false; a frame that does not parse leaves the lane as it is"""
    try:
        r = json.loads(frame or "{}")
    except ValueError:
        return True
    return not (isinstance(r, dict) and r.get("web") is False)


def run_worker(argv, env, noch=lambda: True, every=WACHE_S):
    """The worker as a child (not exec: the lease and the end come after it); SIGTERM goes on to it. While it
    runs, noch() says whether the run is still this one's; once not („Anhalten“) the worker is stopped."""
    child = subprocess.Popen(argv, env=env)
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda s, _f: child.send_signal(s))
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


def ending(code):
    """The comment for a run that ended without complete or block: what happened, the next step."""
    # 75: Hermes gave up on the model (EX_TEMPFAIL: the provider did not answer, its retries spent)
    wie = {0: "ohne Ergebnis", 75: "ohne Ergebnis, weil das Sprachmodell nicht antwortete"}.get(code, "mit Fehler %d" % code)
    return ("Der Lauf ist %s zu Ende gegangen, ohne Abschluss, Frage oder Grund. Nächster Schritt: "
            "schreib eine Antwort oder einen Hinweis auf die Karte, dann läuft sie wieder; "
            "oder gib sie an Claude (Arbeiter wechseln)." % wie)


def block_with(kb, conn, task, text, run_id):
    """A comment and a block with text; not the card's last kind: a second block of one kind after an
    unblock is Hermes' loop (triage). True when it blocked."""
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

    def block(self, text):
        self._with(lambda conn: (lambda t: t is not None and block_with(self.kb, conn, t, text, self.run))(self._mine(conn)))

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


def finish(kb, connect, task_id, run_id, code, kontext, auszug=None):
    """After the worker: a card left running is blocked with its reason, then the gauge goes into
    the ended run (Hermes' block, like complete, replaces the run's metadata). On a card of the model
    test, auszug(session id) sums up the worker's session for it (`sitzung_auszug`, sitzung.py): the
    session is arbeiter's, and dev reads only this. True when it blocked."""
    conn = connect()
    try:
        task = kb.get_task(conn, task_id)
        blocked = False
        if task is not None and task.status == "running" and (not run_id or task.current_run_id == int(run_id)):
            blocked = block_with(kb, conn, task, ending(code), run_id)
        if not run_id:
            return blocked
        neu = {"kontext": kontext} if kontext else {}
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


def auszug_lesen(env, sid):
    """the session's summary for the model test; {"unbekannt": why} on any failure, never an exception"""
    try:
        return sitzung_modul(env).auszug(state_db(env), sid)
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


def main(argv, env=os.environ):
    env = load_env(env.get("BRETT_ENV") or "/run/arbeiter/brett.env", env)
    task_id = env.get("HERMES_KANBAN_TASK")
    if not task_id:
        os.execv(sys.executable, hermes_argv() + argv)
    from hermes_cli import kanban_db as kb
    from hermes_cli.kanban_db_connect import connect
    from hermes_cli.kanban_db_dispatch import heartbeat_worker
    signal.signal(signal.SIGTERM, lambda _s, _f: sys.exit(143))   # stopped while it waits: the lease goes back
    lease = Lease(env.get("MODEL_LEASE", "").strip(), env.get("MODEL_KEY", "").strip())
    run_id = env.get("HERMES_KANBAN_RUN_ID")
    karte = Karte(kb, connect, task_id, run_id, env.get("BRETT_PRESET") or LANE_PRESET, heartbeat_worker)
    models_url = (env.get("MODEL_URL") or "").rstrip("/") + "/models"
    try:
        model = bekommen(lease, karte, lambda: catalogue(models_url))
    except BaseException:
        lease.give_back()
        raise
    if model is None:   # the card moved on while it waited, or it asks which model; no worker this run
        lease.give_back()
        return 0
    fd, datei = tempfile.mkstemp(prefix="kontext-", suffix=".json")
    os.close(fd)
    code = 1
    frame = rahmen(env)
    test = karte.modelltest()
    if test:
        frame = ohne_web(frame)
    # what the worker had, for the model test's record: the search only with SearXNG and a frame that allows it
    web = bool(env.get("SUCHE_URL")) and json.loads(frame).get("web") is True if test else None
    try:
        profil(dict(env, BRETT_RAHMEN=frame) if frame else env)
        web_an = web_im_rahmen(frame)
        code = run_worker(hermes_argv() + with_model(argv, model), worker_env(env, datei, karte.probe(), web_an), karte.noch)
    finally:
        if frame:   # the next card gets the lane as it is
            profil(env)
        lease.give_back()
        try:
            with open(datei) as f:
                kontext = json.load(f)
        except (OSError, ValueError):
            kontext = None
        os.unlink(datei)
        finish(kb, connect, task_id, run_id, code, kontext, lambda sid: dict(auszug_lesen(env, sid), web=web))
    return code


if __name__ == "__main__":
    os.umask(0o002)   # the board's files stay the group's (werkstatt-brett)
    sys.exit(main(sys.argv[1:]))

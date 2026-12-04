#!/opt/hermes/src/.venv/bin/python
"""werkstatt-brett-arbeiter (ADR 0038): how the Werkstatt's dispatcher starts a worker.

werkstatt-brett sets HERMES_BIN to this file, so Hermes' dispatcher runs
`<this> -p qwen --cli … chat -q "work kanban task <id>"` (kanban_db_dispatch
_worker_argv) instead of hermes itself. Anything without HERMES_KANBAN_TASK
passes straight to hermes. For a worker it adds the three things stock Hermes
does not do here:

1. **The GPU.** The lane works on Qwen 4 (BRETT_PRESET, qwen4-35b-a3b),
   which the household window does not allow: it takes the box's GPU
   lease (MODEL_LEASE, laib ADR 0011) as the holder `werkstatt`, renews it
   while the worker runs and gives it back at the end, as the autoloop
   does. When the card is someone else's (409), or held by the Werkstatt's
   autoloop for another preset, or not ready within LEASE_WAIT_S, the
   worker runs on the household preset (the first of the proxy's
   /v1/models) and the card says so in one German comment.
2. **The end of a run.** Every run ends with complete, a question (block)
   or comment + block. A worker that exited without one of them leaves its
   card running; this blocks it, with a comment saying what happened and
   what to do next.
3. **The context gauge.** laib-kontext (brett_kontext.py) writes the
   run's `kontext` while it runs; Hermes' complete and block replace the
   run's metadata, so the last value is written into the ended run here.

Runs with Hermes' own interpreter (the shebang), so it reads and writes the
board with hermes_cli.kanban_db, never the SQL of its own. The lease talks
plain HTTP (urllib).
"""
import json, os, signal, subprocess, sys, tempfile, threading, time, urllib.error, urllib.request

HOLDER = "werkstatt"               # the service's name, as the autoloop's (laib's lease contract)
LEASE_TTL_S = 3600
LEASE_WAIT_S = 600                 # a model that loads longer: the household preset this run
AUTHOR = "werkstatt"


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


def household(models_url, http=http):
    """The household preset: the first the proxy lists (lease.go catalogue: the household's first)."""
    status, body = http(models_url)
    ids = [str(m.get("id")) for m in (body.get("data") or []) if isinstance(m, dict) and m.get("id")] if status == 200 else []
    return ids[0] if ids else ""


def uhr(epoch):
    return time.strftime("%H:%M", time.localtime(epoch)) if isinstance(epoch, (int, float)) else ""


class Lease:
    """The GPU for one run: take(), then give_back(); renews in between."""

    def __init__(self, url, key, http=http, sleep=time.sleep):
        self.url, self.key, self.http, self.sleep = url, key, http, sleep
        self.held, self.stop = False, threading.Event()

    def take(self, preset):
        """(True, "") when the run has preset; (False, German sentence why not) otherwise."""
        if not self.url:
            return False, "Für die Werkstatt ist kein Zugang zur Grafikkarte eingerichtet"
        status, cur = self.http(self.url)
        if status == 200 and cur.get("holder") == HOLDER and cur.get("state") != "none" and cur.get("model") not in ("", preset):
            # the autoloop (pi) holds the Werkstatt's window for its own preset: a POST would switch its model
            return False, "Die Grafikkarte hält gerade pi in der Werkstatt (Modell %s)" % cur.get("model")
        status, body = self.http(self.url, "POST", self.key, {"model": preset, "ttl_s": LEASE_TTL_S, "holder": HOLDER})
        waited = 0
        while status == 202 and waited < LEASE_WAIT_S:
            pause = body.get("retry_after") if isinstance(body.get("retry_after"), (int, float)) else 30
            self.sleep(pause)
            waited += pause
            status, body = self.http(self.url)
            if status == 200 and body.get("state") == "ready":
                break
            status = 202 if status == 200 else status
        if status == 200 and body.get("state") == "ready":
            self.held = True
            renew = int(body.get("renew_after") or 0)
            if renew > 0:
                threading.Thread(target=self._renew, args=(preset, renew), daemon=True).start()
            return True, ""
        if status == 409:
            wer, bis = body.get("holder") or "jemand anderes", uhr(body.get("expires_at"))
            return False, "Die Grafikkarte ist belegt (%s%s)" % (wer, ", bis " + bis if bis else "")
        if status == 202:
            return False, "Qwen 4 lädt nach %d Minuten noch immer" % (LEASE_WAIT_S // 60)
        return False, "Die Grafikkarte antwortet nicht (%s)" % (status or "keine Verbindung")

    def _renew(self, preset, every):
        while not self.stop.wait(every):
            self.http(self.url, "POST", self.key, {"model": preset, "ttl_s": LEASE_TTL_S, "holder": HOLDER})

    def give_back(self):
        self.stop.set()
        if self.held:
            self.http(self.url, "DELETE", self.key, {"holder": HOLDER})
            self.held = False


def with_model(argv, model):
    """Hermes' worker argv with `-m model` before the subcommand `chat`."""
    if not model or "chat" not in argv:
        return list(argv)
    i = argv.index("chat")
    return list(argv[:i]) + ["-m", model] + list(argv[i:])


def hermes_argv():
    return [sys.executable, "-m", "hermes_cli.main"]


def run_worker(argv, env):
    """The worker as a child (not exec: the lease and the end come after it); SIGTERM goes on to it."""
    child = subprocess.Popen(argv, env=env)
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda s, _f: child.send_signal(s))
    return child.wait()


def ending(code):
    """The comment for a run that ended without complete or block: what happened, the next step."""
    # 75: Hermes gave up on the model (EX_TEMPFAIL: the provider did not answer, its retries spent)
    wie = {0: "ohne Ergebnis", 75: "ohne Ergebnis, weil das Sprachmodell nicht antwortete"}.get(code, "mit Fehler %d" % code)
    return ("Der Lauf ist %s zu Ende gegangen, ohne Abschluss, Frage oder Grund. Nächster Schritt: "
            "schreib eine Antwort oder einen Hinweis auf die Karte, dann läuft sie wieder; "
            "oder gib sie an Claude (Arbeiter wechseln)." % wie)


def finish(kb, connect, task_id, run_id, code, kontext):
    """After the worker: a card left running is blocked with its reason, then the gauge goes into
    the ended run (Hermes' block, like complete, replaces the run's metadata). True when it blocked."""
    conn = connect()
    try:
        task = kb.get_task(conn, task_id)
        blocked = False
        if task is not None and task.status == "running" and (not run_id or task.current_run_id == int(run_id)):
            text = ending(code)
            kb.add_comment(conn, task_id, AUTHOR, text)
            # not the card's last kind: a second block of one kind after an unblock is Hermes' loop (triage)
            kind = None if getattr(task, "block_kind", None) == "capability" else "capability"
            blocked = kb.block_task(conn, task_id, reason=text, kind=kind, expected_run_id=int(run_id) if run_id else None)
        if kontext and run_id:
            with kb.write_txn(conn):
                row = conn.execute("SELECT metadata FROM task_runs WHERE id = ?", (int(run_id),)).fetchone()
                if row is not None:
                    try:
                        meta = json.loads(row["metadata"]) if row["metadata"] else {}
                    except ValueError:
                        meta = {}
                    meta = meta if isinstance(meta, dict) else {}
                    meta["kontext"] = kontext
                    conn.execute("UPDATE task_runs SET metadata = ? WHERE id = ?", (json.dumps(meta, ensure_ascii=False), int(run_id)))
        return blocked
    finally:
        conn.close()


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
    env = load_env(env.get("BRETT_ENV") or "/run/laib/brett.env", env)
    task_id = env.get("HERMES_KANBAN_TASK")
    if not task_id:
        os.execv(sys.executable, hermes_argv() + argv)
    from hermes_cli import kanban_db as kb
    from hermes_cli.kanban_db_connect import connect
    lease = Lease(env.get("MODEL_LEASE", "").strip(), env.get("MODEL_KEY", "").strip())
    preset = env.get("BRETT_PRESET") or "qwen4-35b-a3b"
    ok, why = lease.take(preset)
    model = preset
    if not ok:
        model = household((env.get("MODEL_URL") or "").rstrip("/") + "/models") or ""
        conn = connect()
        try:
            kb.add_comment(conn, task_id, AUTHOR, "%s: Qwen 4 arbeitet diesmal nicht daran, sondern das Hausmodell%s. "
                           "Es ist schwächer; bleibt der Auftrag hängen, gib ihn an Claude." % (why, " (%s)" % model if model else ""))
        finally:
            conn.close()
    fd, datei = tempfile.mkstemp(prefix="kontext-", suffix=".json")
    os.close(fd)
    code = 1
    try:
        code = run_worker(hermes_argv() + with_model(argv, model), dict(env, BRETT_KONTEXT_DATEI=datei))
    finally:
        lease.give_back()
        try:
            with open(datei) as f:
                kontext = json.load(f)
        except (OSError, ValueError):
            kontext = None
        os.unlink(datei)
        finish(kb, connect, task_id, env.get("HERMES_KANBAN_RUN_ID"), code, kontext)
    return code


if __name__ == "__main__":
    os.umask(0o002)   # the board's files stay the group's (werkstatt-brett)
    sys.exit(main(sys.argv[1:]))

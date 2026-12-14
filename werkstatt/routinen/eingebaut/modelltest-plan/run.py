#!/usr/bin/env python3
"""modelltest-plan: the tests the owner queued on the page Modelltest, at night (owner 2026-12-09: „gib mir die
Möglichkeit die Modelle die ich testen möchte auszuwählen. Und zeige mir im Frontend die Tests die ausgeführt werden
sollen“), a Werkstatt routine (ADR 0039 §5).

Every hour from 1 to 5 its run.py looks: is a model test running already (`werkstatt modelltest run` or `plan`), or
does someone hold the GPU (the lease: anything but „none“)? Then it does nothing this hour. Otherwise it starts
`werkstatt modelltest plan --stunden 6` in its own session, its output in the test's folder, and returns at once: a
test takes hours, a routine's script at most twenty minutes. It lays no card; the tests lay their own."""
import fcntl, json, os, re, subprocess, sys, urllib.request
from pathlib import Path

PROG = os.environ.get("WERKSTATT_MODELLTEST") or "/opt/werkstatt/modelltest/modelltest.py"
ABLAGE = Path(os.environ.get("WERKSTATT_MODELLTEST_DIR") or "/workspace/modelltest")
ENV = os.environ.get("WERKSTATT_MODELLTEST_ENV") or "/run/laib/brett.env"
STUNDEN = "6"


def laeuft_schon(ps=None) -> bool:
    """a model test of this Werkstatt is running: its run or its plan, any user's process"""
    zeilen = ps if ps is not None else subprocess.run(["ps", "-eo", "pid=,args="], capture_output=True, text=True).stdout.splitlines()
    eigen = {str(os.getpid()), str(os.getppid())}
    return any(re.search(r"modelltest(\.py)?\s+(run|plan)\b", z) and z.split(None, 1)[0] not in eigen for z in zeilen)


def gesperrt(ordner: Path | None = None) -> bool:
    """another test holds the model test's one lock (modelltest/sperre.py: run, plan and „Jetzt starten“ share it)"""
    pfad = (ordner or ABLAGE) / "laeuft.lock"
    try:
        with open(pfad, "a+") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)   # let go again when the file closes
    except BlockingIOError:
        return True
    except OSError:
        return False
    return False


def lease_url() -> str:
    url = os.environ.get("MODEL_LEASE", "")
    try:
        for z in Path(ENV).read_text().splitlines():
            k, _, v = z.partition("=")
            if k == "MODEL_LEASE" and not url:
                url = v.strip().strip("'\"")
            if k == "MODEL_URL" and not url:
                url = re.sub(r"/v1/?$", "", v.strip().strip("'\"")) + "/api/model-lease"
    except OSError:
        pass
    return url or "http://host.containers.internal:11435/api/model-lease"


def gpu_belegt(oeffnen=urllib.request.urlopen) -> str | None:
    """None while nobody holds the GPU, else who (or why it cannot be said)"""
    try:
        with oeffnen(lease_url(), timeout=10) as r:
            cur = json.loads(r.read() or b"{}")
    except (OSError, ValueError) as e:
        return f"die Grafikkarte antwortet nicht ({type(e).__name__})"
    return None if cur.get("state") == "none" else str(cur.get("holder") or cur.get("alias") or "jemand")


def starten(popen=subprocess.Popen) -> Path:
    log = ABLAGE / "plan.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "a") as out:
        popen([sys.executable, PROG, "plan", "--stunden", STUNDEN], stdin=subprocess.DEVNULL, stdout=out, stderr=out,
              start_new_session=True, close_fds=True)
    return log


def main() -> int:
    if laeuft_schon() or gesperrt():
        print(json.dumps({"karte": "", "notiz": "ein Modelltest läuft schon"}))
    elif (wer := gpu_belegt()) is not None:
        print(json.dumps({"karte": "", "notiz": f"die Grafikkarte hält {wer}"}))
    else:
        print(json.dumps({"karte": "", "notiz": f"Plan gestartet, Ausgabe in {starten()}"}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

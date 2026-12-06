#!/usr/bin/env python3
"""The sandbox every model-written thing runs in while it is scored (werkstatt
modelltest; #1402's open point: „modelltest still runs a worker's answer as dev
to score it“). A worker reads the web, so what it wrote is the web's: its
Python, its SQL, its game page in Chromium never run as dev, who holds
/run/laib (the werkstatt hand, the sessions' tokens, the GitHub login, the keys
of werkstatt messen and automat).

Two halves, one file:

  werkstatt-sandkasten dienen [<socket>]
      the service. The entrypoint starts it as arbeiter (uid 1001, an emptied
      environment, setpriv like the board's gateway), so the uid switch is
      root's, once, and dev never needs a privilege. It listens on a Unix
      socket (/run/sandkasten/sandkasten.sock, arbeiter's 0750 folder: dev is in
      the group arbeiter) and runs each job in its own cell.
  ausfuehren(argv, dateien, zeit, holen=…)
      the client pruefen.py calls. No service: NichtGemessen, and the check
      says „nicht gemessen“ (punkte None). Nothing ever falls back to running
      the answer as dev.

A cell, inside arbeiter's rights: a new user, network, mount and PID
namespace (no network at all, not even loopback; no process outlives the
job), a root of its own on a tmpfs with /usr, /etc and /opt read-only, a
private /dev, a fresh /tmp, the job's folder at /arbeit (the one place it
writes), no /home, /workspace, /run, /auftragsbrett; then every capability
dropped and no_new_privs, an empty environment but what the job names, and a
time limit after which the whole namespace is killed. What it still sees:
/proc (the container's: a new one cannot be mounted under podman's masked
paths), so the environment of another arbeiter process, as a worker itself
would; the image's files.

Protocol: one JSON object per connection each way. In: {argv, dateien
{name: base64}, zeit, holen [names], env {}}; out: {code, stdout, stderr,
zeitlimit, dateien {name: base64}} or {fehler}."""
import base64, json, os, shutil, signal, socket, socketserver, stat, subprocess, sys, tempfile, threading

SOCKET = os.environ.get("WERKSTATT_SANDKASTEN") or "/run/sandkasten/sandkasten.sock"
MAX_EIN = 16 << 20            # a job's request
MAX_AUS = 1 << 20             # stdout, stderr each
MAX_DATEI = 8 << 20           # a file fetched back (the game's screenshot)
LESEN = ("usr", "etc", "opt")  # the image, read-only; bin, lib, lib64, sbin are links into usr
ZUGLEICH = 2                  # jobs at once


class NichtGemessen(Exception):
    """the sandbox could not run the job: the check is not measured, never scored as a zero"""


# --- the client (dev) ---------------------------------------------------------

def _empfangen(s: socket.socket, grenze: int) -> bytes:
    teile, n = [], 0
    while True:
        b = s.recv(65536)
        if not b:
            return b"".join(teile)
        n += len(b)
        if n > grenze:
            raise ValueError("zu groß")
        teile.append(b)


def ausfuehren(argv: list[str], dateien: dict, zeit: int, holen=(), env=None, sock: str | None = None) -> dict:
    """runs argv in a cell with dateien in /arbeit (its working folder); the result, holen's files as bytes"""
    job = {"argv": argv, "zeit": zeit, "holen": list(holen), "env": env or {},
           "dateien": {k: base64.b64encode(v.encode() if isinstance(v, str) else v).decode() for k, v in dateien.items()}}
    pfad = sock or os.environ.get("WERKSTATT_SANDKASTEN") or SOCKET
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(zeit + 60)
            s.connect(pfad)
            s.sendall(json.dumps(job).encode())
            s.shutdown(socket.SHUT_WR)
            out = json.loads(_empfangen(s, 4 * MAX_DATEI))
    except (OSError, ValueError) as e:
        raise NichtGemessen(f"der Sandkasten antwortet nicht ({pfad}: {e})") from None
    if out.get("fehler"):
        raise NichtGemessen("der Sandkasten: " + str(out["fehler"])[:300])
    out["dateien"] = {k: base64.b64decode(v) for k, v in (out.get("dateien") or {}).items()}
    return out


# --- the cell -------------------------------------------------------------------

# Runs as the namespace's root (arbeiter outside), before the job: builds the root, enters it, drops every
# capability, execs the job. Its mounts are in the cell's own mount namespace and die with it.
STUFE2 = r"""
import json, os, subprocess, sys
c = json.loads(sys.argv[1])
w = c["wurzel"]
def m(*a):
    subprocess.run(["mount", *a], check=True, stdin=subprocess.DEVNULL)
m("-t", "tmpfs", "-o", "mode=755,size=16m", "wurzel", w)
for n in sorted(os.listdir("/")):
    if os.path.islink("/" + n) and n in ("bin", "lib", "lib32", "lib64", "libx32", "sbin"):
        os.symlink(os.readlink("/" + n), f"{w}/{n}")
for n in c["lesen"]:
    ziel = w + n
    os.makedirs(ziel, exist_ok=True)
    m("--rbind", n, ziel)
    m("-o", "remount,bind,ro", ziel)
os.makedirs(f"{w}/proc")
m("--rbind", "/proc", f"{w}/proc")
os.makedirs(f"{w}/dev")
m("-t", "tmpfs", "-o", "mode=755,size=64k", "dev", f"{w}/dev")
for d in ("null", "zero", "full", "random", "urandom"):
    open(f"{w}/dev/{d}", "w").close()
    m("--bind", f"/dev/{d}", f"{w}/dev/{d}")
os.makedirs(f"{w}/dev/shm")
m("-t", "tmpfs", "-o", "mode=1777,size=256m", "shm", f"{w}/dev/shm")
for n, z in (("fd", "/proc/self/fd"), ("stdin", "/proc/self/fd/0"), ("stdout", "/proc/self/fd/1"), ("stderr", "/proc/self/fd/2")):
    os.symlink(z, f"{w}/dev/{n}")
os.makedirs(f"{w}/tmp")
m("-t", "tmpfs", "-o", "mode=1777,size=256m", "tmp", f"{w}/tmp")
os.makedirs(f"{w}/arbeit")
m("--bind", c["arbeit"], f"{w}/arbeit")
os.chroot(w)
os.chdir("/arbeit")
os.execve("/usr/bin/setpriv", ["setpriv", "--bounding-set=-all", "--inh-caps=-all", "--ambient-caps=-all", "--no-new-privs",
          "--", *c["argv"]], c["env"])
"""


def _name(n: str) -> str:
    if not n or "/" in n or n in (".", "..") or "\0" in n:
        raise ValueError(f"kein Dateiname: {n!r}")
    return n


def _lesen(ordner: str, name: str) -> bytes | None:
    """a file the job left, not followed through a link, regular, under the limit"""
    try:
        fd = os.open(os.path.join(ordner, _name(name)), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_DATEI:
            return None
        with os.fdopen(fd, "rb", closefd=False) as f:
            return f.read(MAX_DATEI)
    finally:
        os.close(fd)


def lesen_pfade() -> list[str]:
    """the image's read-only part; WERKSTATT_SANDKASTEN_LESEN adds folders (the tests: an interpreter elsewhere)"""
    extra = [p for p in (os.environ.get("WERKSTATT_SANDKASTEN_LESEN") or "").split(":") if p]
    return [f"/{n}" for n in LESEN if os.path.isdir(f"/{n}") and not os.path.islink(f"/{n}")] + \
        [os.path.realpath(p) for p in extra if os.path.isdir(p)]


def zelle(job: dict) -> dict:
    """one job in its own cell, as the user this process runs as"""
    argv, zeit = [str(a) for a in job["argv"]], int(job.get("zeit") or 20)
    env = {str(k): str(v) for k, v in (job.get("env") or {}).items()}
    env.setdefault("PATH", "/usr/local/bin:/usr/bin:/bin")
    env.setdefault("HOME", "/arbeit")
    env.setdefault("LANG", "C.UTF-8")
    basis = tempfile.mkdtemp(prefix="sandkasten-")
    try:
        os.chmod(basis, 0o700)
        arbeit, wurzel = os.path.join(basis, "arbeit"), os.path.join(basis, "wurzel")
        os.mkdir(arbeit, 0o700)
        os.mkdir(wurzel, 0o700)
        for n, b64 in (job.get("dateien") or {}).items():
            with open(os.path.join(arbeit, _name(n)), "xb") as f:
                f.write(base64.b64decode(b64))
        c = {"wurzel": wurzel, "arbeit": arbeit, "lesen": lesen_pfade(), "argv": argv, "env": env}
        cmd = ["unshare", "--user", "--map-root-user", "--net", "--mount", "--pid", "--fork", "--kill-child",
               "--", sys.executable, "-I", "-c", STUFE2, json.dumps(c)]
        p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             start_new_session=True, env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8"})
        zeitlimit = False
        try:
            out, err = p.communicate(timeout=zeit)
        except subprocess.TimeoutExpired:
            zeitlimit = True
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except OSError:
                pass
            out, err = p.communicate()
        holen = {}
        for n in job.get("holen") or []:
            b = _lesen(arbeit, n)
            if b is not None:
                holen[n] = base64.b64encode(b).decode()
        return {"code": p.returncode, "zeitlimit": zeitlimit, "dateien": holen,
                "stdout": out[-MAX_AUS:].decode(errors="replace"), "stderr": err[-MAX_AUS:].decode(errors="replace")}
    finally:
        shutil.rmtree(basis, ignore_errors=True)


# --- the service (arbeiter) -------------------------------------------------------

class _Dienst(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    platz = threading.BoundedSemaphore(ZUGLEICH)


class _Auftrag(socketserver.BaseRequestHandler):
    def handle(self):
        try:
            job = json.loads(_empfangen(self.request, MAX_EIN))
            with self.server.platz:
                antwort = zelle(job)
        except Exception as e:   # every failure is an answer, never a dropped connection
            antwort = {"fehler": f"{type(e).__name__}: {e}"}
        try:
            self.request.sendall(json.dumps(antwort).encode())
        except OSError:
            pass


def dienen(pfad: str = SOCKET, bereit=None) -> None:
    try:
        os.unlink(pfad)
    except FileNotFoundError:
        pass
    alt = os.umask(0o117)   # the socket 0660: arbeiter and its group (dev)
    try:
        srv = _Dienst(pfad, _Auftrag)
    finally:
        os.umask(alt)
    if bereit:
        bereit(srv)
    srv.serve_forever()


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] != "dienen":
        print("werkstatt-sandkasten dienen [<socket>]", file=sys.stderr)
        sys.exit(2)
    dienen(sys.argv[2] if len(sys.argv) > 2 else SOCKET)

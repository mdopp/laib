#!/usr/bin/env python3
"""`laib` inside the Werkstatt: the Laib MCP as a shell command, for
Claude Code and for a human in the container (the analogue of solarisbay's
pi_servicebay.py). The token is read from a 0600 file, never from argv.

  laib                      list the verbs this hand may call
  laib status [args…]       call laib_status with the arguments as one string
  laib propose --set services/x/values.yml:K=V "grund"
  laib read homes /path/x.jpg --out x.jpg   the file's bytes into x.jpg
                            (a picture comes base64; the answer then
                            without content)
  laib write media /path < file     (stdin becomes the content, for every
                                    verb whose schema takes stdin; not with
                                    --yaml, and an open stdin silent for
                                    LAIB_STDIN_WAIT seconds is empty, #1291;
                                    bytes that are not UTF-8, a picture, or
                                    with --base64: sent as base64 with
                                    --encoding base64, up to 8 MiB of bytes)
  laib template lint <dir>  runs here, with the release's laib binary
  laib --headers            the Authorization header as JSON: Claude Code's
                            headersHelper for the laib MCP server (#380)

LAIB_PROBE set (a trial's session, Homes' „Ausprobieren“, laib ADR 0039 §6):
every call, and --headers, carry X-Laib-Probe, so whatever the session
proposes is a Probe that Laib shows and never approves.

Which hand speaks: the first token this user may read (#380, #1402).
A hand's own file wins (LAIB_TOKEN_FILE, as a script or a test gives
it). Then the werkstatt hand's: a Claude session of the
owner in the dev container asks Laib for a claude token for its session
(laib_session <name>, the name from LAIB_SESSION, "shell" outside one),
kept 0600 in the tmpfs until ten minutes before it runs out. Then the
workers' (/run/arbeiter/laib-token, the hand arbeiter: the Auftragsbrett's
lane qwen, which runs as the user arbeiter and cannot open /run/laib, and
the Claude lane's container, which holds no other hand). arbeiter reads
the box and proposes; a verb above that is refused here in German, before
the call.

A card's Inbox card (owner's audit 2026-12-14, point 1): `laib propose` or
`laib repair` run for a card of the Auftragsbrett (HERMES_KANBAN_TASK and
_WORKSPACE, a worker of the lane qwen; WERKSTATT_KARTE and _ORDNER, the
Claude lane) notes the new card's number in the card's folder
(werkstatt-fertig's .vorschlaege.jsonl): the card does not end while it
waits, and werkstatt-wecken gives it back to its lane once it is decided.
"""
import base64, json, os, re, select, sys, urllib.request
from datetime import datetime, timedelta, timezone

# the kernel's envelope.MaxWrite: refused here, before the upload (#1238)
MAX_WRITE = 8 << 20
URL = (os.environ.get("LAIB_MCP_URL") or "http://host.containers.internal:5900/mcp").rstrip("/")
RUN = os.environ.get("LAIB_RUN_DIR") or "/run/laib"   # this container's own tmpfs (#44)
TOKEN_FILE = os.environ.get("LAIB_TOKEN_FILE") or ""   # /run/laib/token was the retired autoloop's pi (ADR 0038 §3)
# the Auftragsbrett's workers' hand (#1402), in a tmpfs of the worker's own
ARBEITER_FILE = os.environ.get("LAIB_ARBEITER_FILE") or "/run/arbeiter/laib-token"
MARGIN = timedelta(minutes=10)
# input a flag carries: with one of these the command's input is given, so
# stdin is not read (#1291: a --yaml call hung on an open stdin)
FLAG_INPUT = ("--yaml",)
# how long an open stdin may stay silent before it counts as empty (#1291):
# a runner leaves it open with no writer; a pipe or file is ready at once
STDIN_WAIT = float(os.environ.get("LAIB_STDIN_WAIT") or 2)
# the kernel binary of the latest release, for what needs no box (#262)
LOCAL_BIN = os.environ.get("LAIB_LOCAL_BIN") or "/opt/werkstatt/laib/laib"

def read(path: str) -> str:
    try:
        return open(path).read().strip()
    except OSError:
        return ""

def session_token() -> str:
    """the claude token of this session, from the cache or freshly asked for"""
    name = "".join(c for c in os.environ.get("LAIB_SESSION", "shell") if c.isalnum() or c in "-_.")[:60].lstrip(".") or "shell"
    cache = os.path.join(RUN, "sessions", name + ".json")
    try:
        got = json.load(open(cache))
        if datetime.fromisoformat(got["expires"]) - MARGIN > datetime.now(timezone.utc):
            return got["token"]
    except (OSError, ValueError, KeyError):
        pass
    res = rpc("tools/call", {"name": "laib_session", "arguments": {"args": name}}, read(RUN + "/werkstatt-token"))
    text = "".join(c.get("text", "") for c in res.get("content", []))
    if res.get("isError"):
        raise SystemExit("laib: no session token: " + text)
    got = json.loads(text)
    os.makedirs(os.path.dirname(cache), mode=0o700, exist_ok=True)
    fd = os.open(cache + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump({"token": got["token"], "expires": got["expires"]}, f)
    os.replace(cache + ".tmp", cache)
    return got["token"]

HAND = ""   # "arbeiter" once token() took the workers' token

def token() -> str:
    """the first token this user may read (#1402): a file another user owns is not readable, and
    then the next one speaks; never the werkstatt hand's for a user who cannot open it"""
    global HAND
    if TOKEN_FILE and (own := read(TOKEN_FILE)):
        return own
    if read(RUN + "/werkstatt-token"):
        return session_token()
    if arbeiter := read(ARBEITER_FILE):
        HAND = "arbeiter"
        return arbeiter
    return os.environ.get("LAIB_TOKEN", "")

def refused(verb: str) -> str:
    """the workers' refusal of a verb above reading and proposing, in German (#1402)"""
    return (f"laib: „{verb}“ darf ein Arbeiter vom Auftragsbrett nicht. Er liest die Box und schlägt vor, "
            "mehr nicht (Hand arbeiter, Besitzer 2026-12-06): was die Box ändern soll, geht als "
            "laib propose „<Grund>“ … in die Inbox, und der Besitzer gibt es frei. Was du lesen darfst: laib\n")

def headers(bearer: str) -> dict:
    """Authorization, and X-Laib-Probe in a trial's session (laib ADR 0039 §6)"""
    h = {"Authorization": "Bearer " + bearer}
    if os.environ.get("LAIB_PROBE"):
        h["X-Laib-Probe"] = "1"
    return h

_id = 0
def rpc(method: str, params: dict, bearer: str | None = None):
    global _id
    _id += 1
    body = json.dumps({"jsonrpc": "2.0", "id": _id, "method": method, "params": params}).encode()
    req = urllib.request.Request(URL, data=body, headers={"Content-Type": "application/json", **headers(token() if bearer is None else bearer)})
    with urllib.request.urlopen(req, timeout=900) as r:
        env = json.load(r)
    if env.get("error"):
        raise SystemExit(f"laib: {env['error'].get('message')}")
    return env["result"]

def piped() -> bytes:
    """stdin's bytes when it is not a TTY and has data (or its end) within
    STDIN_WAIT; never blocks on an open stdin nobody writes to (#1291)"""
    if sys.stdin is None or sys.stdin.isatty():
        return b""
    try:
        ready, _, _ = select.select([sys.stdin], [], [], STDIN_WAIT)
    except (OSError, ValueError):
        return b""
    return sys.stdin.buffer.read() if ready else b""

def main(argv: list[str]) -> int:
    if argv == ["--headers"]:
        print(json.dumps(headers(token())))
        return 0
    if argv[:2] == ["template", "lint"]:
        # the contract check is pure and runs here, on the Werkstatt's own
        # files: over MCP the box would look for this path on its disk (#262)
        os.execv(LOCAL_BIN, [LOCAL_BIN, *argv])
    rpc("initialize", {})
    if not argv:
        for t in rpc("tools/list", {})["tools"]:
            print(f"{t['name'][5:]:<10} {t['description']}")
        return 0
    verb, rest = argv[0], argv[1:]
    if HAND == "arbeiter" and "laib_" + verb not in {t["name"] for t in rpc("tools/list", {})["tools"]}:
        # the kernel refuses it too (in English): said here in the worker's words, nothing is called
        sys.stderr.write(refused(verb))
        return 3
    out = None
    if verb == "read" and "--out" in rest:   # the file read is saved here, not printed (a picture's bytes)
        i = rest.index("--out")
        out, rest = (rest[i + 1:i + 2] or [""])[0], rest[:i] + rest[i + 2:]
        if not out:
            raise SystemExit("laib: --out braucht eine Datei")
    b64 = "--base64" in rest   # stdin's bytes go as base64 even when they are UTF-8
    rest = [a for a in rest if a != "--base64"]
    args = {"args": argstring(rest)}
    if verb == "propose" and "--patch" in rest:
        args["patch"] = piped().decode()
    elif sys.stdin is not None and not sys.stdin.isatty() and not any(a.split("=")[0] in FLAG_INPUT for a in rest):
        # every verb whose schema takes stdin gets ours: calendar
        # subscribe's address, write's content (#617)
        tools = {t["name"]: t for t in rpc("tools/list", {}).get("tools", [])}
        if "stdin" in tools.get("laib_" + verb, {}).get("inputSchema", {}).get("properties", {}):
            if data := piped():
                if len(data) > MAX_WRITE:
                    raise SystemExit(f"laib: zu groß: {len(data)} Bytes, laib {verb} nimmt höchstens {MAX_WRITE >> 20} MiB (#1238)")
                args["stdin"] = stdin_text(data, b64, args, rest)
    res = rpc("tools/call", {"name": "laib_" + verb, "arguments": args})
    text = "".join(c.get("text", "") for c in res.get("content", []))
    if out and not res.get("isError"):
        text = speichern(text, out)
    sys.stdout.write(text)
    if not res.get("isError"):
        merken(verb, text)
    return 3 if res.get("isError") else 0

def stdin_text(data: bytes, b64: bool, args: dict, rest: list[str]) -> str:
    """stdin as the call's string: UTF-8 as it is; bytes that are not (a
    picture), or with --base64, as base64 with --encoding base64, the shape
    laib read answers a picture in (2026-12-21: „Laib lernt Bilder“)"""
    if not b64:
        try:
            return data.decode()
        except UnicodeDecodeError:
            pass
    args["args"] = argstring([*rest, "--encoding", "base64"])
    return base64.b64encode(data).decode()

def speichern(text: str, out: str) -> str:
    """laib read's answer into the file out (base64 decoded, else the text); what is left of the answer, without content"""
    got = json.loads(text)
    if "content" not in got:
        raise SystemExit("laib: " + got.get("path", "") + " ist ein Ordner, --out speichert nur eine Datei")
    data = got.pop("content")
    with open(out, "wb") as f:
        f.write(base64.b64decode(data) if got.get("encoding") == "base64" else data.encode())
    got["out"] = out
    return json.dumps(got, ensure_ascii=False, indent=2) + "\n"

FERTIG = os.environ.get("LAIB_FERTIG_MODUL") or "/opt/werkstatt/fertig.py"


def karten_ordner(env=os.environ) -> str:
    """the folder of the Auftragsbrett's card this call runs for, "" outside one"""
    if env.get("HERMES_KANBAN_TASK") and env.get("HERMES_KANBAN_WORKSPACE"):
        return env["HERMES_KANBAN_WORKSPACE"]
    if env.get("WERKSTATT_KARTE") and env.get("WERKSTATT_KARTE_ORDNER"):
        return env["WERKSTATT_KARTE_ORDNER"]
    return ""


def nummer(text: str) -> int:
    """the new Inbox card's number in laib_propose's or laib_repair's answer (its JSON, else „#N“); 0: none"""
    try:
        got = json.loads(text)
        if isinstance(got, dict) and isinstance(got.get("id"), int):
            return got["id"]
    except ValueError:
        pass
    m = re.search(r"(?:Vorschlag|Karte|proposal|card)\s+#(\d+)", text or "", re.I)
    return int(m.group(1)) if m else 0


def merken(verb: str, text: str, env=os.environ, modul: str = FERTIG) -> None:
    """the card's Inbox card into its folder (werkstatt-fertig's merken); never fails the call"""
    ws = karten_ordner(env)
    if verb not in ("propose", "repair") or not ws or env.get("LAIB_PROBE"):
        return
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("werkstatt_fertig", modul)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        if n := nummer(text):
            mod.merken(ws, n, verb)
    except Exception:   # noqa: BLE001 — a note the card misses is not worth a failed proposal
        pass


def argstring(rest):
    """argv as laib_<verb>'s args: a word with a blank in quotes, a quote inside as \\" (a JSON value, laib ADR 0041)"""
    return " ".join('"%s"' % a.replace('"', '\\"') if " " in a or '"' in a else a for a in rest)

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

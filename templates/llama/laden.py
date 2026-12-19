"""llama's weights, run by post-deploy and by llama-laden.service: fetch
every preset's weights idempotently. presets.ini is pre-start's: the
router reads it when it starts (#512). A download is streamed to a .part
file and renamed only when it has every byte the hub announced, so a half
file is never mistaken for a model; a .part left behind is resumed where it
stopped. Stalls abort after LLAMA_DOWNLOAD_STALL_SECONDS without progress.
A file may sit in a folder of its repo (`UD-IQ2_XXS/…`) and keeps it under
models/; a split file names its first shard (`…-00001-of-00002.gguf`), and
every shard is fetched next to it, where llama-server finds them. A
projector may be saved under another name (`mmprojAs`): repos name theirs
alike (`mmproj-F16.gguf`), and a file already there is not fetched again, so
a second model's projector of the same name would silently be the first's.

A hook has ten minutes (internal/apply runHook), and a large preset does not
come in that time (Qwen 4's 32 GB at the box's ~12 MB/s: 45 minutes; #733
and #734 were killed at ten and rolled back). So the hook stops after
LLAMA_DOWNLOAD_BUDGET_SECONDS and leaves the rest to llama-laden.service
(its timer, every 30 minutes, without a budget), which runs this file in
llama's own image. Out of time is red only for what the house needs now:
the household preset and the embedding model; another preset waits, and the router fails
to load it, rather than load half of it, until its last file is renamed."""
import fcntl, json, os, re, sys, time, urllib.request

DATA = os.environ["LAIB_DATA_DIR"]
MODELS = os.path.join(DATA, "llama", "models")
LEASE = os.path.join(DATA, "llama", "lease")
STALL = int(os.environ.get("LLAMA_DOWNLOAD_STALL_SECONDS", "600"))
BUDGET = int(os.environ.get("LLAMA_DOWNLOAD_BUDGET_SECONDS", "480"))  # 0: no budget (llama-laden.service)
HF = os.environ.get("HF_ENDPOINT", "https://huggingface.co").rstrip("/")  # the hub's own variable; the tests point it at a fake
here = os.path.dirname(os.path.abspath(__file__))
# llama-laden.service feeds this file on stdin and names pre-start's copy of presets.json
presets = json.load(open(os.environ.get("LLAMA_PRESETS") or os.path.join(here, "presets.json")))
os.makedirs(MODELS, exist_ok=True); os.makedirs(LEASE, exist_ok=True)
deadline = time.time() + BUDGET if BUDGET > 0 else None


class OutOfTime(Exception):
    pass


def shards(name):
    """A split GGUF's every shard, from its first; any other file is itself."""
    m = re.search(r"-00001-of-(\d{5})\.gguf$", name)
    if not m:
        return [name]
    return [f"{name[:m.start()]}-{i:05d}-of-{m.group(1)}.gguf" for i in range(1, int(m.group(1)) + 1)]

def fetch(repo, name, local=None):
    """True: every shard is complete; False: one failed; OutOfTime: the budget ran out.
    local: the file's name under models/ when it differs from the repo's (one file, no shards)"""
    if local and local != name:
        return fetch_one(repo, name, local)
    return all([fetch_one(repo, n) for n in shards(name)])

def fetch_one(repo, name, local=None):
    dst = os.path.join(MODELS, local or name)
    if os.path.exists(dst):
        return True
    if deadline and time.time() >= deadline:
        raise OutOfTime(name)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    url = f"{HF}/{repo}/resolve/main/{name}?download=true"
    part = dst + ".part"
    have = os.path.getsize(part) if os.path.exists(part) else 0
    print(f"download {name} from {repo}" + (f" as {local}" if local else "") + (f", from byte {have}" if have else ""))
    try:
        req = urllib.request.Request(url, headers={"Range": f"bytes={have}-"} if have else {})
        with urllib.request.urlopen(req, timeout=60) as r:
            if have and r.status != 206:
                have = 0  # the server sends the whole file: start over
            size = r.headers.get("Content-Range", "").rpartition("/")[2] if r.status == 206 else r.headers.get("Content-Length")
            want = int(size) if size and size.isdigit() else None
            with open(part, "ab" if have else "wb") as f:
                last, got = time.time(), have
                while True:
                    if deadline and time.time() >= deadline:
                        raise OutOfTime(name)
                    chunk = r.read(1 << 20)
                    if not chunk:
                        break
                    f.write(chunk); got += len(chunk)
                    if time.time() - last > STALL:
                        raise TimeoutError("stalled")
                    last = time.time()
        if want is not None and got != want:
            raise IOError(f"incomplete: {got} of {want} bytes")  # kept: the next run resumes
        os.rename(part, dst)
        return True
    except OutOfTime:
        print(f"{name}: {os.path.getsize(part) / 1e9:.1f} GB so far, the rest comes with llama-laden.service")
        raise
    except Exception as e:  # noqa: BLE001
        print(f"download failed for {name}: {e}", file=sys.stderr)
        try:
            if os.path.getsize(part) == 0:
                os.remove(part)
        except OSError: pass
        return False

def lock():
    """One fetch at a time: the hook and llama-laden.service never write the same .part."""
    f = open(os.path.join(MODELS, ".laden.lock"), "w")
    while True:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return f
        except BlockingIOError:
            if deadline and time.time() >= deadline:
                return None
            time.sleep(5)

held = lock()
needed = {presets.get("household")}  # out of time is red only for these and the embedding model
ok, waiting = True, []
jobs = []
for p in presets["presets"]:
    files = [(p["repo"], p["file"], None)]
    if p.get("draft"):
        files.append((p.get("draftRepo", p["repo"]), p["draft"], None))
    if p.get("mmproj"):
        files.append((p["repo"], p["mmproj"], p.get("mmprojAs")))
    jobs.append((p["alias"], p["alias"] in needed, files))
# llama-embed's model (EMBED_REPO/EMBED_FILE): fetched like the presets' weights, so a changed
# embedding model arrives with its apply instead of by hand
if os.environ.get("EMBED_REPO") and os.environ.get("EMBED_FILE"):
    jobs.append(("embed", True, [(os.environ["EMBED_REPO"], os.environ["EMBED_FILE"], None)]))
jobs.sort(key=lambda j: not j[1])  # what the house needs first
for alias, need, files in jobs:
    for repo, name, local in files:
        try:
            ok = fetch(repo, name, local) and ok  # without the lock the budget is spent: a missing file is OutOfTime
        except OutOfTime:
            waiting.append(alias)
            ok = ok and not need
            break
if held is None:
    print("another download holds models/.laden.lock (llama-laden.service): it goes on there")
if waiting:
    print(f"still downloading, in llama-laden.service: {', '.join(waiting)}")
print(f"weights for {len(presets['presets'])} presets complete: {ok and not waiting}")
sys.exit(0 if ok else 1)

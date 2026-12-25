"""The house's radio stations in Music Assistant (#646): the share's radio/*.m3u and
radio/*.strm, each added once through its builtin provider (builtin/add_radio) and made
a favourite; one that left the folder leaves Music Assistant too. post-deploy runs this,
and music-assistant-sender.timer every five minutes, because the family adds stations in
Homes and takes them out there (owner 2026-12-25).

Which ones it added is kept in laib-sender.json: only those are ever removed, and one the
family removed in Music Assistant itself stays removed. A stream Music Assistant cannot
open is named and tried again. Says only what it changed. The stdlib only.

Environment: MA_URL, MA_TOKEN, RADIO, STATUS_DIR."""
import glob, json, os, re, sys, urllib.request

MA, TOKEN, RADIO = os.environ.get("MA_URL", "http://127.0.0.1:8095").rstrip("/"), os.environ.get("MA_TOKEN", ""), os.environ["RADIO"]
KEEP = os.path.join(os.environ["STATUS_DIR"], "laib-sender.json")


def cmd(command, **args):
    req = urllib.request.Request(MA + "/api", data=json.dumps({"message_id": "laib-sender", "command": command, "args": args}).encode(),
                                 headers={"Authorization": "Bearer " + TOKEN, "Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read() or b"null")


def stations():
    """{url: (name, logo)} from radio/*.m3u (#EXTINF names and tvg-logo) and radio/*.strm (the file's name)"""
    out = {}
    for f in sorted(glob.glob(os.path.join(RADIO, "*.m3u")) + glob.glob(os.path.join(RADIO, "*.m3u8"))):
        name = logo = None
        for line in open(f, encoding="utf-8-sig", errors="replace"):
            line = line.strip()
            if line.startswith("#EXTINF:"):
                attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', line))
                rest = re.sub(r'[\w-]+="[^"]*"', "", line[len("#EXTINF:"):])
                name, logo = (rest.split(",", 1)[1].strip() if "," in rest else None), attrs.get("tvg-logo")
            elif line.startswith(("http://", "https://")):
                out.setdefault(line, (name or line, logo))
                name = logo = None
    for f in sorted(glob.glob(os.path.join(RADIO, "*.strm"))):
        url = next((l.strip() for l in open(f, encoding="utf-8-sig", errors="replace") if l.strip()), "")
        if url.startswith(("http://", "https://")):
            out.setdefault(url, (os.path.splitext(os.path.basename(f))[0], None))
    return out


def main():
    if not TOKEN or not os.path.isdir(RADIO):
        return
    want = stations()
    try:
        with open(KEEP) as f:
            done = json.load(f)
    except (OSError, ValueError):
        done = []
    if set(want) == set(done):
        return
    have = cmd("music/radios/library_items", limit=1000) or []
    by_url = {m.get("item_id"): r for r in have for m in r.get("provider_mappings") or []}
    by_name = {(r.get("name") or "").casefold(): r for r in have}
    added, gone, refused = [], [], []
    for url in [u for u in done if u not in want]:
        if r := by_url.get(url):
            cmd("music/library/remove_item", media_type="radio", library_item_id=r["item_id"])
            gone.append(r.get("name") or url)
            by_name.pop((r.get("name") or "").casefold(), None)
        done.remove(url)
    for url, (name, logo) in want.items():
        if url in done:
            continue   # there, or removed in Music Assistant by the family: stays removed
        r = by_url.get(url) or by_name.get(name.casefold())
        try:
            if not r:
                r = cmd("builtin/add_radio", url=url, name=name, **({"image_url": logo} if logo else {}))
                added.append(name)
            if not r.get("favorite"):
                cmd("music/favorites/add_item", item=r["uri"])
        except OSError as e:
            refused.append(f"{name} ({str(e)[:80]})")
            continue
        done.append(url)
    if refused and not added and not gone and os.path.exists(KEEP):
        return   # said once, tried again quietly
    os.makedirs(os.path.dirname(KEEP), exist_ok=True)
    with open(KEEP + ".tmp", "w") as f:
        json.dump(done, f)
    os.replace(KEEP + ".tmp", KEEP)
    for what, names in (("neu", added), ("weg", gone), ("Music Assistant konnte nicht öffnen", refused)):
        if names:
            print(f"Sender: {what}: {', '.join(names)}")
    print(f"Sender: {len(done)} von {len(want)} in Music Assistant")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError) as e:
        sys.exit(f"Sender: Music Assistant: {type(e).__name__}: {e}")

#!/usr/bin/env python3
"""rundgang: every page of the app and of Laib on one card, a Werkstatt routine.

The fixed part of the routine (ADR 0039 §5, its time in SKILL.md; owner
2026-12-28: „Wie stellen wir sicher dass so etwas regelmäßig passiert und
zwar in dieser Qualität?“): take the pictures the app's last build of main
drew (bilder.zip of its pre-release, invented data), and Laib's sample pages,
lay them out as sheets and hang them on one card for the Claude lane. The
model looks, by the skill rundgang. Nothing changed in the app since the last
walk: a note, no card. It reads GitHub only and changes nothing.
"""
import html, io, json, os, re, subprocess, sys, tempfile, urllib.request, zipfile
from datetime import datetime, timezone
from pathlib import Path

HIER = Path(__file__).resolve().parent
STATE = Path(os.environ.get("RUNDGANG_STATE") or Path.home() / ".local/state/werkstatt/rundgang.json")
HERMES = os.environ.get("BRETT_HERMES") or "/usr/local/bin/hermes"
BRETT = os.environ.get("HERMES_KANBAN_HOME") or "/auftragsbrett"
RELEASES = "https://api.github.com/repos/mdopp/homes-android/releases?per_page=10"
LAIB = "https://raw.githubusercontent.com/mdopp/laib/main/internal/pages/testdata/"
LAIB_SEITEN = ("status", "inbox")
JE_BOGEN, MAX_ZIP = 8, 200 << 20


def holen(url: str) -> bytes:
    if not url.startswith(("https://api.github.com/repos/mdopp/", "https://github.com/mdopp/", "https://raw.githubusercontent.com/mdopp/")):
        raise ValueError(f"nicht erlaubt: {url}")
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "werkstatt"}), timeout=120) as r:
        b = r.read(MAX_ZIP + 1)
    if len(b) > MAX_ZIP:
        raise ValueError(f"zu groß: {url}")
    return b


def letzte(holen=holen) -> tuple[str, str]:
    """the newest build with pictures: its version and their address"""
    for r in json.loads(holen(RELEASES)):
        for a in r.get("assets", []):
            if a["name"] == "bilder.zip":
                return r["tag_name"], a["browser_download_url"]
    raise RuntimeError("keine App-Version mit bilder.zip gefunden")


def auspacken(b: bytes, wohin: Path) -> list[str]:
    """the pictures by name; only plain names, so nothing lands elsewhere"""
    out = []
    with zipfile.ZipFile(io.BytesIO(b)) as z:
        for i in z.infolist():
            n = Path(i.filename).name
            if re.fullmatch(r"[\w.-]+\.png", n) and i.file_size < 20 << 20:
                (wohin / n).write_bytes(z.read(i))
                out.append(n)
    return sorted(set(out))


def bogen(namen: list[str]) -> str:
    """one sheet: the pictures side by side, the name below each"""
    zellen = "".join(f'<figure><img src="{html.escape(n)}"><figcaption>{html.escape(n[:-4])}</figcaption></figure>' for n in namen)
    return ("<!doctype html><meta charset=utf-8><style>body{margin:0;padding:16px;background:#777;display:grid;grid-template-columns:repeat(4,1fr);gap:16px}"
            "figure{margin:0}img{width:100%;max-height:1000px;object-fit:contain;object-position:top;display:block;background:#444}"
            "figcaption{font:bold 20px sans-serif;color:#fff;padding:4px 0}</style>" + zellen)


def malen(seite: Path, bild: Path, *groesse, run=subprocess.run) -> None:
    p = run(["laib-app", "look", str(seite), *groesse, "--out", str(bild)], capture_output=True, text=True, timeout=180)
    if not bild.is_file():
        raise RuntimeError(f"{bild.name}: " + (p.stderr or p.stdout).strip()[-300:])


def bilder(ordner: Path, zip_url: str, holen=holen, malen=malen) -> tuple[list[Path], int]:
    """every sheet and Laib page as a picture, and how many pages of the app they show"""
    namen = auspacken(holen(zip_url), ordner)
    if not namen:
        raise RuntimeError("bilder.zip enthält kein Bild")
    out = []
    for i in range(0, len(namen), JE_BOGEN):
        s = ordner / f"bogen-{i // JE_BOGEN + 1:02d}.html"
        s.write_text(bogen(namen[i:i + JE_BOGEN]))
        malen(s, s.with_suffix(".png"), "--size", "2000x2100", "--full")
        out.append(s.with_suffix(".png"))
    for n in LAIB_SEITEN:
        s = ordner / f"laib-{n}.html"
        s.write_bytes(holen(LAIB + n + ".html"))
        malen(s, s.with_suffix(".png"), "--phone")
        out.append(s.with_suffix(".png"))
    return out, len(namen)


def hermes(*args, run=subprocess.run):
    p = run([HERMES, "kanban", "--board", "haus", *args], capture_output=True, text=True, env=dict(os.environ, HERMES_KANBAN_HOME=BRETT), timeout=120)
    if p.returncode != 0:
        raise RuntimeError("hermes kanban %s: %s" % (args[0], (p.stderr or p.stdout).strip()[-300:]))
    return p.stdout


def notiz(text: str, run=subprocess.run) -> None:
    p = run(["laib", "note", "--kind", "watch", text], capture_output=True, text=True, timeout=120)
    if p.returncode != 0:
        raise RuntimeError("laib note: " + (p.stderr or p.stdout).strip()[-300:])


def durchgang(jetzt=None, holen=holen, malen=malen, hermes=hermes, notiz=notiz) -> dict:
    monat = (jetzt or datetime.now(timezone.utc)).strftime("%m/%Y")
    try:
        alt = json.loads(STATE.read_text()).get("version", "")
    except (OSError, ValueError):
        alt = ""
    version, url = letzte(holen)
    if version == alt:
        notiz(f"Rundgang {monat}: die App hat sich seit dem letzten Rundgang nicht geändert ({version}).")
        return {"karte": "", "version": version}
    with tempfile.TemporaryDirectory() as d:
        blaetter, seiten = bilder(Path(d), url, holen, malen)
        text = (HIER / "SKILL.md").read_text().split("\n---\n", 1)[1].strip()
        text += f"\n\nDiesmal: {seiten} Seiten der App, Version {version}" + (f"; der letzte Rundgang sah {alt}." if alt else "; es ist der erste Rundgang.")
        task = json.loads(hermes("create", f"Rundgang {monat}", "--body", text, "--assignee", os.environ.get("ROUTINE_LANE") or "claude",
                                 "--idempotency-key", os.environ.get("ROUTINE_KEY") or f"rundgang:{monat}", "--created-by", "werkstatt", "--json"))
        da = {a.get("filename") for a in json.loads(hermes("attachments", task["id"], "--json") or "[]")}
        for b in blaetter:
            if b.name not in da:
                hermes("attach", task["id"], str(b), "--author", "werkstatt")
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_name(STATE.name + ".tmp")
    tmp.write_text(json.dumps({"version": version}))
    os.replace(tmp, STATE)
    return {"karte": task["id"], "version": version, "seiten": seiten}


def main() -> int:
    try:
        print(json.dumps(durchgang(), ensure_ascii=False))
    except (RuntimeError, OSError, ValueError, zipfile.BadZipFile, subprocess.SubprocessError) as e:
        print(f"rundgang: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

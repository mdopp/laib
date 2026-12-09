"""The model test's results to their page, the app `modelltest` of mdopp/laib-apps (owner 2026-12-08: „das gehört
nicht in Laib“; DATA.md „modelltest“): each run, whole as it is stored in laeufe/, after every task and at its end
(POST /api/lauf), and what runs now (POST /api/fortschritt), to the app's own port with its key, never through
Caddy. The address and the key are the Werkstatt's (WERKSTATT_MODELLTEST_URL and _TOKEN in /run/laib/dienste.json,
from the template's MODELLTEST_KEY); without them nothing is sent and nothing is kept.

Sending never fails a run: a run the app did not take is kept in senden/ (the newest copy of each run, one file)
and goes first with the next send; `werkstatt modelltest senden` sends every stored run again (the backfill)."""
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

DIENSTE = "/run/laib/dienste.json"     # the entrypoint's, dev's only (0600); WERKSTATT_DIENSTE names another
ZEIT_S = 10


def ziel() -> tuple[str, str] | None:
    """(url, key) of the page, or None when this Werkstatt has none"""
    url = os.environ.get("WERKSTATT_MODELLTEST_URL", "")
    key = os.environ.get("WERKSTATT_MODELLTEST_TOKEN", "")
    if not (url and key):
        try:
            with open(os.environ.get("WERKSTATT_DIENSTE") or DIENSTE) as f:
                d = json.load(f).get("modelltest") or {}
            url, key = url or d.get("url", ""), key or d.get("token", "")
        except (OSError, ValueError, AttributeError):
            pass
    return (url.rstrip("/"), key) if url and key else None


def post(z: tuple[str, str], pfad: str, body: dict) -> str | None:
    """None when the app took it, else why not (for the queue's log line)"""
    req = urllib.request.Request(z[0] + pfad, data=json.dumps(body, ensure_ascii=False).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + z[1]})
    try:
        with urllib.request.urlopen(req, timeout=ZEIT_S) as r:
            return None if 200 <= r.status < 300 else f"Antwort {r.status}"
    except urllib.error.HTTPError as e:
        return f"Antwort {e.code}"
    except (OSError, ValueError) as e:
        return str(e)[:200]


def schlange(ablage: Path) -> Path:
    return ablage / "senden"


def lauf(erg: dict, ablage: Path) -> str | None:
    """one run to the page; what waits in the queue goes first. Never raises: the reason when it did not go"""
    try:
        z = ziel()
        if z is None:
            return "keine Seite eingerichtet"
        q = schlange(ablage)
        for p in sorted(q.glob("*.json")) if q.is_dir() else []:
            if p.stem == erg.get("id"):
                continue          # the newer copy goes below
            try:
                alt = json.loads(p.read_text())
            except (OSError, ValueError):
                p.unlink(missing_ok=True)
                continue
            if post(z, "/api/lauf", alt) is not None:
                break             # the app is still away: keep the order, try the new one anyway
            p.unlink(missing_ok=True)
        grund = post(z, "/api/lauf", erg)
        datei = q / f"{erg.get('id')}.json"
        if grund is None:
            datei.unlink(missing_ok=True)
            return None
        q.mkdir(parents=True, exist_ok=True)
        tmp = datei.with_suffix(".tmp")
        tmp.write_text(json.dumps(erg, ensure_ascii=False))
        tmp.replace(datei)
        return grund
    except Exception as e:   # noqa: BLE001 — the page is a view; a run never fails for it
        return str(e)[:200]


def fortschritt(stand: dict) -> str | None:
    """what runs now; not queued (the next one replaces it). Never raises"""
    try:
        z = ziel()
        return "keine Seite eingerichtet" if z is None else post(z, "/api/fortschritt", stand)
    except Exception as e:   # noqa: BLE001
        return str(e)[:200]


def alle(laeufe_ordner: Path, say=print, vorher=lambda erg: erg) -> int:
    """the backfill: every stored run, read only (vorher: what goes with it, the task catalogue); returns how many the
    app did not take"""
    z = ziel()
    if z is None:
        say("Keine Seite eingerichtet (WERKSTATT_MODELLTEST_URL und der Schlüssel fehlen): nichts gesendet.")
        return 1
    fehlt = 0
    for p in sorted(laeufe_ordner.glob("*.json")):
        try:
            erg = json.loads(p.read_text())
        except (OSError, ValueError) as e:
            say(f"{p.name}: nicht lesbar ({e}), übersprungen.")
            fehlt += 1
            continue
        if (grund := post(z, "/api/lauf", vorher(erg))) is not None:
            say(f"{p.name}: nicht angenommen ({grund}).")
            fehlt += 1
    say(f"{len(list(laeufe_ordner.glob('*.json'))) - fehlt} Läufe an die Seite gesendet" + (f", {fehlt} nicht." if fehlt else "."))
    return 1 if fehlt else 0

"""Every model's game to the Spielhalle, the app `spielhalle` of mdopp/laib-apps (apps.<domain>/spielhalle/, the
family; owner 2026-12-10: „Jedes Spiel soll seine Variante als App veröffentlichen.“): once a run's answers are
scored, each game of it (a task of art `spiel`: real's asteroid, spiele's voxel and flipper) goes there with its
model, its points and its date, POST /api/spiel to the app's own port with its key, never through Caddy. Only the
game's own file goes: its HTML as the model wrote it; nothing of the run's cards, sessions or other answers.

The address and the key are the Werkstatt's (WERKSTATT_SPIELHALLE_URL and _TOKEN, in /run/laib/dienste.json as
„spielhalle“, from the werkstatt template's SPIELHALLE_KEY, which the app's template generates); without them
nothing is sent and nothing is kept. Sending never fails a run: a game the app did not take waits in spielhalle/
(one file per game) and goes first with the next send; `werkstatt modelltest spielhalle` sends every stored game
again (the backfill)."""
import json
import os
import re
from pathlib import Path

import senden

KEINE = "keine Spielhalle eingerichtet"
MAX_HTML = 2 << 20                      # the app refuses more


def ziel() -> tuple[str, str] | None:
    """(url, key) of the Spielhalle, or None when this Werkstatt has none"""
    url = os.environ.get("WERKSTATT_SPIELHALLE_URL", "")
    key = os.environ.get("WERKSTATT_SPIELHALLE_TOKEN", "")
    if not (url and key):
        try:
            with open(os.environ.get("WERKSTATT_DIENSTE") or senden.DIENSTE) as f:
                d = json.load(f).get("spielhalle") or {}
            url, key = url or d.get("url", ""), key or d.get("token", "")
        except (OSError, ValueError, AttributeError):
            pass
    return (url.rstrip("/"), key) if url and key else None


def html_aus(text: str) -> str:
    """the game's page: the answer's last html block (as pruefen.spiel scores it)"""
    bl = [m.group(2) for m in re.finditer(r"```[ \t]*([A-Za-z0-9_+.-]*)[^\n]*\n(.*?)(?:```|\Z)", text or "", re.S)
          if m.group(1).lower() in ("html", "htm", "")]
    return bl[-1] if bl else ""


def spiele(erg: dict, ablage: Path) -> list[dict]:
    """the run's scored games as the Spielhalle takes them; a game the test did not count (an error, a look into the
    solution, no page) is not sent"""
    p = erg.get("preset") or {}
    out = []
    for t in erg.get("aufgaben") or []:
        b = t.get("bewertung") or {}
        if t.get("art") != "spiel" or not t.get("antwort") or t.get("fehler") or t.get("blick_in_loesung") or b.get("wie") == "gesperrt":
            continue
        try:
            html = html_aus((ablage / t["antwort"]).read_text(errors="replace"))
        except OSError:
            continue
        if not html.strip() or len(html.encode()) > MAX_HTML:
            continue
        probe = int(t.get("probe") or 0)
        out.append({"id": f"{erg['id']}/{t['suite']}-{t['id']}-{probe + 1}", "lauf": erg["id"], "modell": erg.get("modell"),
                    "label": p.get("label") or p.get("short") or erg.get("modell"), "suite": t["suite"], "aufgabe": t["id"],
                    "probe": probe, "punkte": b.get("punkte"), "datum": erg.get("datum"), "modus": erg.get("modus"),
                    "denken": erg.get("denken"), "html": html})
    return out


def schlange(ablage: Path) -> Path:
    return ablage / "spielhalle"


def _datei(q: Path, sid: str) -> Path:
    return q / (re.sub(r"[^A-Za-z0-9._-]+", "_", sid) + ".json")


def lauf(erg: dict, ablage: Path) -> str | None:
    """the run's games to the Spielhalle; what waits in the queue goes first. Never raises: None when everything went,
    else why not (KEINE when there is no Spielhalle: then nothing is kept)"""
    try:
        neu = spiele(erg, ablage)
        z = ziel()
        if z is None:
            return KEINE
        q = schlange(ablage)
        alt = [p for p in sorted(q.glob("*.json")) if p.name not in {_datei(q, s["id"]).name for s in neu}] if q.is_dir() else []
        grund = None
        for p in alt:
            try:
                s = json.loads(p.read_text())
            except (OSError, ValueError):
                p.unlink(missing_ok=True)
                continue
            if (grund := senden.post(z, "/api/spiel", s)) is not None:
                break             # the app is still away: keep the order, try the new ones anyway
            p.unlink(missing_ok=True)
        for s in neu:
            datei = _datei(q, s["id"])
            if (g := senden.post(z, "/api/spiel", s)) is None:
                datei.unlink(missing_ok=True)
                continue
            grund = g
            q.mkdir(parents=True, exist_ok=True)
            tmp = datei.with_suffix(".tmp")
            tmp.write_text(json.dumps(s, ensure_ascii=False))
            tmp.replace(datei)
        return grund
    except Exception as e:   # noqa: BLE001 — the Spielhalle is a view; a run never fails for it
        return str(e)[:200]


def alle(ablage: Path, say=print) -> int:
    """the backfill: every stored run's games, read only; 1 when the app did not take one"""
    z = ziel()
    if z is None:
        say("Keine Spielhalle eingerichtet (WERKSTATT_SPIELHALLE_URL und der Schlüssel fehlen): nichts gesendet.")
        return 1
    gesendet = fehlt = 0
    for p in sorted((ablage / "laeufe").glob("*.json")):
        try:
            erg = json.loads(p.read_text())
        except (OSError, ValueError) as e:
            say(f"{p.name}: nicht lesbar ({e}), übersprungen.")
            continue
        for s in spiele(erg, ablage):
            if (grund := senden.post(z, "/api/spiel", s)) is not None:
                say(f"{s['id']}: nicht angenommen ({grund}).")
                fehlt += 1
            else:
                gesendet += 1
    say(f"{gesendet} Spiele an die Spielhalle gesendet" + (f", {fehlt} nicht." if fehlt else "."))
    return 1 if fehlt else 0

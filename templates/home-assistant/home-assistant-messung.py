"""Home Assistant measured for laib, before and after an apply (ADR 0037 §9).

Field bug 2026-12-03: Home Assistant 2026.12.0 started, answered 200, and
laib called the update green — while the custom integration meross_lan had
crashed (homeassistant.helpers.entity.UNDEFINED was gone) and the garage
door with it. laib runs this unit before it restarts Home Assistant and
again after, and compares: an integration that worked and does not now
makes the apply red, and an approved update goes back by itself.

Per integration (the entity registry's platform): its entities that are not
disabled, how many of them are unavailable (or have no state at all), whether
a config entry of it could not be set up, its ERROR lines in this start's
log with one exception line as the example; for a custom integration its
version, its GitHub repository (the manifest's issue_tracker or
documentation) and the HACS update entity that installs it (laib updates
checks the repository for the new Home Assistant version). It runs inside
the Home Assistant container (podman exec … python3 -) with HA_TOKEN, reads
/config, and writes /config/.laib-messung.json:
{"at", "version", "teile": {"<domain>": {"name", "gesamt", "kaputt",
"fehlgeschlagen", "fehler", "beispiel", "version", "quelle", "update"}}}.
Home Assistant not answering is an exit 1 and no file: not measured, never
a step back.

The backup before an update stops Home Assistant and starts it again, two
seconds before this runs (field bug 2026-12-29: „vorher“ was refused twice,
so nothing was compared afterwards either). A Home Assistant found starting
is waited for: until it says RUNNING, and until no more entities come back.
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

BROKEN = ("setup_error", "setup_retry", "migration_error", "failed_unload")
LINE = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d(?:\.\d+)?(?:[+-]\d\d:?\d\d|Z)? (ERROR|CRITICAL) \([^)]*\) \[([\w.]+)\] (.*)")
NAMED = re.compile(r"(?:custom integration|integration|for|setting up|up) '?([a-z0-9_]+)'?(?: platform)?", re.I)
EXC = re.compile(r"^[A-Za-z_][\w.]*(?:Error|Exception|Exit)\b.*")
REPO = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)")


def get(base, token, path):
    req = urllib.request.Request(base.rstrip("/") + path, headers={"Authorization": "Bearer " + token})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.load(resp)


def storage(config, key):
    try:
        with open(os.path.join(config, ".storage", key), encoding="utf-8") as f:
            return json.load(f).get("data") or {}
    except (OSError, ValueError):
        return {}


def domain_of(logger, msg, known):
    """The integration an ERROR line is about: its logger, else the one its message names."""
    for prefix in ("custom_components.", "homeassistant.components."):
        if logger.startswith(prefix):
            d = logger[len(prefix):].split(".")[0]
            if d in known:
                return d
    return next((m for m in NAMED.findall(msg) if m in known), None)


def errors(config, known):
    """{domain: (count, example)} from this start's log: an exception's last line, else the message."""
    out, cur = {}, None
    try:
        with open(os.path.join(config, "home-assistant.log"), encoding="utf-8", errors="replace") as f:
            for line in f:
                m = LINE.match(line)
                if m:
                    cur = domain_of(m[2], m[3], known)
                    if cur:
                        n, ex = out.get(cur, (0, ""))
                        out[cur] = (n + 1, ex or m[3].strip())
                elif cur and EXC.match(line.strip()):
                    n, ex = out[cur]
                    out[cur] = (n, line.strip() if not EXC.match(ex) else ex)
                elif re.match(r"^\d{4}-\d\d-\d\d ", line):
                    cur = None
    except OSError:
        pass
    return out


def extensions(config, reg):
    """{domain: (version, repo, update entity)} of the custom integrations HA loads."""
    cc, out = os.path.join(config, "custom_components"), {}
    hacs = storage(config, "hacs.repositories")
    updates = {str(e.get("unique_id")): e.get("entity_id") for e in reg if e.get("platform") == "hacs"}
    by_domain = {r.get("domain"): updates.get(rid) for rid, r in hacs.items() if isinstance(r, dict) and r.get("category") == "integration"}
    for d in sorted(os.listdir(cc)) if os.path.isdir(cc) else []:
        try:
            with open(os.path.join(cc, d, "manifest.json"), encoding="utf-8") as f:
                man = json.load(f)
        except (OSError, ValueError):
            continue
        repo = next((m[1].removesuffix(".git") for k in ("issue_tracker", "documentation") if (m := REPO.match(man.get(k) or ""))), "")
        out[man.get("domain") or d] = (man.get("version") or "", repo, by_domain.get(man.get("domain") or d) or "")
    return out


def measure(base, token, config):
    reg = storage(config, "core.entity_registry").get("entities") or []
    states = {s.get("entity_id"): s.get("state") for s in get(base, token, "/api/states")}
    entries = get(base, token, "/api/config/config_entries/entry")
    version = (get(base, token, "/api/config") or {}).get("version", "")
    teile = {}
    for e in reg:
        if e.get("disabled_by") or not e.get("platform"):
            continue
        t = teile.setdefault(e["platform"], {"gesamt": 0, "kaputt": 0})
        t["gesamt"] += 1
        t["kaputt"] += states.get(e.get("entity_id")) in (None, "unavailable")
    for c in entries:
        t = teile.setdefault(c.get("domain"), {"gesamt": 0, "kaputt": 0})
        t["name"] = t.get("name") or c.get("title") or ""
        if c.get("state") in BROKEN and not c.get("disabled_by"):
            t["fehlgeschlagen"] = True
    for d, (version_, repo, update) in extensions(config, reg).items():
        t = teile.setdefault(d, {"gesamt": 0, "kaputt": 0})
        t.update({k: v for k, v in (("version", version_), ("quelle", repo), ("update", update)) if v})
    for d, (n, ex) in errors(config, set(teile)).items():
        teile[d]["fehler"], teile[d]["beispiel"] = n, ex[:300]
    return {"version": version, "teile": teile}


def running(base, token):
    try:
        return (get(base, token, "/api/config") or {}).get("state", "RUNNING") == "RUNNING"
    except urllib.error.HTTPError:
        raise  # it answers, and refuses us: waiting changes nothing
    except OSError:
        return False


def settled(base, token, wait, step):
    """Wait for a Home Assistant that is starting; one that runs is measured at once."""
    if running(base, token):
        return
    end = time.monotonic() + wait
    while time.monotonic() < end and not running(base, token):
        time.sleep(step)
    least, quiet = None, 0
    while time.monotonic() < end and quiet < 4:
        time.sleep(step)
        n = sum(s.get("state") == "unavailable" for s in get(base, token, "/api/states"))
        quiet = quiet + 1 if least is not None and n >= least else 0
        least = n if least is None else min(least, n)


def write(path, r):
    r["at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False)
    os.replace(path + ".tmp", path)


if __name__ == "__main__":
    config = os.environ.get("HA_CONFIG", "/config")
    base, token = os.environ.get("HA_URL", "http://127.0.0.1:8123"), os.environ.get("HA_TOKEN", "")
    try:
        settled(base, token, float(os.environ.get("LAIB_MESSUNG_WARTEN", "120")), float(os.environ.get("LAIB_MESSUNG_SCHRITT", "5")))
        r = measure(base, token, config)
    except Exception as err:  # not answering: not measured, laib compares nothing
        print(f"Home Assistant nicht messbar: {type(err).__name__}: {err}", file=sys.stderr)
        raise SystemExit(1)
    write(os.environ.get("LAIB_MESSUNG_FILE", os.path.join(config, ".laib-messung.json")), r)
    bad = sorted(d for d, t in r["teile"].items() if t.get("fehlgeschlagen") or t["gesamt"] and t["kaputt"] == t["gesamt"])
    print(f"Home Assistant {r['version']}: {len(r['teile'])} Integrationen" + (", nicht erreichbar: " + ", ".join(bad) if bad else ""))

#!/usr/bin/env python3
"""file-share's detail line for the Box page (#785), three measured parts:

- the space left on the share's disk: statvfs of the share, mounted read-only;
- Syncthing: the devices it knows besides the box, and how many are connected
  now, from its REST API with the key from its own config.xml (mounted
  read-only; the key goes into the request header and nowhere else);
- the network drive: of the members samba-members.py lists, how many have set
  their password, from samba-accounts.sh's status file ("<name> <epoch>", 0:
  none). The passwords FIFO beside it is never opened. Each member without one
  is a finding that asks for their own task (#1168): „Netzlaufwerk-Passwort
  festlegen“ for person:<name>, the way Homes' /netzlaufwerk, closed by laib
  once the row has a time. The finding's words name nobody: the admins read
  the count, as in the line.

And who sees what in File Browser (owner 2026-11-29): filebrowser-start.sh
writes, at each start of File Browser, "<who> admin|eigen|offen" per account
into the status folder; an "offen" (its rule did not hold, it may see another
person's folder) is a finding, its words name nobody either. Not in the line.

And who still comes the old way (samba-seen.sh's record, device addresses and
the day, no person): a device on the shared account, a device that speaks SMB2
only and cannot encrypt; or that nobody used the shared account for 30 days.

A part that cannot be measured says "nicht gemessen" and why; the others stay.
Only reads.

Environment: SHARE_DIR, SYNCTHING_URL, SYNCTHING_CONFIG, ACCOUNTS_DIR, STATUS_DIR.
"""
import datetime, json, os, re, time, urllib.error, urllib.request

SHARE = os.environ.get("SHARE_DIR", "/share")
URL = os.environ.get("SYNCTHING_URL", "http://127.0.0.1:8384").rstrip("/")
CONFIG = os.environ.get("SYNCTHING_CONFIG", "/syncthing/config.xml")
ACCOUNTS = os.environ.get("ACCOUNTS_DIR", "/samba-accounts")
STATUS = os.path.join(os.environ.get("STATUS_DIR", "/data"), "laib-status.json")
MEMBER = re.compile(r"^[a-z0-9][a-z0-9._-]{0,31}$")   # a login as samba-members.py takes it


def status(detail, findings=()):
    s = {"at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "detail": detail, "findings": list(findings)}
    os.makedirs(os.path.dirname(STATUS), exist_ok=True)
    with open(STATUS + ".tmp", "w") as f:
        json.dump(s, f, ensure_ascii=False, indent=1)
    os.replace(STATUS + ".tmp", STATUS)


def size(b):
    """bytes in the words of a disk's label: 1,2 TB, 420,8 GB"""
    for unit, f in (("TB", 1e12), ("GB", 1e9), ("MB", 1e6)):
        if b >= f or unit == "MB":
            return f"{b / f:.1f}".replace(".", ",") + " " + unit


def space():
    st = os.statvfs(SHARE)
    return f"{size(st.f_bavail * st.f_frsize)} frei von {size(st.f_blocks * st.f_frsize)}"


def syncthing():
    with open(CONFIG) as f:
        m = re.search(r"<apikey>([^<]+)</apikey>", f.read())
    if not m:
        raise ValueError("kein API-Schlüssel in Syncthings config.xml")
    key = m.group(1).strip()

    def get(path):
        with urllib.request.urlopen(urllib.request.Request(URL + path, headers={"X-API-Key": key}), timeout=15) as r:
            return json.load(r)

    me = get("/rest/system/status")["myID"]
    devices = [d["deviceID"] for d in get("/rest/config/devices") if d.get("deviceID") != me]
    conns = get("/rest/system/connections").get("connections") or {}
    up = sum(1 for d in devices if (conns.get(d) or {}).get("connected"))
    if not devices:
        return "Syncthing: noch kein Gerät verbunden"
    return f"Syncthing: {up} von {len(devices)} Gerät{'en' if len(devices) > 1 else ''} verbunden"


def accounts():
    """the line, and a finding asking for the task of each member without a password"""
    with open(os.path.join(ACCOUNTS, "status")) as f:
        rows = [l.split() for l in f if l.strip()]
    have = sum(1 for r in rows if len(r) == 2 and r[1].isdigit() and int(r[1]) > 0)
    asks = [{"severity": "info", "topic": "netzlaufwerk." + r[0], "detail": "Netzlaufwerk: eine Person ohne Passwort, ihre Aufgabe steht in Homes",
             "neue_aufgabe": {"titel": "Netzlaufwerk-Passwort festlegen", "fuer": "person:" + r[0], "weg": {"seite": "/netzlaufwerk"},
                              "warum": "Damit du die Dateien des Hauses am Computer öffnen kannst. Ohne Passwort versucht es dein "
                                       "Computer immer wieder vergeblich. Laib hakt die Aufgabe ab, sobald es gesetzt ist."}}
            for r in rows if len(r) == 2 and r[1] == "0" and MEMBER.match(r[0])]
    return f"Netzlaufwerk: {have} von {len(rows)} Person{'en' if len(rows) != 1 else ''} mit Passwort", asks


def filebrowser():
    """a finding when an account of File Browser's (or its global rule) is not held to its own folders"""
    with open(os.path.join(os.path.dirname(STATUS), "filebrowser")) as f:
        open_ = sum(1 for l in f if l.split()[-1:] == ["offen"])
    if not open_:
        return []
    return [{"severity": "gelb", "topic": "filebrowser.ordner",
             "detail": f"Netzlaufwerk im Browser: {open_} Regel{'n' if open_ > 1 else ''} für eigene Ordner nicht gesetzt, "
                       "ein Konto sieht vielleicht fremde Ordner",
             "fix": "laib logs file-share; ein Neustart (laib restart file-share) setzt die Regeln erneut"}]


def seen():
    """findings from samba-seen.sh's record: one file per device address, its mtime the last connection"""
    d = os.path.join(ACCOUNTS, "seen")
    now, month = time.time(), 30 * 86400

    def devices(kind):
        last = {e.name: e.stat().st_mtime for e in os.scandir(os.path.join(d, kind))}
        return [f"{ip} am {time.strftime('%d.%m.', time.localtime(t))}" for ip, t in sorted(last.items()) if now - t < month]

    def finding(topic, detail):
        return {"severity": "info", "topic": "netzlaufwerk-" + topic, "detail": "Netzlaufwerk: " + detail}

    since, out = os.stat(os.path.join(d, "since")).st_mtime, []
    if shared := devices("shared"):
        out.append(finding("gemeinsames-konto", f"das gemeinsame Konto benutzen noch Geräte ({', '.join(shared)}); besser ist das eigene Konto jeder Person"))
    elif now - since > month:
        out.append(finding("gemeinsames-konto", "das gemeinsame Konto hat seit 30 Tagen niemand benutzt, es kann weg"))
    if old := devices("smb2"):
        out.append(finding("unverschluesselt", f"diese Geräte können nicht verschlüsselt verbinden ({', '.join(old)})"))
    return out


def main():
    parts, findings = [], []

    def miss(what, e, fix):
        why = f"{what} nicht gemessen ({e})"
        parts.append(why)
        findings.append({"severity": "info", "unmeasured": True, "detail": "Dateifreigabe: " + why, "fix": fix})

    try:
        parts.append(space())
    except OSError as e:
        miss("Speicherplatz", e, "laib inspect file-share")
    try:
        parts.append(syncthing())
    except urllib.error.HTTPError as e:
        miss("Syncthing", f"HTTP {e.code}", "laib logs file-share")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        miss("Syncthing", e, "laib inspect file-share")
    try:
        line, asks = accounts()
        parts.append(line)
        findings += asks
    except FileNotFoundError:
        pass   # samba-accounts.sh writes it once members exist: nothing to say yet
    except OSError as e:
        miss("Netzlaufwerk", e, "laib logs file-share")
    try:
        findings += filebrowser()
    except FileNotFoundError:
        pass   # File Browser has not started with filebrowser-start.sh yet
    except OSError as e:
        miss("Browser-Konten", e, "laib logs file-share")
    try:
        findings += seen()
    except FileNotFoundError:
        pass   # nobody has connected since samba-seen.sh is there
    except OSError as e:
        miss("Anmeldungen am Netzlaufwerk", e, "laib logs file-share")
    status(" · ".join(parts), findings)


if __name__ == "__main__":
    main()

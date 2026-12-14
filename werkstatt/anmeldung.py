"""The Werkstatt's Claude login: its end, told in time, and a new one from the phone (laib#1560, #1561).

Loaded by werkstatt-sitzungen (stand, dienen) from beside it or /opt/werkstatt. Stdlib only.

**Its end (laib#1560).** On 2026-12-11 21:41 UTC the Werkstatt's login ended
(`loginEnded: time_limit`), both sessions showed „Remote Control disconnected —
OAuth token unavailable — run /login“, the check said „Remote Control nicht
verbunden“, and the owner reached no session for more than two days. The end
was in the credentials file all along. Every pass reads
`claudeAiOauth.refreshTokenExpiresAt` and `accountUuid` (never a token):

- the status line says until when the login runs;
- under three days left it is a yellow finding, and the owner gets one Signal
  message three days before and one a day before (bote-notify, as the other
  services tell him), each with the date and the way back in Homes;
- once it ended, the one finding is red „Claude-Anmeldung abgelaufen“, with no
  restart offered: a restart does not log in. The sessions' own findings are
  left out then: they all say the same thing in worse words.

**A new login from the phone (laib#1561).** Logging in again is the owner's
step (his Claude account) and needed a computer: ssh, tmux, /login, the link,
the code. Now Homes' Box page asks the Werkstatt's door with its own bearer
(WERKSTATT_ANMELDUNG_TOKEN, lent to Homes only, never the Bote's):

  GET  /anmeldung        until when, whether a login waits for its code, the sessions reached
  POST /anmeldung        starts `claude auth login` in its own tmux session, in an empty home
                         of its own; answers the sign-in link, for the admin's page only
  POST /anmeldung/code   {"code": …}: types the code there, waits for the login to end, and
                         takes it only when it is the same Claude account the Werkstatt ran
                         with; then the sessions restart and pick it up

Nothing of it is stored or logged: not the link, not the code. The login runs
in a home of its own, so the Werkstatt's login is not touched until the new one
is checked; the code is typed literally (tmux send-keys -l) and only when it
has a code's shape. A login for another account is thrown away: whoever gets
hold of an admin's Homes cannot move the Werkstatt (whose sessions may run
every tool without asking) onto their own account. The flow and its folder go
after FRIST seconds, or when it ended.
"""
import datetime, json, os, re, shlex, shutil, subprocess, time, urllib.error, urllib.request
from pathlib import Path

DREI_TAGE, EIN_TAG = 3 * 86400, 86400
FRIST = int(os.environ.get("WERKSTATT_ANMELDUNG_FRIST", "900"))          # a started login waits this long for its code
WARTE_LINK = float(os.environ.get("WERKSTATT_ANMELDUNG_WARTE_LINK", "25"))
WARTE_CODE = float(os.environ.get("WERKSTATT_ANMELDUNG_WARTE_CODE", "45"))
LINK = re.compile(r"https://\S+/oauth/authorize\S*")
CODE = re.compile(r"[A-Za-z0-9_\-]{8,600}(?:#[A-Za-z0-9_\-]{1,600})?")
WOCHENTAG = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
MONAT = ("Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember")


def home():
    return Path(os.environ.get("HOME", "/home/dev"))


def ordner():
    return home() / ".werkstatt" / "anmeldung"


def claude():
    return os.environ.get("WERKSTATT_CLAUDE", "claude")


def tmux_name():
    return os.environ.get("WERKSTATT_TMUX_SESSION", "claude") + "-anmeldung"


def konfig():
    """bote-notify, the owner, Homes' address, the box's zone: the entrypoint's 0600 file, never the environment"""
    try:
        k = json.loads(Path(os.environ.get("WERKSTATT_ANMELDUNG_KONFIG", "/run/laib/anmeldung.json")).read_text())
        return k if isinstance(k, dict) else {}
    except (OSError, ValueError):
        return {}


def lesen(path=None):
    """{da, bis (epoch s or None), beendet, konto}: the login's end and account, never a token"""
    path = Path(path or home() / ".claude" / ".credentials.json")
    leer = {"da": False, "bis": None, "beendet": False, "konto": ""}
    try:
        d = json.loads(path.read_text())
    except (OSError, ValueError):
        return leer
    o = d.get("claudeAiOauth") if isinstance(d, dict) else None
    if not isinstance(o, dict):
        return leer
    exp = o.get("refreshTokenExpiresAt")
    bis = exp / 1000 if isinstance(exp, (int, float)) and not isinstance(exp, bool) and exp > 0 else None
    return {"da": True, "bis": bis, "beendet": bool(d.get("loginEnded") or o.get("loginEnded")), "konto": str(o.get("accountUuid") or "")}


def abgelaufen(st, now):
    return st["da"] and (st["beendet"] or (st["bis"] is not None and st["bis"] <= now))


def zone():
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(konfig().get("tz") or os.environ.get("TZ") or "UTC")
    except Exception:   # no tzdata, an unknown name: the clock's UTC, said as such
        return datetime.timezone.utc


def wann(t):
    """„Montag, 11. Januar um 03:00“ on the box's clock"""
    d = datetime.datetime.fromtimestamp(t, zone())
    return "%s, %d. %s um %s" % (WOCHENTAG[d.weekday()], d.day, MONAT[d.month - 1], d.strftime("%H:%M"))


def kurz(t):
    return datetime.datetime.fromtimestamp(t, zone()).strftime("%d.%m.%Y %H:%M")


def wo():
    """where in Homes the owner logs in again"""
    url = (konfig().get("homes") or "").rstrip("/")
    return "Homes → Box → „Claude neu anmelden“" + (" (%s/box/claude)" % url if url else "")


def merken(st):
    """the account the Werkstatt runs with, kept while a login is valid: a new login must be the same"""
    if st["da"] and st["konto"] and not st["beendet"]:
        f = home() / ".werkstatt" / "claude-konto"
        try:
            if f.read_text() != st["konto"]:
                raise OSError
        except OSError:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(st["konto"])


def bekannt():
    try:
        return (home() / ".werkstatt" / "claude-konto").read_text().strip()
    except OSError:
        return lesen()["konto"]


def befunde(findings, now, st=None):
    """(the status line's part, the findings): the login's own; once it ended, it stands for the sessions'"""
    st = st or lesen()
    merken(st)
    if not st["da"]:
        return "keine Claude-Anmeldung gespeichert", findings
    if abgelaufen(st, now):
        seit = " am " + kurz(st["bis"]) if st["bis"] else ""
        return "Claude-Anmeldung abgelaufen" + seit, [{
            "severity": "rot",
            "detail": "Claude-Anmeldung abgelaufen%s: keine Werkstatt-Sitzung erreicht die Claude-App, bis du die Werkstatt neu anmeldest" % seit,
            "fix": "Neu anmelden, auch vom Handy: %s. Ein Neustart hilft nicht." % wo()}]
    if st["bis"] is None:
        return "Claude-Anmeldung ohne Ablaufdatum", findings
    if st["bis"] - now < DREI_TAGE:
        return "Claude-Anmeldung bis " + kurz(st["bis"]), findings + [{
            "severity": "gelb",
            "detail": "Claude-Anmeldung der Werkstatt läuft am %s ab" % wann(st["bis"]),
            "fix": "Neu anmelden, auch vom Handy: %s" % wo()}]
    return "Claude-Anmeldung bis " + kurz(st["bis"]), findings


def senden(text):
    """True when bote-notify took the message for the owner"""
    k = konfig()
    if not (k.get("notify_url") and k.get("notify_token") and k.get("an")):
        return False
    req = urllib.request.Request(k["notify_url"].rstrip("/") + "/mitteilung", method="POST",
                                 data=json.dumps({"an": k["an"], "text": text}).encode(),
                                 headers={"Authorization": "Bearer " + k["notify_token"], "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return 200 <= r.status < 300
    except (OSError, ValueError):
        return False


def warnen(now, st=None, send=senden):
    """three days and one day before the end, one Signal message each; '' or what was sent, for the log"""
    st = st or lesen()
    if not st["da"] or st["bis"] is None or abgelaufen(st, now) or st["bis"] - now >= DREI_TAGE:
        return ""
    stufe = "1" if st["bis"] - now <= EIN_TAG else "3"
    f = home() / ".werkstatt" / "anmeldung-gewarnt.json"
    try:
        memo = json.loads(f.read_text())
    except (OSError, ValueError):
        memo = {}
    if memo.get("bis") != st["bis"]:
        memo = {"bis": st["bis"], "stufen": []}
    if stufe in memo["stufen"]:
        return ""
    sonst = ("Tust du nichts, erinnere ich dich einen Tag vorher noch einmal." if stufe == "3" else
             "Tust du nichts, erreichst du die Werkstatt ab dann nicht mehr in der Claude-App, bis du sie neu anmeldest.")
    text = ("Die Werkstatt verliert %s ihre Anmeldung bei Claude. Danach erreichst du keine Werkstatt-Sitzung mehr in der Claude-App.\n"
            "Neu anmelden geht vom Handy aus, in zwei Minuten: %s.\n"
            "Du brauchst dafür dein Claude-Konto.\n%s") % ("am " + wann(st["bis"]), wo(), sonst)
    if not send(text):
        return ""
    memo["stufen"] = sorted(set(memo["stufen"]) | ({"3", "1"} if stufe == "1" else {"3"}))
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(memo))
    return "gewarnt (%s Tag%s vorher)" % (stufe, "e" if stufe == "3" else "")


# --- the login from the phone (laib#1561) ------------------------------------

def tmux(*args):
    try:
        p = subprocess.run(["tmux", *args], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.stdout if p.returncode == 0 else None


def laeuft():
    return tmux("has-session", "-t", "=" + tmux_name()) is not None


def abbrechen():
    """the flow ends: its window, its home (the new login's tokens until taken), its exit"""
    tmux("kill-session", "-t", "=" + tmux_name())
    shutil.rmtree(ordner(), ignore_errors=True)


def aufraeumen(now=None):
    """a flow older than FRIST goes"""
    try:
        seit = float((ordner() / "seit").read_text())
    except (OSError, ValueError):
        seit = None
    if seit is not None and (now or time.time()) - seit > FRIST or seit is None and laeuft():
        abbrechen()


def starten(now=None, sleep=time.sleep):
    """(ok, sign-in link or sentence): `claude auth login` in its own home and tmux session"""
    abbrechen()
    d = ordner()
    (d / "home").mkdir(parents=True, mode=0o700)
    os.chmod(d, 0o700)
    (d / "seit").write_text(str(now or time.time()))
    cmd = "env -u CLAUDE_CODE_OAUTH_TOKEN HOME=%s %s auth login; echo $? > %s" % (
        shlex.quote(str(d / "home")), shlex.quote(claude()), shlex.quote(str(d / "exit")))
    if tmux("new-session", "-d", "-s", tmux_name(), "-x", "250", "-y", "50", "sh", "-c", cmd) is None:
        abbrechen()
        return False, "Die Anmeldung ließ sich in der Werkstatt nicht starten (tmux antwortet nicht). Versuch es in ein paar Minuten noch einmal."
    ende = time.monotonic() + WARTE_LINK
    while time.monotonic() < ende:
        m = LINK.search(tmux("capture-pane", "-p", "-J", "-t", "=" + tmux_name() + ":") or "")
        if m:
            return True, m.group(0)
        if (d / "exit").exists():
            break
        sleep(0.5)
    abbrechen()
    return False, "Claude hat keinen Anmelde-Link gezeigt. Versuch es in ein paar Minuten noch einmal; bleibt es so, sieh in der Werkstatt nach (claude auth login)."


def code(text, neustarten, now=None, sleep=time.sleep):
    """(ok, sentence, bis): types the code into the waiting login and takes the login when it is the Werkstatt's account"""
    text = (text or "").strip()
    if not CODE.fullmatch(text):
        return False, "Das sieht nicht aus wie der Code von Claude. Kopier ihn ganz, so wie Claude ihn zeigt.", None
    d = ordner()
    if not laeuft() or not (d / "home").is_dir():
        return False, "Es wartet keine Anmeldung auf einen Code (mehr). Starte sie neu; der Code gilt nur für die Anmeldung, aus der er kam.", None
    if tmux("send-keys", "-t", "=" + tmux_name() + ":", "-l", text) is None or tmux("send-keys", "-t", "=" + tmux_name() + ":", "Enter") is None:
        abbrechen()
        return False, "Der Code kam nicht bei der Anmeldung an (tmux antwortet nicht). Starte sie neu.", None
    ende = time.monotonic() + WARTE_CODE
    while time.monotonic() < ende and not (d / "exit").exists():
        sleep(0.5)
    try:
        rc = (d / "exit").read_text().strip()
    except OSError:
        abbrechen()
        return False, "Claude hat nach %d Sekunden nicht geantwortet. Starte die Anmeldung neu." % int(WARTE_CODE), None
    neu = lesen(d / "home" / ".claude" / ".credentials.json")
    now = now or time.time()
    if rc != "0" or not neu["da"] or abgelaufen(neu, now):
        abbrechen()
        return False, "Claude hat den Code nicht angenommen; vielleicht war er unvollständig oder schon benutzt. Starte die Anmeldung neu und kopier den neuen Code ganz.", None
    alt = bekannt()
    if alt and neu["konto"] != alt:
        abbrechen()
        return False, ("Das war ein anderes Claude-Konto als das, mit dem die Werkstatt läuft. Die Werkstatt bleibt, wie sie war. "
                       "Melde dich mit dem Konto der Werkstatt an."), None
    ziel = home() / ".claude" / ".credentials.json"
    ziel.parent.mkdir(parents=True, exist_ok=True)
    tmp = ziel.with_name(ziel.name + ".neu")
    shutil.copyfile(d / "home" / ".claude" / ".credentials.json", tmp)
    os.chmod(tmp, 0o600)
    os.replace(tmp, ziel)
    konto_nach(d / "home" / ".claude.json")
    merken(neu)
    abbrechen()
    neustarten()
    bis = " bis " + wann(neu["bis"]) if neu["bis"] else ""
    return True, "Die Werkstatt ist wieder bei Claude angemeldet%s. Die Sitzungen starten neu und sind in ein, zwei Minuten in der Claude-App." % bis, neu["bis"]


def konto_nach(flow_json):
    """the account's name for Claude Code's own display (~/.claude.json oauthAccount), when the Werkstatt's file has none"""
    real = Path(os.environ.get("WERKSTATT_CLAUDE_JSON") or home() / ".claude.json")
    try:
        acc = json.loads(Path(flow_json).read_text()).get("oauthAccount")
        data = json.loads(real.read_text()) if real.exists() and real.stat().st_size else {}
    except (OSError, ValueError, AttributeError):
        return
    if not isinstance(acc, dict) or not isinstance(data, dict) or data.get("oauthAccount"):
        return
    data["oauthAccount"] = acc
    tmp = real.with_name(real.name + ".anmeldung")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    os.chmod(tmp, real.stat().st_mode & 0o7777 if real.exists() else 0o600)
    os.replace(tmp, real)


def zustand(now=None):
    """what Homes shows before and after: until when, ended, whether a login waits"""
    now = now or time.time()
    aufraeumen(now)
    st = lesen()
    bis = st["bis"]
    return {"bis": datetime.datetime.fromtimestamp(bis, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if bis else None,
            "bis_text": wann(bis) if bis else "", "angemeldet": st["da"] and not abgelaufen(st, now),
            "abgelaufen": abgelaufen(st, now), "wartet": laeuft()}

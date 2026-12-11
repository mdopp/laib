#!/usr/bin/env python3
"""immich's detail line for the Box page (#785): how many photos and videos
Immich holds, how much space they take and how many accounts there are,
measured through Immich's own API.

It logs in as Immich's admin (break-glass, as post-deploy does), reads
/api/server/statistics (admin only; the API key post-deploy mints may read
the system config and nothing else) and logs that session out again, so the
timer leaves no session behind. Only reads. Immich refusing or not answering
is "nicht gemessen" and why, never a number.

Whose Immich app on a phone is signed in (owner 2026-12-11: „Homes darf
sehen, ob deine Fotos-… App angemeldet ist“): with the same admin session it
reads every account (/api/admin/users) and each one's sessions
(/api/admin/users/:id/sessions). A session is the phone app when Immich saw
the app's own user agent (appVersion, „immich-android/…“) or the app's
header deviceType android or ios on a session that is no browser's. Whose
account it is: LLDAP's logins and mail addresses, read with the read-only
account immich (LDAP_PASSWORD, seeded by the auth template, as
vaultwarden-check's). Status field „gesehen“: {login: "YYYY-MM-DD"}, the day
the oldest such session began, only for a login that has one; no device name,
no address. Homes reads it with laib status immich and ticks the person's
setup. LLDAP or the sessions not answering leave the field out (not
measured), never empty.

Environment: IMMICH_URL, ADMIN_EMAIL (empty: admin@DOMAIN), DOMAIN,
IMMICH_PASSWORD, LLDAP_URL, LDAP_PASSWORD, STATUS_DIR.
"""
import datetime, json, os, re, urllib.error, urllib.parse, urllib.request

URL = os.environ.get("IMMICH_URL", "http://127.0.0.1:2283").rstrip("/")
EMAIL = os.environ.get("ADMIN_EMAIL") or "admin@" + os.environ.get("DOMAIN", "")
PW = os.environ.get("IMMICH_PASSWORD", "")
STATUS = os.path.join(os.environ.get("STATUS_DIR", "/data"), "laib-status.json")
LLDAP = os.environ.get("LLDAP_URL", "http://127.0.0.1:17170").rstrip("/")
LDAP_PASSWORD = os.environ.get("LDAP_PASSWORD", "")
LOGIN = re.compile(r"^[a-z0-9][a-z0-9._-]{0,48}$")   # a login the kernel takes for person:<login>
PHONE_OS = ("android", "ios")   # the app's deviceType header, Platform.operatingSystem
# ua-parser-js' browser names, the deviceType of a session in a browser; a phone's model (the app's deviceModel
# header) is none of them, even „Galaxy S7 edge“
BROWSERS = re.compile(r"(?i)^(mobile |android )?(chrome|chromium|chrome webview|firefox|focus|safari|samsung internet|edge|opera( mobi| mini)?|"
                      r"brave|vivaldi|duckduckgo|yandex|miui browser|huawei browser|ucbrowser|silk|webkit|browser|webview)$")


def status(detail, findings=(), **own):
    s = {"at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "detail": detail, "findings": list(findings), **own}
    os.makedirs(os.path.dirname(STATUS), exist_ok=True)
    with open(STATUS + ".tmp", "w") as f:
        json.dump(s, f, ensure_ascii=False, indent=1)
    os.replace(STATUS + ".tmp", STATUS)


def unmeasured(why, fix):
    status("nicht gemessen: " + why, [{"severity": "info", "unmeasured": True, "detail": "Immichs Bestand nicht gemessen: " + why, "fix": fix}])


def n(x):
    return f"{int(x or 0):,}".replace(",", ".")


def size(b):
    """bytes in the units a phone shows: 412 GB, 1,2 TB"""
    b = int(b or 0)
    for unit, k in (("TB", 10**12), ("GB", 10**9), ("MB", 10**6)):
        if b >= k:
            v = b / k
            return (f"{v:.1f}".replace(".", ",").removesuffix(",0") if v < 10 else n(round(v))) + " " + unit
    return n(b) + " Bytes"


def req(method, path, body=None, token=""):
    h = {"Content-Type": "application/json", "Accept": "application/json"}
    if token:
        h["Authorization"] = "Bearer " + token
    data = json.dumps(body).encode() if body is not None else None
    with urllib.request.urlopen(urllib.request.Request(URL + path, data=data, headers=h, method=method), timeout=15) as r:
        raw = r.read()
    return json.loads(raw) if raw else None


def logins():
    """LLDAP's mail addresses, lower case, to their logins, through the read-only account immich"""
    def post(path, body, token=None):
        r = urllib.request.Request(LLDAP + path, data=json.dumps(body).encode(),
                                   headers={"Content-Type": "application/json", **({"Authorization": "Bearer " + token} if token else {})})
        with urllib.request.urlopen(r, timeout=10) as f:
            return json.load(f)
    token = post("/auth/simple/login", {"username": "immich", "password": LDAP_PASSWORD})["token"]
    res = post("/api/graphql", {"query": "{ users { id email } }"}, token)
    if res.get("errors"):
        raise ValueError("LLDAP antwortet mit einem Fehler")
    return {str(u["email"]).lower(): u["id"] for u in res["data"]["users"] if u.get("email") and LOGIN.match(u["id"])}


def app(s):
    """the session is Immich's phone app: its user agent gave an appVersion, or the app's deviceType header
    (android, ios) stands where a browser's name would"""
    if s.get("appVersion"):
        return True
    return str(s.get("deviceOS") or "").lower() in PHONE_OS and not BROWSERS.match(str(s.get("deviceType") or "").strip())


def phones(token, whose):
    """{login: the day the oldest phone-app session began}"""
    out = {}
    for u in req("GET", "/api/admin/users", token=token) or []:
        login = whose.get(str(u.get("email") or "").lower())
        if not login or u.get("deletedAt"):
            continue
        days = [str(s.get("createdAt") or "")[:10] for s in req("GET", "/api/admin/users/" + urllib.parse.quote(str(u["id"])) + "/sessions", token=token) or [] if app(s)]
        if days:
            out[login] = min(days)
    return out


def seen(token):
    """({"gesehen": …}, []) or ({}, the finding that says it was not measured)"""
    try:
        whose = logins()
    except (OSError, ValueError, KeyError, TypeError) as e:   # urllib's errors name the URL and the status, never the body sent
        why = f"LLDAP antwortet nicht ({e.code if isinstance(e, urllib.error.HTTPError) else type(e).__name__})"
        return {}, [{"severity": "info", "unmeasured": True, "detail": "Wessen Handy-App angemeldet ist, nicht gemessen: " + why, "fix": "laib logs auth"}]
    try:
        return {"gesehen": phones(token, whose)}, []
    except (OSError, ValueError, KeyError, TypeError) as e:
        why = f"HTTP {e.code}" if isinstance(e, urllib.error.HTTPError) else type(e).__name__
        return {}, [{"severity": "info", "unmeasured": True, "detail": f"Wessen Handy-App angemeldet ist, nicht gemessen: Immich antwortet nicht ({why})", "fix": "laib logs immich"}]


def main():
    try:
        token = req("POST", "/api/auth/login", {"email": EMAIL, "password": PW})["accessToken"]
    except urllib.error.HTTPError as e:
        return unmeasured(f"Immich lässt den Admin {EMAIL} nicht herein (HTTP {e.code})", "ADMIN_EMAIL und IMMICH_ADMIN_PASSWORD prüfen, dann laib apply immich")
    except (OSError, ValueError, KeyError, TypeError) as e:
        return unmeasured(f"Immich antwortet nicht ({e})", "laib inspect immich")
    own, findings = {}, []
    try:
        s = req("GET", "/api/server/statistics", token=token)
        if LDAP_PASSWORD:
            own, findings = seen(token)
    except (OSError, ValueError) as e:
        return unmeasured(f"Immich antwortet nicht vollständig ({e})", "laib logs immich")
    finally:
        try:
            req("POST", "/api/auth/logout", token=token)
        except (OSError, ValueError):
            pass
    users = len(s.get("usageByUser") or [])
    status(f"{n(s.get('photos'))} Fotos, {n(s.get('videos'))} Videos · {size(s.get('usage'))} · {users} Kont" + ("o" if users == 1 else "en"), findings, **own)


if __name__ == "__main__":
    main()

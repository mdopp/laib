#!/usr/bin/env python3
"""Ends a person's sign-ins at Jellyfin: switching the account off revokes all
its tokens (UserController.UpdateUserPolicy), then it is on again, for an
invitation under the same name. An administrator cannot be switched off, so
it is none first; the LDAP plugin makes one again at the login of an admin.
What was watched and the playlists stay.

zugang.py <user> <email> <name>, run by laib in the hooks image once a human
approved that a resident's access ends (owner 2026-12-29; the account itself
is gone by then). The last line of stdout is {"ok": true} or {"error": "<a
German sentence>"} with exit code 3; nobody there under the name is ok."""
import json, os, secrets, sys, urllib.request

E = os.environ
BASE = E.get("JELLYFIN_URL", "http://127.0.0.1:8096")
ADMIN = E.get("ADMIN_USER") or "admin"
CLIENT = 'MediaBrowser Client="laib", Device="laib", DeviceId="laib-zugang", Version="1"'


def out(obj, code=0):
    print(json.dumps(obj, ensure_ascii=False))
    sys.exit(code)


def req(method, path, body=None, token=""):
    r = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                               headers={"Content-Type": "application/json", "Authorization": CLIENT + (f', Token="{token}"' if token else "")})
    with urllib.request.urlopen(r, timeout=30) as resp:
        raw = resp.read()
    return json.loads(raw) if raw else None


def ende(user, email, name):
    token = req("POST", "/Users/AuthenticateByName", {"Username": ADMIN, "Pw": E["LAIB_SECRET_JELLYFIN_ADMIN_PASSWORD"]})["AccessToken"]
    try:
        u = next((u for u in req("GET", "/Users", token=token) if u["Name"].lower() == user), None)
        if u is None or u["Name"] == ADMIN:
            return
        policy = {**u["Policy"], "IsAdministrator": False}
        for off in ({}, {"IsDisabled": True}, {"IsDisabled": False}):
            req("POST", f"/Users/{u['Id']}/Policy", {**policy, **off}, token)
        if str(policy.get("AuthenticationProviderId", "")).endswith("DefaultAuthenticationProvider"):   # not LLDAP's password but one of Jellyfin's own
            req("POST", f"/Users/Password?userId={u['Id']}", {"NewPw": secrets.token_urlsafe(32)}, token)
    finally:
        req("POST", "/Sessions/Logout", token=token)


if __name__ == "__main__":
    try:
        ende(*sys.argv[1:4])
    except Exception as e:   # the status or the kind, never what was sent
        out({"error": f"Jellyfin hat die Anmeldungen nicht beendet ({getattr(e, 'code', '') or type(e).__name__})."}, 3)
    out({"ok": True})

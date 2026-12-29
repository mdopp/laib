#!/usr/bin/env python3
"""Ends a person's sign-ins at Immich: every session and every API key. Photos,
albums and shared links stay. An administrator may not delete another
account's sessions, so the account gets a new random password nobody knows,
and what goes, goes as the account itself.

zugang.py <user> <email> <name>, run by laib in the hooks image once a human
approved that a resident's access ends (owner 2026-12-29; the account itself
is gone by then). The last line of stdout is {"ok": true} or {"error": "<a
German sentence>"} with exit code 3; nobody there under the name is ok."""
import json, os, secrets, sys, urllib.error, urllib.request

E = os.environ
BASE = E.get("IMMICH_URL", "http://127.0.0.1:2283")
ADMIN = E.get("ADMIN_EMAIL") or "admin@" + E["LAIB_DOMAIN"]


def out(obj, code=0):
    print(json.dumps(obj, ensure_ascii=False))
    sys.exit(code)


def req(method, path, body=None, token=""):
    r = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                               headers={"Content-Type": "application/json", "Accept": "application/json", **({"Authorization": "Bearer " + token} if token else {})})
    with urllib.request.urlopen(r, timeout=30) as resp:
        raw = resp.read()
    return json.loads(raw) if raw else None


def login(email, pw):
    return req("POST", "/api/auth/login", {"email": email, "password": pw})["accessToken"]


def ende(user, email, name):
    admin = login(ADMIN, E["LAIB_SECRET_IMMICH_ADMIN_PASSWORD"])
    try:
        u = next((u for u in req("GET", "/api/admin/users", token=admin) if u["email"].lower() == email.lower()), None)
        if u is None or email.lower() == ADMIN.lower():
            return
        pw = secrets.token_urlsafe(32)
        try:
            req("PUT", "/api/admin/users/" + u["id"], {"password": pw}, admin)
        except urllib.error.HTTPError as e:   # from version 4 on it is a PATCH
            if e.code not in (404, 405):
                raise
            req("PATCH", "/api/admin/users/" + u["id"], {"password": pw}, admin)
        own = login(email, pw)
        for k in req("GET", "/api/api-keys", token=own):
            req("DELETE", "/api/api-keys/" + k["id"], token=own)
        req("DELETE", "/api/sessions", token=own)   # all but this one
        req("POST", "/api/auth/logout", token=own)
    finally:
        req("POST", "/api/auth/logout", token=admin)


if __name__ == "__main__":
    try:
        ende(*sys.argv[1:4])
    except Exception as e:   # the status or the kind, never what was sent
        out({"error": f"Immich hat die Anmeldungen nicht beendet ({getattr(e, 'code', '') or type(e).__name__})."}, 3)
    out({"ok": True})

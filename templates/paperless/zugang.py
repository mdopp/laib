#!/usr/bin/env python3
"""Ends a person's sign-ins at Paperless: a new random password nobody knows
ends every session (Django ties a session to it), and the app's token is
replaced by one nobody has. Documents and who owns them stay.

zugang.py <user> <email> <name>, run by laib in the hooks image once a human
approved that a resident's access ends (owner 2026-12-29; the account itself
is gone by then). The last line of stdout is {"ok": true} or {"error": "<a
German sentence>"} with exit code 3; nobody there under the name is ok."""
import base64, json, os, secrets, sys, urllib.request

E = os.environ
BASE = E.get("PAPERLESS_API", "http://127.0.0.1:8000")
ADMIN = E.get("ADMIN_USER") or "admin"


def out(obj, code=0):
    print(json.dumps(obj, ensure_ascii=False))
    sys.exit(code)


def req(method, path, who, pw, body=None):
    r = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                               headers={"Content-Type": "application/json", "Accept": "application/json",
                                        "Authorization": "Basic " + base64.b64encode(f"{who}:{pw}".encode()).decode()})
    with urllib.request.urlopen(r, timeout=30) as resp:
        return json.loads(resp.read() or b"null")


def ende(user, email, name):
    pw = E["LAIB_SECRET_PAPERLESS_ADMIN_PASSWORD"]
    u = next((u for u in req("GET", "/api/users/?page_size=1000", ADMIN, pw)["results"] if u["username"].lower() == user), None)
    if u is None or u["username"] == ADMIN:
        return
    new = secrets.token_urlsafe(32)
    req("PATCH", f"/api/users/{u['id']}/", ADMIN, pw, {"password": new})
    req("POST", "/api/profile/generate_auth_token/", u["username"], new)


if __name__ == "__main__":
    try:
        ende(*sys.argv[1:4])
    except Exception as e:   # the status or the kind, never what was sent
        out({"error": f"Paperless hat die Anmeldungen nicht beendet ({getattr(e, 'code', '') or type(e).__name__})."}, 3)
    out({"ok": True})

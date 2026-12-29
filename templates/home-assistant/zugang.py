#!/usr/bin/env python3
"""Ends a person's sign-ins at Home Assistant: switching the user off removes
all its tokens, the app's too (AuthManager.async_deactivate_user), then it is
on again, for an invitation under the same name. A password of Home
Assistant's own goes. It refuses all this for its owner, the first account.

zugang.py <user> <email> <name>, run by laib in the hooks image once a human
approved that a resident's access ends (owner 2026-12-29; the account itself
is gone by then). The last line of stdout is {"ok": true} or {"error": "<a
German sentence>"} with exit code 3; nobody there under the name is ok."""
import importlib.util, json, os, sys

E = os.environ
BASE = E.get("HA_URL", "http://127.0.0.1:8123").rstrip("/")
spec = importlib.util.spec_from_file_location("names", os.path.join(os.path.dirname(os.path.abspath(__file__)), "home-assistant-names.py"))
names = importlib.util.module_from_spec(spec)
spec.loader.exec_module(names)   # its WebSocket client, the same token


def out(obj, code=0):
    print(json.dumps(obj, ensure_ascii=False))
    sys.exit(code)


def ende(user, email, name):
    """the user is the login's; one Home Assistant made at the login through Authelia has no login, only the person's name"""
    ws = names.WS(BASE, E["LAIB_SECRET_HA_NAMES_TOKEN"])
    try:
        alle = [u for u in ws("config/auth/list") if not u.get("system_generated")]
        wer = [u for u in alle if (u.get("username") or "").lower() == user] or \
              [u for u in alle if not u.get("username") and (u.get("name") or "").lower() in (user, name.lower())]
        if len(wer) > 1:
            out({"error": f"Home Assistant kennt {len(wer)} Personen mit dem Namen {name}: dort unter Einstellungen, Personen, die richtige abschalten."}, 3)
        for u in wer:
            if u.get("username"):   # a password of Home Assistant's own would still open it
                ws("config/auth_provider/homeassistant/delete", username=u["username"])
            for on in (False, True):
                ws("config/auth/update", user_id=u["id"], is_active=on)
    finally:
        ws.close()


if __name__ == "__main__":
    try:
        ende(*sys.argv[1:4])
    except Exception as e:   # the status or the kind, never what was sent
        out({"error": f"Home Assistant hat die Anmeldungen nicht beendet ({getattr(e, 'code', '') or type(e).__name__})."}, 3)
    out({"ok": True})

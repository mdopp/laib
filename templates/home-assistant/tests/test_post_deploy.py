"""#349: home-assistant's post-deploy mints the Home Assistant tokens itself,
against a fake Home Assistant (its HTTP API and its WebSocket API).

ServiceBay onboarded Home Assistant as OSCAR_HA_ADMIN_USERNAME with a
generated OSCAR_HA_ADMIN_PASSWORD and kept one administrator token in a file
under HA's config folder that every consumer read. Here the hook onboards
(fresh box) or logs in (a box from ServiceBay, the carried password) only
when it has no administrator token that works, mints one token per consumer
and hands each back (`laib-secret:`): Homes and the check get administrator
tokens, the Automat too (HA's automation config API is admin-only), and the
Bote's `ha` tool a token of a separate non-admin user "bote"."""
import base64, hashlib, json, os, re, shutil, socket, struct, subprocess, tempfile, threading, unittest, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HOOK = Path(__file__).resolve().parent.parent / "post-deploy"
ADMIN_PW = "-ha-admin-pw-9q"
BOTE_PW = "-ha-bote-pw-3x"
ADMIN_SECRETS = ("HA_TOKEN", "HOMES_HA_TOKEN", "BOTE_AUTOMAT_HA_TOKEN")
# #591: each consumer on its own Home Assistant user, never a person's: (username, kind)
MACHINES = {"HA_TOKEN": ("laib-pruefung", "user"), "HOMES_HA_TOKEN": ("homes", "admin"),
            "BOTE_AUTOMAT_HA_TOKEN": ("bote-automat", "admin"), "BOTE_HA_TOKEN": ("bote", "user"),
            "STIMME_HA_TOKEN": ("stimme", "user"),   # the names Whisper hears: the entity registry, every user may list it
            "HA_NAMES_TOKEN": ("laib-namen", "admin"),   # #760: the spellings Whisper writes, as aliases: entity_registry/update is admin-only
            "FRAGE_HA_TOKEN": ("frage", "user")}   # the tone on a satellite: assist_satellite.announce, every user may
PASSWORDS = {"HA_CHECK_PASSWORD": "-ha-check-pw-1a", "HA_HOMES_PASSWORD": "-ha-homes-pw-2b", "HA_BOTE_AUTOMAT_PASSWORD": "-ha-automat-pw-4c",
             "HA_MUSIC_ASSISTANT_PASSWORD": "-ha-ma-pw-5d", "HA_STIMME_PASSWORD": "-ha-stimme-pw-6e",
             "HA_NAMES_PASSWORD": "-ha-names-pw-7f", "HA_FRAGE_PASSWORD": "-ha-frage-pw-8g"}
HA = {}
MA = {}


def fresh(onboarded=None):
    """onboarded: None for a fresh Home Assistant, else (username, password) of its owner"""
    HA.clear()
    HA.update(users={}, creds={}, tokens={}, names={}, codes={}, flows={}, logins=[], onboarding=set(), core={}, core_updates=0, n=0,
              entries=[], subentries={}, not_loaded=0, states={}, calls=[], ma_url="", ma_reauth=False,
              registry=[], pipelines=[], pipeline_updates=[], engines={"stt": [], "tts": []}, wyoming_up={}, reloads=[], storage=None,
              restarts=0, preferred=None, wake_words={}, intents={}, areas=[], answers={}, deleted=[], late={}, progress={}, unpack=None,
              http={"use_x_forwarded_for": True, "trusted_proxies": ["127.0.0.1/32", "::1/128"], "ip_ban_enabled": True,
                    "login_attempts_threshold": -1, "server_port": 8123, "cors_allowed_origins": ["https://cast.home-assistant.io"],
                    "created_at": "2026-08-06T18:47:33+00:00", "error": None, "error_message": None},
              http_pending=None, http_calls=[], marketplace=None)
    MA.clear()
    MA.update(tokens={"ma-tok": "laib"}, n=0, providers={}, flows={})
    if onboarded:
        uid = add_user("Owner", admin=True, owner=True)
        HA["creds"][onboarded[0]] = (onboarded[1], uid)
        HA["onboarding"] = {"user", "core_config", "analytics", "integration"}


def add_user(name, admin, owner=False):
    HA["n"] += 1
    uid = f"user{HA['n']}"
    HA["users"][uid] = {"id": uid, "name": name, "is_owner": owner, "is_active": True, "local_only": False, "system_generated": False,
                        "group_ids": ["system-admin" if admin else "system-users"]}
    return uid


def token_for(uid, long_lived, name=None):
    if long_lived and name and any(HA["names"].get(t) == (uid, name) for t in HA["tokens"]):
        raise ValueError(f"{name} already exists")   # HA: each client_name only once per user (auth/__init__.py)
    HA["n"] += 1
    t = f"{'llat' if long_lived else 'access'}-{HA['n']}-{uid}"
    HA["tokens"][t] = uid
    if long_lived:
        HA["names"][t] = (uid, name)
    return t


def is_admin(uid):
    return "system-admin" in HA["users"][uid]["group_ids"]


def save():
    """HA's .storage/core.config_entries, the data of every entry (#540: the hook finds Wyoming's host and port there)"""
    if HA["storage"]:
        Path(HA["storage"]).parent.mkdir(parents=True, exist_ok=True)
        Path(HA["storage"]).write_text(json.dumps({"version": 1, "minor_version": 5, "key": "core.config_entries",
                                                   "data": {"entries": [dict({k: v for k, v in e.items() if k != "state"}, subentries=HA["subentries"].get(e["entry_id"], []))
                                                                    for e in HA["entries"]]}}))


def save_auth(data_dir):
    """HA's .storage/auth, as HA writes it, the token values in it too (#591: the hook reads names only)"""
    path = Path(data_dir, "home-assistant", "homeassistant", ".storage", "auth")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"version": 1, "minor_version": 1, "key": "auth", "data": {
        "users": list(HA["users"].values()), "groups": [],
        "credentials": [{"id": "c-" + n, "user_id": i, "auth_provider_type": "homeassistant", "auth_provider_id": None, "data": {"username": n}}
                        for n, (_, i) in HA["creds"].items()],
        "refresh_tokens": [{"id": "rt-" + t, "user_id": u, "client_name": HA["names"][t][1], "token_type": "long_lived_access_token",
                            "token": t, "jwt_key": "k-" + t} for t, u in HA["tokens"].items() if t in HA["names"]]}}))


def hacs(data_dir, *repos):
    """HA's .storage as HACS leaves it (#528): each (update entity, repository id, domain) an
    installed integration, its update entity of the platform hacs with the repository id"""
    st = Path(data_dir, "home-assistant", "homeassistant", ".storage")
    st.mkdir(parents=True, exist_ok=True)
    (st / "core.entity_registry").write_text(json.dumps({"version": 1, "minor_version": 18, "key": "core.entity_registry", "data": {
        "entities": [{"entity_id": e, "platform": "hacs", "unique_id": r, "config_entry_id": "e-hacs"} for e, r, _ in repos], "deleted_entities": []}}))
    (st / "hacs.repositories").write_text(json.dumps({"version": "6", "minor_version": 1, "key": "hacs.repositories", "data": {
        r: {"full_name": "someone/ha-" + d, "category": "integration", "domain": d, "installed": True} for _, r, d in repos}}, indent=2))


def unpack(data_dir, domain, version, nested=False, manifest=True):
    """custom_components/<domain> as HACS unpacks it; nested: one level too deep, as HACS 2.0.5 did with
    marq24/ha-senec-v3 (the repository's custom_components/__init__.py, a dummy, on top, the integration below)"""
    base = Path(data_dir, "home-assistant", "homeassistant", "custom_components", domain)
    shutil.rmtree(base, ignore_errors=True)   # HACS removes the old version's folder first
    real = base / domain if nested else base
    real.mkdir(parents=True, exist_ok=True)
    if manifest:
        (real / "manifest.json").write_text(json.dumps({"domain": domain, "name": domain.upper(), "version": version}))
    (real / "__init__.py").write_text("# the integration\n")
    if nested:
        (base / "__init__.py").write_text('"""Dummy init so that pytest works."""\n')
    return base


def username(uid):
    return next((u for u, (_, i) in HA["creds"].items() if i == uid), None)


class FakeHA(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def reply(self, code, body=None):
        data = json.dumps(body).encode() if body is not None else b""
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def body(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.headers.get("Content-Type", "").startswith("application/x-www-form-urlencoded"):
            return dict(urllib.parse.parse_qsl(raw.decode()))
        return json.loads(raw or b"{}")

    def user(self):
        a = self.headers.get("Authorization", "")
        return HA["tokens"].get(a[7:]) if a.startswith("Bearer ") else None

    def do_GET(self):
        if self.path == "/api/websocket":
            return self.websocket()
        if self.path == "/auth/providers":
            if "user" not in HA["onboarding"]:
                return self.reply(400, {"message": "Onboarding not finished", "code": "onboarding_required"})
            return self.reply(200, {"providers": [{"type": "homeassistant", "id": None, "name": "Home Assistant Local"}]})
        if self.path == "/api/onboarding":
            if len(HA["onboarding"]) == 4:
                return self.reply(404)
            return self.reply(200, [{"step": s, "done": s in HA["onboarding"]} for s in ("user", "core_config", "analytics", "integration")])
        uid = self.user()
        if uid is None:
            return self.reply(401)
        if self.path == "/api/":
            return self.reply(200, {"message": "API running."})
        if self.path == "/api/config":   # the core config every user may read (#561)
            return self.reply(200, dict({"latitude": 32.87336, "longitude": -117.22743, "elevation": 0, "time_zone": "UTC", "country": None}, **HA["core"]))
        if self.path == "/api/config/config_entries/entry":
            return self.reply(200, [{"entry_id": "e-met", "domain": "met", "title": "Home", "state": "loaded"}]
                              + [{k: v for k, v in e.items() if k not in ("data", "token")} for e in HA["entries"]])   # every user may list them over REST, as in HA
        if self.path == "/api/states":   # every entity's state, as HA lists them (#540)
            return self.reply(200, [dict(v, entity_id=k) for k, v in HA["states"].items()])
        if self.path == "/api/states/sun.sun":
            return self.reply(200, {"entity_id": "sun.sun", "state": "above_horizon"})
        if self.path.startswith("/api/states/update."):
            eid = self.path[len("/api/states/"):]
            if HA.get("late", {}).get(eid, 0) > 0:   # #528: HA answers after a restart before HACS set its entities up
                HA["late"][eid] -= 1
                return self.reply(404, {"message": "Entity not found."})
            s = HA["states"].get(eid)
            if s and s["attributes"].get("in_progress"):   # HACS still downloads: done after "progress" more looks
                HA["progress"][eid] = HA["progress"].get(eid, 0) - 1
                if HA["progress"][eid] <= 0:
                    s["state"], s["attributes"]["in_progress"] = "off", False
                    s["attributes"]["installed_version"] = s["attributes"]["latest_version"]
                    if HA.get("unpack"):
                        HA["unpack"](eid)
            return self.reply(200, s) if s else self.reply(404)
        self.reply(404)

    def restarting(self):
        """#557: HA restarts under the hook: the connection drops without an answer, HA_RESTARTS times"""
        if HA.get("restarts", 0) > 0:
            HA["restarts"] -= 1
            self.close_connection = True
            self.connection.shutdown(socket.SHUT_RDWR)
            return True
        return False

    def do_POST(self):
        b = self.body()
        if self.path == "/api/config/config_entries/flow" and b.get("handler") == "wyoming" and self.restarting():
            return
        if self.path.startswith("/api/services/"):   # #528: update.install, homeassistant.restart
            if self.user() is None or not is_admin(self.user()):
                return self.reply(401)
            HA["calls"].append((self.path, b))
            if self.path == "/api/services/homeassistant/restart" and HA.get("refuses", 0) > 0:   # #1326: a database upgrade is in progress
                HA["refuses"] -= 1
                return self.reply(500)
            if self.path == "/api/services/select/select_option":   # HA validates the option against the select's options
                st = HA["states"].get(b["entity_id"])
                if st is None or b["option"] not in (st.get("attributes") or {}).get("options", []):
                    return self.reply(400, {"message": f"Option {b['option']} is not valid"})
                st["state"] = b["option"]
            if self.path == "/api/services/intent_script/reload" and HA.get("no_intent_script"):   # #933: HA set it up at start only
                return self.reply(400, {"message": "Service intent_script.reload not found"})
            if self.path == "/api/services/automation/reload" and HA.get("no_automation"):   # #1272: the same for a package's automation:
                return self.reply(400, {"message": "Service automation.reload not found"})
            if self.path == "/api/services/update/install" and HA.get("marketplace") is not None and self.user() not in HA["marketplace"]["accepted"]:
                return self.reply(500, {"message": "Open the Marketplace and read the warning first"})   # update.py: warning_accepted(user_id), #1209
            if self.path == "/api/services/update/install" and HA.get("install_breaks"):   # 2026-11-21: the marketplace removed the folder, then failed
                HA["install_breaks"](b["entity_id"])
                return self.reply(500, {"message": "The installed content has no usable manifest.json"})
            if self.path == "/api/services/update/install":   # HA's REST call returns while HACS still downloads (#528)
                st = HA["states"][b["entity_id"]]
                st["attributes"]["in_progress"] = True
                HA["progress"].setdefault(b["entity_id"], 1)
            return self.reply(200, [])
        if self.path == "/api/onboarding/users":
            if "user" in HA["onboarding"]:
                return self.reply(403, {"message": "User step already done"})
            uid = add_user(b["name"], admin=True, owner=True)
            HA["creds"][b["username"]] = (b["password"], uid)
            HA["onboarding"].add("user")
            HA["codes"]["code-onb"] = uid
            return self.reply(200, {"auth_code": "code-onb"})
        if self.path == "/auth/login_flow":
            HA["flows"]["flow1"] = b["client_id"]
            return self.reply(200, {"type": "form", "flow_id": "flow1", "step_id": "init"})
        if self.path.startswith("/auth/login_flow/"):
            HA["logins"].append(b["username"])
            pw, uid = HA["creds"].get(b["username"], (None, None))
            if pw is None or pw != b["password"]:
                return self.reply(200, {"type": "form", "flow_id": "flow1", "errors": {"base": "invalid_auth"}})
            HA["codes"]["code-" + uid] = uid
            return self.reply(200, {"type": "create_entry", "result": "code-" + uid})
        if self.path == "/auth/token":
            uid = HA["codes"].pop(b.get("code"), None)
            if b.get("grant_type") != "authorization_code" or uid is None:
                return self.reply(400, {"error": "invalid_request"})
            return self.reply(200, {"access_token": token_for(uid, False), "token_type": "Bearer", "refresh_token": "r", "expires_in": 1800})
        uid = self.user()
        if self.path.startswith("/api/config/config_entries/"):
            if uid is None or not is_admin(uid):
                return self.reply(401 if uid is None else 403)
            if self.path.endswith("/reload"):   # #540: an entry set up again, synchronously, as HA does
                eid = self.path.split("/")[-2]
                e = next((e for e in HA["entries"] if e["entry_id"] == eid), None)
                if e is None:
                    return self.reply(404)
                HA["reloads"].append(eid)
                up = e["domain"] == "wyoming" and e["data"]["port"] in HA["wyoming_up"]
                e["state"] = "loaded" if up else "setup_retry"
                for reg in HA["registry"]:
                    if reg["config_entry_id"] == eid:
                        HA["states"][reg["entity_id"]] = {"state": "unknown" if up else "unavailable"}
                return self.reply(200, {"require_restart": False})
            return self.config_flow(b)
        if self.path.startswith("/api/onboarding/"):
            step = self.path.rsplit("/", 1)[1]
            if uid is None or step in HA["onboarding"] or (step == "integration" and not b.get("redirect_uri")):
                return self.reply(403 if uid else 401)
            HA["onboarding"].add(step)
            return self.reply(200, {})
        self.reply(404)

    def do_DELETE(self):
        """config_entries.py ConfigManagerEntryResourceView: an administrator removes an entry"""
        uid = self.user()
        if uid is None or not is_admin(uid):
            return self.reply(401 if uid is None else 403)
        eid = self.path.rsplit("/", 1)[1]
        if not any(e["entry_id"] == eid for e in HA["entries"]):
            return self.reply(404)
        HA["entries"] = [e for e in HA["entries"] if e["entry_id"] != eid]
        self.reply(200, {"require_restart": False})

    def ecovacs_flow(self, b):
        """HA's ecovacs config flow (config_flow.py, 2026-12): user asks the mode, auth the account, country and,
        self-hosted, both URLs; a body with another key is voluptuous' 400; cannot_connect while Bumper is away"""
        form = lambda sid, fields, errors=None: self.reply(200, {"type": "form", "flow_id": "eco1", "handler": "ecovacs", "step_id": sid,
                                                                  "data_schema": [{"name": f} for f in fields], "errors": errors or {}})
        if self.path == "/api/config/config_entries/flow":
            HA["eco_step"] = "user"
            return form("user", ["mode"])
        auth = ["username", "password", "country", "override_rest_url", "override_mqtt_url"]
        if HA.get("eco_step") == "user":
            if set(b) != {"mode"} or b["mode"] not in ("cloud", "self_hosted"):
                return self.reply(400, {"message": "extra keys not allowed"})
            HA["eco_step"] = "auth"
            return form("auth", auth if b["mode"] == "self_hosted" else auth[:3])
        if set(b) != set(auth) or not b["override_rest_url"].startswith("http") or not b["override_mqtt_url"].startswith("mqtt"):
            return self.reply(400, {"message": "extra keys not allowed"})
        if not HA.get("bumper_up"):
            return form("auth", auth, {"override_mqtt_url": "cannot_connect"})
        e = {"entry_id": f"e-eco-{len(HA['entries'])}", "domain": "ecovacs", "title": b["username"], "data": b, "state": "loaded"}
        HA["entries"].append(e)
        return self.reply(200, {"type": "create_entry", "flow_id": "eco1", "result": {k: e[k] for k in ("entry_id", "domain", "title")}})

    def config_flow(self, b):
        """HA's config flows over REST, the two the Ollama integration has (2026.10):
        the entry (one step, url; title = the url) and its conversation subentry;
        CalDAV's (#495), and Music Assistant's (#526)"""
        if self.path == "/api/config/config_entries/flow" and b.get("handler") == "caldav":
            HA["flows"]["cf1"] = "caldav"
            return self.reply(200, {"type": "form", "flow_id": "cf1", "handler": "caldav", "step_id": "user"})
        if self.path == "/api/config/config_entries/flow/cf1":   # HA's caldav flow: url, username, password, verify_ssl; title = username
            if HA.get("radicale_pw") != b.get("password"):
                return self.reply(200, {"type": "form", "flow_id": "cf1", "errors": {"base": "invalid_auth"}})
            e = {"entry_id": f"e-caldav-{len(HA['entries'])}", "domain": "caldav", "title": b["username"], "data": b}
            HA["entries"].append(e)
            return self.reply(200, {"type": "create_entry", "flow_id": "cf1", "result": {k: e[k] for k in ("entry_id", "domain", "title")}})
        if b.get("handler") == "homes":
            if not HA.get("homes_da"):
                return self.reply(404, {"message": "Invalid handler specified"})
            return self.reply(200, {"type": "form", "flow_id": "ho1", "handler": "homes", "step_id": "user",
                                    "data_schema": [{"name": n} for n in ("url", "token", "aussehen", "aufraeumen") if n != HA.get("homes_alt")]})
        if self.path == "/api/config/config_entries/flow/ho1":   # Homes' own (homes custom_components/homes/config_flow.py)
            if set(b) - {"aufraeumen"} != {"url", "token", "aussehen"} or HA.get("homes_alt") in b:
                return self.reply(400, {"message": "extra keys not allowed"})
            if b["token"] != HA["homes_da"]:
                return self.reply(200, {"type": "form", "flow_id": "ho1", "errors": {"base": "cannot_connect"}})
            e = {"entry_id": f"e-homes-{len(HA['entries'])}", "domain": "homes", "title": "Homes", "data": b}
            HA["entries"].append(e)
            return self.reply(200, {"type": "create_entry", "flow_id": "ho1", "result": {k: e[k] for k in ("entry_id", "domain", "title")}})
        if b.get("handler") == "met":
            return self.reply(200, {"type": "form", "flow_id": "met1", "handler": "met", "step_id": "user"})
        if self.path == "/api/config/config_entries/flow/met1":   # HA's met flow (2026.12): location and elevation, nothing else
            if set(b) != {"location", "elevation"} or set(b["location"]) != {"latitude", "longitude"}:
                return self.reply(400, {"message": "extra keys not allowed"})
            e = {"entry_id": "e-met", "domain": "met", "title": "Met.no", "data": b}
            HA["entries"].append(e)
            HA["states"]["weather.met_no"] = {"state": "cloudy"}
            return self.reply(200, {"type": "create_entry", "flow_id": "met1", "result": {k: e[k] for k in ("entry_id", "domain", "title")}})
        if b.get("handler") == "ecovacs" or self.path.startswith("/api/config/config_entries/flow/eco"):
            return self.ecovacs_flow(b)
        if b.get("handler") == "music_assistant" or self.path.startswith("/api/config/config_entries/flow/m"):
            return self.ma_flow(b)
        if b.get("handler") == "wyoming" or self.path.startswith("/api/config/config_entries/flow/w"):
            return self.wyoming_flow(b)
        if self.path == "/api/config/config_entries/flow":
            if b.get("handler") != "ollama":
                return self.reply(400, {"message": "Invalid handler specified"})
            HA["flows"]["of1"] = "ollama"
            return self.reply(200, {"type": "form", "flow_id": "of1", "handler": "ollama", "step_id": "user"})
        if self.path == "/api/config/config_entries/flow/of1":
            url = b["url"]
            if any(e["domain"] == "ollama" and e["data"]["url"] == url for e in HA["entries"]):
                return self.reply(200, {"type": "abort", "flow_id": "of1", "reason": "already_configured"})
            e = {"entry_id": f"e-ollama-{len(HA['entries'])}", "domain": "ollama", "title": url, "data": {"url": url}}
            HA["entries"].append(e)
            save()
            return self.reply(200, {"type": "create_entry", "flow_id": "of1", "result": {k: e[k] for k in ("entry_id", "domain", "title")}})
        if self.path == "/api/config/config_entries/subentries/flow":
            eid, kind = b["handler"]
            if kind != "conversation" or not any(e["entry_id"] == eid for e in HA["entries"]):
                return self.reply(400, {"message": "Invalid handler specified"})
            if HA["not_loaded"]:
                HA["not_loaded"] -= 1
                return self.reply(200, {"type": "abort", "flow_id": "sf0", "reason": "entry_not_loaded"})
            if b.get("subentry_id"):   # config_entries.py SubentryManagerFlowIndexView: a subentry_id makes it a reconfigure
                HA["flows"]["sf2"] = (eid, b["subentry_id"])
                return self.reply(200, {"type": "form", "flow_id": "sf2", "handler": [eid, "conversation"], "step_id": "set_options"})
            HA["flows"]["sf1"] = eid
            return self.reply(200, {"type": "form", "flow_id": "sf1", "handler": [eid, "conversation"], "step_id": "set_options"})
        if self.path == "/api/config/config_entries/subentries/flow/sf2":   # ollama's set_options: async_update_and_abort
            eid, sid = HA["flows"].pop("sf2")
            sub = next(s for s in HA["subentries"][eid] if s["subentry_id"] == sid)
            if "name" in b or "model" not in b:
                return self.reply(400, {"message": "extra keys not allowed" if "name" in b else "required key not provided @ data['model']"})
            sub["data"] = b
            save()
            return self.reply(200, {"type": "abort", "flow_id": "sf2", "reason": "reconfigure_successful"})
        if self.path == "/api/config/config_entries/subentries/flow/sf1":
            eid = HA["flows"].pop("sf1")
            sub = {"subentry_id": f"s{len(HA['subentries'].get(eid, []))}", "subentry_type": "conversation", "title": b["name"],
                   "unique_id": None, "data": {k: v for k, v in b.items() if k != "name"}}
            HA["subentries"].setdefault(eid, []).append(sub)
            ent = "conversation." + b["name"].lower()   # the agent is an entity of the entry (#540: a pipeline names it)
            HA["registry"].append({"entity_id": ent, "config_entry_id": eid, "platform": "ollama", "disabled_by": None})
            HA["states"][ent] = {"state": "unknown"}
            save()
            return self.reply(200, {"type": "create_entry", "flow_id": "sf1", "title": b["name"]})
        self.reply(404)

    def wyoming_flow(self, b):
        """homeassistant/components/wyoming/config_flow.py (2026.10): one step, host and port; the title is the
        server's first program (data.py get_name); no abort for a server HA has already: a second entry"""
        if self.path == "/api/config/config_entries/flow":
            fid = f"wf{len(HA['flows'])}"
            HA["flows"][fid] = "wyoming"
            return self.reply(200, {"type": "form", "flow_id": fid, "handler": "wyoming", "step_id": "user"})
        fid = self.path.rsplit("/", 1)[1]
        if HA["flows"].pop(fid, None) != "wyoming":
            return self.reply(404)
        title = HA["wyoming_up"].get(b.get("port")) if b.get("host") == "127.0.0.1" else None
        if title is None:
            return self.reply(200, {"type": "form", "flow_id": fid, "step_id": "user", "errors": {"base": "cannot_connect"}})
        e = {"entry_id": f"e-wy-{len(HA['entries'])}", "domain": "wyoming", "title": title, "state": "loaded",
             "data": {"host": b["host"], "port": b["port"]}}
        HA["entries"].append(e)
        ent = {"faster-whisper": "stt.faster_whisper", "piper": "tts.piper", "openwakeword": "wake_word.openwakeword"}[title]
        if any(r["entity_id"] == ent for r in HA["registry"]):   # HA's second entry of one server: its entity gets _2
            ent += "_2"
        HA["registry"].append({"entity_id": ent, "config_entry_id": e["entry_id"], "platform": "wyoming", "disabled_by": None})
        HA["states"][ent] = {"state": "unknown"}
        save()
        return self.reply(200, {"type": "create_entry", "flow_id": fid, "title": title, "result": {k: e[k] for k in ("entry_id", "domain", "title")}})

    def ma_flow(self, b):
        """homeassistant/components/music_assistant/config_flow.py (2026.10): user (url) → the browser
        step auth (with `my` loaded, default_config) → the code MA's login returns → finish_auth,
        which exchanges it for HA's own long-lived MA token; a reauth goes the same way"""
        if self.path == "/api/config/config_entries/flow":
            HA["flows"]["mf1"] = "user"
            return self.reply(200, {"type": "form", "flow_id": "mf1", "handler": "music_assistant", "step_id": "user"})
        fid = self.path.rsplit("/", 1)[1]
        step = HA["flows"].get(fid)
        if step in ("user",):
            if b.get("url") != HA["ma_url"]:
                return self.reply(200, {"type": "form", "flow_id": fid, "step_id": "user", "errors": {"base": "cannot_connect"}})
            if any(e["domain"] == "music_assistant" for e in HA["entries"]):
                return self.reply(200, {"type": "abort", "flow_id": fid, "reason": "already_configured"})
        if step in ("user", "reauth_confirm"):
            HA["flows"][fid] = "auth"
            return self.reply(200, {"type": "external", "flow_id": fid, "step_id": "auth", "url": HA["ma_url"] + "/login?return_url=x"})
        if step == "auth":
            if b.get("code") not in MA["tokens"]:
                return self.reply(200, {"type": "abort", "flow_id": fid, "reason": "auth_error"})
            HA["flows"][fid] = ("finish_auth", b["code"])
            return self.reply(200, {"type": "external_done", "flow_id": fid, "step_id": "finish_auth"})
        if isinstance(step, tuple):
            del HA["flows"][fid]
            MA["n"] += 1
            own = f"ma-ha-{MA['n']}"   # HA's own long-lived MA token, made with the code (create_long_lived_token)
            MA["tokens"][own] = MA["tokens"][step[1]]
            if fid == "mr1":
                HA["ma_reauth"] = False
                next(e for e in HA["entries"] if e["domain"] == "music_assistant").update(state="loaded", token=own)
                return self.reply(200, {"type": "abort", "flow_id": fid, "reason": "reauth_successful"})
            HA["entries"].append({"entry_id": "e-ma", "domain": "music_assistant", "title": "Music Assistant", "state": "loaded", "token": own})
            return self.reply(200, {"type": "create_entry", "flow_id": fid, "result": {"entry_id": "e-ma"}})
        self.reply(404)

    # --- the WebSocket API, as Home Assistant speaks it ---------------------
    def websocket(self):
        key = self.headers["Sec-WebSocket-Key"]
        accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        self.send_response(101)
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", accept)
        self.end_headers()
        self.wfile.flush()
        self.ws_send({"type": "auth_required", "ha_version": "2026.10.2"})
        msg = self.ws_recv()
        token = msg.get("access_token")
        uid = HA["tokens"].get(token)
        if msg.get("type") != "auth" or uid is None:
            self.ws_send({"type": "auth_invalid", "message": "Invalid access token or password"})
            return
        self.ws_send({"type": "auth_ok", "ha_version": "2026.10.2"})
        self.ws_send({"type": "event", "event": {"noise": "an event between results"}})   # the client reads past it
        while True:
            try:
                msg = self.ws_recv()
            except (ConnectionError, ValueError, struct.error):  # the client hung up
                return
            if msg is None:
                return
            self.ws_send(self.ws_command(uid, msg, token))

    def ws_command(self, uid, m, current=None):
        t, i = m["type"], m["id"]
        ok = lambda r=None: {"id": i, "type": "result", "success": True, "result": r}
        err = lambda code, text: {"id": i, "type": "result", "success": False, "error": {"code": code, "message": text}}
        if t == "auth/long_lived_access_token":
            try:
                return ok(token_for(uid, True, m["client_name"]))
            except ValueError:
                return err("unknown_error", "Unknown error")   # what HA answers
        if t == "auth/current_user":   # every user may ask who they are; is_admin is the owner or the admin group (auth/models.py)
            u = HA["users"][uid]
            return ok({"id": uid, "name": u["name"], "is_owner": u["is_owner"], "is_admin": u["is_owner"] or is_admin(uid)})
        if t == "auth/refresh_tokens":
            return ok([{"id": "rt-" + tok, "client_name": HA["names"][tok][1], "type": "long_lived_access_token", "is_current": tok == current}
                       for tok in HA["tokens"] if tok in HA["names"] and HA["names"][tok][0] == uid])
        if t == "auth/delete_refresh_token":
            tok = m["refresh_token_id"][3:]
            if HA["names"].get(tok, (None,))[0] != uid:
                return err("invalid_token_id", "Received invalid token")
            del HA["tokens"][tok], HA["names"][tok]
            return ok()
        # every user may read these (HA: no require_admin; the check's token is no administrator)
        if t == "config/entity_registry/list":
            return ok(HA["registry"])
        if t == "get_states":
            return ok([dict(v, entity_id=k) for k, v in HA["states"].items()])
        if t == "config/entity_registry/get_entries":   # extended_dict: aliases with None for the entity's own name (2026.10)
            return ok({e: next(({"aliases": r.get("aliases", [])} for r in HA["registry"] if r["entity_id"] == e), None) for e in m["entity_ids"]})
        if t == "config/entity_registry/update":   # @require_admin (config/entity_registry.py)
            if not is_admin(uid):
                return err("unauthorized", "Unauthorized")
            r = next(r for r in HA["registry"] if r["entity_id"] == m["entity_id"])
            r["aliases"] = m["aliases"]
            HA.setdefault("alias_updates", []).append((username(uid), m["entity_id"], m["aliases"]))
            return ok({"entity_entry": r})
        if t == "assist_pipeline/pipeline/list":
            pref = HA["preferred"] or (HA["pipelines"][0]["id"] if HA["pipelines"] else None)
            return ok({"pipelines": HA["pipelines"], "preferred_pipeline": pref})
        if t == "wake_word/info":   # wake_word/__init__.py: the engine's models, {id, name, phrase}
            if m["entity_id"] not in HA["wake_words"]:
                return err("not_found", "Entity not found")
            return ok({"wake_words": [{"id": w, "name": w, "phrase": None} for w in HA["wake_words"][m["entity_id"]]]})
        if t == "conversation/agent/homeassistant/debug":   # conversation/http.py: recognized, never executed
            return ok({"results": [HA["intents"].get(((m.get("language") or "").split("-")[0], s)) for s in m["sentences"]]})
        if t == "config/area_registry/list":
            return ok(HA["areas"])
        if t == "conversation/process":   # conversation/http.py: the agent answers; any user may ask
            HA.setdefault("processed", []).append((m.get("agent_id"), m.get("text")))
            local, speech = HA["answers"].get(m.get("text"), (None, ""))
            again = speech.endswith("?")   # chat_log.continue_conversation
            return ok({"response": {"response_type": "error" if local is None else "query_answer", "speech": {"plain": {"speech": speech}}},
                       "conversation_id": "c1", "continue_conversation": again})
        if t == "config/auth_provider/homeassistant/change_password":   # the login's owner, with the current one
            name = username(uid)
            if not name or HA["creds"][name][0] != m["current_password"]:
                return err("invalid_current_password", "Invalid current password")
            HA["creds"][name] = (m["new_password"], uid)
            return ok()
        if not is_admin(uid):
            return err("unauthorized", "Unauthorized")
        if t.startswith("marketplace/") and HA.get("marketplace") is not None:   # @require_admin (marketplace/websocket/__init__.py)
            mp = HA["marketplace"]
            if t == "marketplace/info":   # warning_accepted: this user's acceptance of the current WARNING_VERSION
                return ok({"stage": "running", "warning_accepted": uid in mp["accepted"]})
            if t == "marketplace/warning/accept":
                if mp.get("refuse"):
                    return err("home_assistant_error", mp["refuse"])
                mp["accepted"].add(uid)
                mp["accepts"].append(username(uid))
                return ok()
        if t == "config/auth/list":
            return ok([dict(u, username=username(u["id"])) for u in HA["users"].values()])
        if t == "config/auth/create":
            nid = add_user(m["name"], admin="system-admin" in (m.get("group_ids") or []))
            return ok({"user": dict(HA["users"][nid], username=None)})
        if t == "config/auth/delete":   # @require_admin; the user's tokens and credentials go with it
            HA["users"].pop(m["user_id"])
            HA["tokens"] = {k: v for k, v in HA["tokens"].items() if v != m["user_id"]}
            HA["creds"] = {k: v for k, v in HA["creds"].items() if v[1] != m["user_id"]}
            HA["deleted_users"] = HA.get("deleted_users", []) + [m["user_id"]]
            return ok()
        if t == "config/auth/update":
            HA["users"][m["user_id"]]["group_ids"] = m["group_ids"]
            return ok({"user": HA["users"][m["user_id"]]})
        if t == "config/auth_provider/homeassistant/create":
            if username(m["user_id"]):
                return err("credentials_exist", "User already has credentials for this provider")
            HA["creds"][m["username"]] = (m["password"], m["user_id"])
            return ok()
        if t == "config/auth_provider/homeassistant/admin_change_password":
            if not HA["users"][uid]["is_owner"]:
                return err("unauthorized", "Unauthorized")
            name = username(m["user_id"])
            HA["creds"][name] = (m["password"], m["user_id"])
            return ok()
        if t == "config_entries/flow/progress":
            return ok([{"flow_id": "mr1", "handler": "music_assistant", "step_id": "reauth_confirm", "context": {"source": "reauth"}}]
                      if HA.get("ma_reauth") else [])
        if t == "config_entries/subentries/list":
            return ok([{k: v for k, v in sub.items() if k != "data"} for sub in HA["subentries"].get(m["entry_id"], [])])
        if t == "assist_pipeline/pipeline/create":   # PIPELINE_FIELDS: every field but prefer_local_intents required
            fields = {k: v for k, v in m.items() if k not in ("id", "type")}
            need = {"conversation_engine", "conversation_language", "language", "name", "stt_engine", "stt_language", "tts_engine",
                    "tts_language", "tts_voice", "wake_word_entity", "wake_word_id"}
            if not need <= set(fields):
                return err("invalid_format", f"missing {sorted(need - set(fields))}")
            HA["n"] += 1
            p = dict(fields, id=f"p-new-{HA['n']}")
            HA["pipelines"].append(p)
            HA["pipeline_updates"].append(("create", p["id"]))
            for st in HA["states"].values():   # an Assist satellite's pipeline select lists every pipeline by name (esphome select.py)
                if st.get("pipeline_select"):
                    st["attributes"]["options"] = ["preferred"] + [x["name"] for x in HA["pipelines"]]
            return ok(p)
        if t == "assist_pipeline/pipeline/delete":
            if m["pipeline_id"] == (HA["preferred"] or HA["pipelines"][0]["id"]):
                return err("home_assistant_error", f"Item {m['pipeline_id']} preferred.")
            HA["pipelines"] = [p for p in HA["pipelines"] if p["id"] != m["pipeline_id"]]
            HA["deleted"].append(m["pipeline_id"])
            HA["pipeline_updates"].append(("delete", m["pipeline_id"]))
            return ok()
        if t == "assist_pipeline/pipeline/set_preferred":
            HA["preferred"] = m["pipeline_id"]
            HA["pipeline_updates"].append(("preferred", m["pipeline_id"]))
            return ok()
        if t == "assist_pipeline/pipeline/update":   # PIPELINE_FIELDS, every one required as in HA
            fields = {k: v for k, v in m.items() if k not in ("id", "type", "pipeline_id")}
            p = next((p for p in HA["pipelines"] if p["id"] == m["pipeline_id"]), None)
            if p is None or set(fields) != set(p) - {"id"}:
                return err("invalid_format", f"fields {sorted(fields)}")
            p.update(fields)
            HA["pipeline_updates"].append(m["pipeline_id"])
            return ok(p)
        if t in ("stt/engine/list", "tts/engine/list"):
            kind = t.split("/")[0]
            lang = m.get("language") or ""
            return ok({"providers": [dict(x, supported_languages=[l for l in x["supported_languages"] if l.split("_")[0].split("-")[0] == lang])
                                     for x in HA["engines"][kind]]})
        if t == "get_config":   # core state: http/config/configure refuses before RUNNING (the box, 2026-10-26)
            if HA.get("not_running", 0) > 0:
                HA["not_running"] -= 1
                return ok({"state": "NOT_RUNNING"})
            return ok({"state": "RUNNING"})
        if t.startswith("http/config"):   # HA 2026.8's HTTP config store (#703; ServiceBay #2573 drove the same commands)
            HA["http_calls"].append(t)
            if not is_admin(uid):
                return err("unauthorized", "admin only")
            if t == "http/config":
                return ok({"stable": HA["http"], "pending": HA["http_pending"], "active_config_type": "pending" if HA["http_pending"] else "stable"})
            if t == "http/config/configure":
                if HA.get("not_running", 0) > 0:
                    return err("home_assistant_error", "The HTTP configuration can only be changed while Home Assistant is running, current state: NOT_RUNNING")
                if HA.get("http_refuse"):
                    return err("home_assistant_error", "refused")
                if set(m["config"]) & {"created_at", "error", "error_message"}:
                    return err("invalid_format", "extra keys not allowed")   # HTTP_STORAGE_SCHEMA
                HA["http_pending"] = m["config"]
                return ok({"restart": True})
            if t == "http/config/promote" and HA["http_pending"]:
                HA["http"], HA["http_pending"] = dict(HA["http_pending"], created_at="now"), None
                return ok()
        if t == "config/core/update":
            HA["core"].update({k: v for k, v in m.items() if k not in ("id", "type")})
            HA["core_updates"] += 1
            return ok()
        return err("unknown_command", t)

    def ws_send(self, obj):
        data = json.dumps(obj).encode()
        n = len(data)
        head = bytes([0x81, n]) if n < 126 else bytes([0x81, 126]) + struct.pack(">H", n) if n < 65536 else bytes([0x81, 127]) + struct.pack(">Q", n)
        self.wfile.write(head + data)
        self.wfile.flush()

    def ws_recv(self):
        b0, b1 = self.rfile.read(2)
        if b0 & 0x0F == 8:
            return None
        if not b1 & 0x80:
            raise AssertionError("a client frame must be masked (RFC 6455 5.1)")
        n = b1 & 0x7F
        if n == 126:
            n = struct.unpack(">H", self.rfile.read(2))[0]
        elif n == 127:
            n = struct.unpack(">Q", self.rfile.read(8))[0]
        mask = self.rfile.read(4)
        data = bytes(c ^ mask[k % 4] for k, c in enumerate(self.rfile.read(n)))
        return json.loads(data)


class Hook(unittest.TestCase):
    def setUp(self):
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeHA)
        self.srv.daemon_threads = True
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.shutdown)

    def run_hook(self, tokens=None, user="laib", password=ADMIN_PW, bote_password=BOTE_PW, frage="http://127.0.0.1:1", install="", ma="http://127.0.0.1:1",
                 stimme=(1, 1, 1), data_dir="", zuhause=None, wait="60", voice=None, extra=None, firmware=""):
        HA["ma_url"] = ma
        env = {"PATH": os.environ["PATH"], "LAIB_DOMAIN": "box.test", "LAIB_TZ": "Europe/Berlin", "FRAGE_URL": frage, "HA_RETRY_SECONDS": "0.1", "HA_WAIT_SECONDS": wait, "HA_INSTALL": install, "HA_FIRMWARE": firmware,
               "MA_URL": ma, "LAIB_DATA_DIR": data_dir or "/nonexistent",
               "STIMME_WHISPER_PORT": str(stimme[0]), "STIMME_PIPER_PORT": str(stimme[1]), "STIMME_WAKEWORD_PORT": str(stimme[2]),
               "STIMME_WAKES_PORT": "1",   # no stimme-wakes unless a test gives it a port
               "HA_URL": f"http://127.0.0.1:{self.srv.server_port}", "HA_ADMIN_USER": user,
               "LAIB_SECRET_HA_ADMIN_PASSWORD": password, "LAIB_SECRET_HA_BOTE_PASSWORD": bote_password}
        env.update({"LAIB_SECRET_" + k: v for k, v in PASSWORDS.items()})
        if data_dir:
            save_auth(data_dir)
        for name, value in (tokens or {}).items():
            env["LAIB_SECRET_" + name] = value
        env.update(zuhause or {})
        env.update(voice or {})
        env.update(extra or {})
        p = subprocess.run([str(HOOK)], env=env, capture_output=True, text=True, timeout=60)
        handed = dict(l[len("laib-secret: "):].split("=", 1) for l in p.stdout.splitlines() if l.startswith("laib-secret: "))
        rest = "\n".join(l for l in (p.stdout + "\n" + p.stderr).splitlines() if not l.startswith("laib-secret: "))
        for value in list(handed.values()) + list((tokens or {}).values()) + [password, bote_password] + list(PASSWORDS.values()) + list(HA["tokens"]):
            if value:
                self.assertNotIn(value, rest, "a token or a password in the hook's log (#214)")
        return p, handed, rest

    def kind(self, token):
        uid = HA["tokens"].get(token)
        return None if uid is None else ("admin" if is_admin(uid) else "user")

    def assertOnItsOwnUser(self, handed):
        """#591: each handed token a long-lived one of its consumer's own user, of its kind"""
        for name, tok in handed.items():
            if name in MACHINES:
                self.assertEqual((username(HA["tokens"].get(tok)), self.kind(tok)), MACHINES[name], name)
                self.assertTrue(tok.startswith("llat-"), f"{name} is a short-lived session, not a long-lived token")


class PostDeploy(Hook):

    def test_a_fresh_home_assistant_is_onboarded_and_every_token_minted(self):
        fresh()
        p, handed, log = self.run_hook()
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(HA["onboarding"], {"user", "core_config", "analytics", "integration"}, "onboarding left half done")
        self.assertEqual(HA["creds"]["laib"][0], ADMIN_PW)
        self.assertEqual(HA["core"].get("time_zone"), "Europe/Berlin")
        self.assertEqual(set(handed), set(MACHINES))
        self.assertOnItsOwnUser(handed)
        self.assertEqual(len({handed[n] for n in handed}), 7, "one token per consumer, each revocable on its own")
        laib = HA["creds"]["laib"][1]
        self.assertFalse([n for t, n in HA["names"].items() if n[0] == laib], "a consumer's token on the administrator's own user (#591)")
        self.assertEqual({HA["users"][i]["name"] for _, i in HA["creds"].values()}, {"Laib", "Laib-Prüfung", "Homes", "Bote-Automat", "Bote", "Stimme", "Frage", "Laib-Namen"})
        bote = HA["tokens"][handed["BOTE_HA_TOKEN"]]
        self.assertEqual(self.kind(handed["BOTE_HA_TOKEN"]), "user", "the Bote's token must not be an administrator's")
        self.assertEqual((username(bote), HA["users"][bote]["group_ids"]), ("bote", ["system-users"]))
        self.assertEqual(HA["creds"]["bote"][0], BOTE_PW)

    def test_working_tokens_are_kept_and_nobody_logs_in(self):
        fresh()
        _, handed, _ = self.run_hook()
        HA["logins"].clear()
        p, again, log = self.run_hook(tokens=handed)
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(again, {}, "a working token was replaced")
        self.assertEqual(HA["logins"], [], "logged in although every token works")

    def test_a_revoked_token_is_replaced_with_the_admin_token_that_still_works(self):
        fresh()
        _, handed, _ = self.run_hook()
        del HA["tokens"][handed["HOMES_HA_TOKEN"]], HA["tokens"][handed["BOTE_HA_TOKEN"]]
        HA["logins"].clear()
        p, again, log = self.run_hook(tokens=handed, password="")
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(set(again), {"HOMES_HA_TOKEN", "BOTE_HA_TOKEN"})
        self.assertOnItsOwnUser(again)
        self.assertEqual(HA["logins"], ["homes", "bote"], "the administrator logged in although an administrator token works")

    def test_a_secret_lost_while_ha_still_holds_its_token_by_name_is_replaced(self):
        # HA keeps one long-lived token per name and user: Laib lost HA_TOKEN (or it was set to junk),
        # HA still has "laib: home-assistant-check"; the old one goes, a new one is minted
        fresh()
        _, handed, _ = self.run_hook()
        tokens = dict(handed, HA_TOKEN="junk")
        p, again, log = self.run_hook(tokens=tokens)
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(set(again), {"HA_TOKEN"})
        self.assertOnItsOwnUser(again)
        self.assertNotIn(handed["HA_TOKEN"], HA["tokens"], "the old token of that name is still valid in HA")
        self.assertEqual(self.kind(handed["HOMES_HA_TOKEN"]), "admin", "another consumer's token was revoked")

    def test_a_box_from_servicebay_logs_in_as_its_admin_and_the_bote_stays_no_admin(self):
        # ServiceBay onboarded as oscar; the owner once pasted an administrator's token as BOTE_HA_TOKEN,
        # and a "bote" user exists that someone made an administrator
        fresh(onboarded=("oscar", ADMIN_PW))
        owner = next(iter(HA["users"]))
        pasted = token_for(owner, True)
        bote = add_user("Bote", admin=True)
        HA["creds"]["bote"] = ("an old password", bote)
        p, handed, log = self.run_hook(tokens={"BOTE_HA_TOKEN": pasted}, user="oscar")
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(HA["logins"][0], "oscar")
        self.assertEqual(set(handed), set(MACHINES) | {"HA_RETIRED_TOKENS"}, "the pasted admin token stayed the Bote's")
        self.assertEqual(HA["tokens"][handed["BOTE_HA_TOKEN"]], bote, "a second Bote user instead of the one there")
        self.assertEqual(HA["users"][bote]["group_ids"], ["system-users"])
        self.assertOnItsOwnUser(handed)
        self.assertIn(pasted, HA["tokens"], "the owner's own token was revoked: not Laib's to take")
        p, again, log = self.run_hook(tokens=dict(handed, BOTE_HA_TOKEN=handed["BOTE_HA_TOKEN"]), user="oscar")
        self.assertEqual((p.returncode, again), (0, {"HA_RETIRED_TOKENS": ""}), log)
        self.assertIn(pasted, HA["tokens"], "a token Laib did not mint was revoked once the Bote's own one worked")
        self.assertIn("not one Laib minted", log)

    def test_an_old_box_moves_each_token_to_its_own_user_and_revokes_the_old_one_only_after(self):
        # #591: #349 minted HA_TOKEN, HOMES_HA_TOKEN and BOTE_AUTOMAT_HA_TOKEN on the administrator,
        # a person's user: every Homes action showed in HA's logbook as that person
        owner, old = old_box()
        p, handed, log = self.run_hook(tokens=old)
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(set(handed), {"HA_TOKEN", "HOMES_HA_TOKEN", "BOTE_AUTOMAT_HA_TOKEN", "STIMME_HA_TOKEN", "HA_NAMES_TOKEN", "FRAGE_HA_TOKEN", "HA_RETIRED_TOKENS"}, log)
        self.assertOnItsOwnUser(handed)
        for name, tok in old.items():
            self.assertIn(tok, HA["tokens"], f"the old {name} revoked before its consumer had the new one")
        # laib stored the hand-back and re-applies the consumers, then home-assistant with what it stored
        stored = dict(old, **handed)
        HA["logins"].clear()
        p, again, log = self.run_hook(tokens=stored)
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(again, {"HA_RETIRED_TOKENS": ""}, "a verified token was replaced, or the old ones are still held")
        for name, tok in old.items():
            if name != "BOTE_HA_TOKEN":   # on the Bote's own user already
                self.assertNotIn(tok, HA["tokens"], f"the old {name} still works on the owner's user")
        self.assertEqual([n for t, n in HA["names"].items() if n[0] == owner], [], "a Laib token left on the owner's user")
        self.assertIn('the old token "laib: homes" revoked', log)
        self.assertEqual(HA["logins"], [], "logged in although every token works")
        p, third, log = self.run_hook(tokens=dict(stored, **again))
        self.assertEqual((p.returncode, third), (0, {}), "a third run changed something: " + log)

    def test_an_old_token_stays_while_its_successor_does_not_work(self):
        owner, old = old_box()
        _, handed, _ = self.run_hook(tokens=old)
        del HA["tokens"][handed["HOMES_HA_TOKEN"]]   # the new one refused (revoked by hand) before it was verified
        p, again, log = self.run_hook(tokens=dict(old, **handed))
        self.assertEqual(p.returncode, 0, log)
        self.assertIn(old["HOMES_HA_TOKEN"], HA["tokens"], "the old token went although its successor never worked")
        self.assertNotIn(old["HA_TOKEN"], HA["tokens"])
        self.assertOnItsOwnUser({"HOMES_HA_TOKEN": again["HOMES_HA_TOKEN"]})
        self.assertTrue(again.get("HA_RETIRED_TOKENS", "").startswith("HOMES_HA_TOKEN="), "the old one forgotten")
        _, last, log = self.run_hook(tokens={**old, **handed, **again})
        self.assertNotIn(old["HOMES_HA_TOKEN"], HA["tokens"], log)
        self.assertEqual(last, {"HA_RETIRED_TOKENS": ""})

    def test_whoever_else_is_in_home_assistant_is_listed_and_nothing_is_deleted(self):
        # #591 point 4: users from before (a ServiceBay admin with its bridge token, a second user
        # of the owner's name) are the owner's decision; the hook names them, never their tokens' values
        owner, old = old_box()
        legacy = add_user("Legacy Admin", admin=True)
        HA["creds"]["legacy"] = ("x", legacy)
        secret = token_for(legacy, True, "legacy-bridge")
        add_user("Owner", admin=False)
        users = len(HA["users"])
        with tempfile.TemporaryDirectory() as d:
            p, handed, log = self.run_hook(tokens=old, data_dir=d)
            self.assertEqual(p.returncode, 0, log)
            self.assertIn("not Laib's", log)
            self.assertIn("„Legacy Admin“ (administrator): „legacy-bridge“", log)
            self.assertIn("„Owner“ (owner, HA_ADMIN_USER): „laib: home-assistant-check“", log, "Laib's old token names on a person's user are not named")
            self.assertEqual(log.count("„Owner“"), 2, "the second user of that name is not listed")
            self.assertNotIn("Homes“", log, "Laib's own users listed as strangers")
            self.assertNotIn(secret, log)
            self.assertNotIn("k-" + secret, log)
        self.assertEqual(len(HA["users"]), users + 6, "a user deleted, or more than Laib-Prüfung, Homes, Bote-Automat, Stimme, Frage and Laib-Namen added")
        self.assertIn(secret, HA["tokens"])

    def test_a_rotation_changes_the_admin_password_in_home_assistant_and_hands_it_back(self):
        # #665: the password carried from ServiceBay, rotated: HA takes the new one, and only then does Laib
        fresh(onboarded=("oscar", ADMIN_PW))
        new = "-ha-admin-rotated-665"
        p, handed, log = self.run_hook(user="oscar", extra={"LAIB_ROTATE_HA_ADMIN_PASSWORD": new})
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(handed.get("HA_ADMIN_PASSWORD"), new, log)
        self.assertEqual(HA["creds"]["oscar"][0], new, "Home Assistant still has the old one")
        self.assertNotIn(new, log)
        # a second run (the session died before laib stored it): HA has it already, it is only handed back
        p, again, log = self.run_hook(user="oscar", extra={"LAIB_ROTATE_HA_ADMIN_PASSWORD": new})
        self.assertEqual((p.returncode, again.get("HA_ADMIN_PASSWORD")), (0, new), log)
        # the rollback: the old value handed over as the new one, from the new one Laib now holds
        p, back, log = self.run_hook(user="oscar", password=new, extra={"LAIB_ROTATE_HA_ADMIN_PASSWORD": ADMIN_PW})
        self.assertEqual((p.returncode, back.get("HA_ADMIN_PASSWORD"), HA["creds"]["oscar"][0]), (0, ADMIN_PW, ADMIN_PW), log)

    def test_a_rotation_without_a_working_login_keeps_the_old_one(self):
        fresh(onboarded=("oscar", "changed in the app"))
        p, handed, log = self.run_hook(user="oscar", extra={"LAIB_ROTATE_HA_ADMIN_PASSWORD": "-ha-admin-rotated-665"})
        self.assertNotEqual(p.returncode, 0)
        self.assertNotIn("HA_ADMIN_PASSWORD", handed)
        self.assertIn("NOT rotated", log)
        self.assertEqual(HA["creds"]["oscar"][0], "changed in the app")

    def test_no_admin_login_and_no_token_is_red_and_says_what_to_set(self):
        fresh(onboarded=("oscar", "the real one"))
        p, handed, log = self.run_hook(user="oscar")
        self.assertNotEqual(p.returncode, 0)
        self.assertEqual(handed, {})
        self.assertIn("laib secret set HA_ADMIN_PASSWORD", log)
        self.assertIn("HA_ADMIN_USER", log)


def old_box():
    """a box from before #591: #349 minted the check's, Homes's and the Automat's tokens on the
    administrator, the owner's own user; the Bote has its own user already"""
    fresh(onboarded=("laib", ADMIN_PW))
    owner = next(iter(HA["users"]))
    old = {n: token_for(owner, True, label) for n, label in (("HA_TOKEN", "laib: home-assistant-check"), ("HOMES_HA_TOKEN", "laib: homes"),
                                                              ("BOTE_AUTOMAT_HA_TOKEN", "laib: bote-automat"))}
    bote = add_user("Bote", admin=False)
    HA["creds"]["bote"] = (BOTE_PW, bote)
    old["BOTE_HA_TOKEN"] = token_for(bote, True, "laib: bote")
    return owner, old


def fake_frage():
    """Frage's Ollama face (#491): the model list the integration's config flow reads"""
    class F(BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps({"models": [{"name": "frage", "model": "frage"}]} if self.path == "/api/tags" else {}).encode()
            self.send_response(200 if self.path == "/api/tags" else 404)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    srv = ThreadingHTTPServer(("127.0.0.1", 0), F)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


class FrageAgent(Hook):
    """#491: Frage as Assist's conversation agent. HA 2026.10 has no built-in
    integration for an OpenAI server with its own URL; its Ollama integration
    takes any URL, and Frage speaks Ollama's /api/tags and /api/chat — the
    path Solaris's post-deploy took for conversation.solaris."""

    def setUp(self):
        super().setUp()
        self.frage = fake_frage()
        self.addCleanup(self.frage.shutdown)
        self.url = f"http://127.0.0.1:{self.frage.server_port}"

    def ollama(self):
        return [e for e in HA["entries"] if e["domain"] == "ollama"]

    def test_frage_is_wired_as_a_conversation_agent_once(self):
        fresh()
        HA["not_loaded"] = 1   # a fresh entry loads asynchronously: the subentry flow aborts until it has
        p, handed, log = self.run_hook(frage=self.url)
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual([e["data"]["url"] for e in self.ollama()], [self.url])
        subs = HA["subentries"][self.ollama()[0]["entry_id"]]
        self.assertEqual([(s["subentry_type"], s["title"], s["data"]["model"]) for s in subs], [("conversation", "Frage", "frage")])
        self.assertNotIn("llm_hass_api", subs[0]["data"], "Frage runs no HA tools: HA's own intents answer commands")
        self.assertIn("Geräte: {{", subs[0]["data"]["prompt"], "Frage is not told the devices' names (#760)")
        HA["logins"].clear()
        p, _, log = self.run_hook(tokens=handed, frage=self.url)
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(len(self.ollama()), 1, "a second Ollama entry for Frage")
        self.assertEqual(len(HA["subentries"][self.ollama()[0]["entry_id"]]), 1, "a second Frage agent")
        self.assertEqual(HA["logins"], [], "logged in although every token works")

    def test_an_entry_from_before_gets_its_agent(self):
        # the owner added the Ollama integration for Frage by hand, without an agent
        fresh()
        HA["entries"].append({"entry_id": "e-hand", "domain": "ollama", "title": self.url, "data": {"url": self.url}})
        p, _, log = self.run_hook(frage=self.url)
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(len(self.ollama()), 1)
        self.assertEqual([s["title"] for s in HA["subentries"]["e-hand"]], ["Frage"])

    def agent_on_disk(self, prompt):
        """an agent Frage from before #760, as HA keeps it in .storage (the hook reads its data there)"""
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        HA["storage"] = os.path.join(self.tmp.name, "home-assistant", "homeassistant", ".storage", "core.config_entries")
        HA["entries"].append({"entry_id": "e-f", "domain": "ollama", "title": self.url, "data": {"url": self.url}})
        HA["subentries"]["e-f"] = [{"subentry_id": "s0", "subentry_type": "conversation", "title": "Frage", "unique_id": None,
                                    "data": {"model": "frage", "prompt": prompt, "keep_alive": -1}}]
        save()

    def test_an_agent_with_laibs_old_prompt_learns_the_devices_names(self):
        # #760: a device command HA's intents missed reaches Frage; the prompt's „Geräte:“ line is how it
        # names the nearest ones. HA renders the prompt as a template, so the names are HA's, each request
        fresh()
        self.agent_on_disk("Antworte kurz, auf Deutsch, zum Vorlesen.")
        p, handed, log = self.run_hook(frage=self.url, data_dir=self.tmp.name)
        self.assertEqual(p.returncode, 0, log)
        sub = HA["subentries"]["e-f"][0]
        self.assertIn("Geräte: {{ states", sub["data"]["prompt"], log)
        self.assertEqual((sub["data"]["model"], sub["data"]["keep_alive"]), ("frage", -1), "the reconfigure lost the agent's other settings")
        self.assertNotIn("llm_hass_api", sub["data"], "with an LLM API HA hands GetState and media to the agent, not its intents")
        self.assertIn("Frage's prompt", log)
        HA["flows"].clear()
        p, _, log = self.run_hook(tokens=handed, frage=self.url, data_dir=self.tmp.name)
        self.assertNotIn("sf2", HA["flows"], "reconfigured again although the prompt is set")
        self.assertIn("conversation agent Frage is there", log)

    # Ablauf L-47
    def test_the_prompt_of_760_learns_the_asking_satellite(self):
        # Frage judges only a sentence from a satellite and plays its tone there: HA renders the
        # device into the prompt's third line (llm_context.device_id, empty when typed)
        fresh()
        self.agent_on_disk("Antworte kurz, auf Deutsch, zum Vorlesen.\n"
                           "Geräte: {{ states | selectattr('domain', 'in', ['light', 'switch', 'fan', 'cover', 'climate', 'media_player', "
                           "'lock', 'vacuum', 'valve', 'scene']) | map(attribute='name') | join('; ') }}")
        p, handed, log = self.run_hook(frage=self.url, data_dir=self.tmp.name)
        self.assertEqual(p.returncode, 0, log)
        prompt = HA["subentries"]["e-f"][0]["data"]["prompt"]
        line, clock = prompt.rsplit("\n", 2)[1:]
        # Ablauf L-221: the house's clock is the last line, weekday, date, time
        self.assertTrue(clock.startswith("Jetzt: {{ ['Montag'") and clock.endswith("{{ now().strftime('%d.%m.%Y, %H:%M') }} Uhr"), clock)
        self.assertTrue(line.startswith("Satellit: {% set d = llm_context.device_id %}"), prompt)
        # a phone's voice request carries a device too, but no satellite: no gate there, it could hear no tone
        self.assertIn("device_entities(d) | select('match', 'assist_satellite[.]')", line)
        self.assertTrue(line.endswith("else '' }}"), line)
        self.assertIn("Geräte: {{ states", prompt)

    def test_an_owners_own_prompt_stays(self):
        fresh()
        self.agent_on_disk("Sei freundlich.")
        p, _, log = self.run_hook(frage=self.url, data_dir=self.tmp.name)
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(HA["subentries"]["e-f"][0]["data"]["prompt"], "Sei freundlich.")
        self.assertIn("the owner's", log)

    def test_without_frage_nothing_is_wired_and_the_apply_stays_green(self):
        fresh()
        p, _, log = self.run_hook()   # FRAGE_URL answers nothing
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(self.ollama(), [])
        self.assertIn("laib add frage", log, "the hook does not say how Frage becomes the agent")

    def test_the_weather_comes_once_and_for_a_rough_place(self):   # owner 2026-12-29, Ablauf L-227
        fresh()
        ort = {"ZUHAUSE_LATITUDE": "50.123456", "ZUHAUSE_LONGITUDE": "8.654321", "ZUHAUSE_ELEVATION": "95"}
        met = lambda: [e["data"] for e in HA["entries"] if e["domain"] == "met"]
        p, handed, log = self.run_hook(extra=ort)
        self.assertEqual((p.returncode, met()), (0, []), "without the owner's yes nobody is asked")
        p, _, log = self.run_hook(tokens=handed, extra={"WETTER": "on"})
        self.assertEqual((p.returncode, met()), (0, []), log)
        self.assertIn("does not know where the house is", log)
        for _ in range(2):   # the second run finds it there
            p, _, log = self.run_hook(tokens=handed, extra=dict(ort, WETTER="on"))
            self.assertEqual(p.returncode, 0, log)
            self.assertEqual(met(), [{"location": {"latitude": 50.12, "longitude": 8.65}, "elevation": 95}], log)
        self.assertNotIn("50.12", log, "the place is in the log")

    def test_an_approved_extension_that_is_not_there_is_red(self):
        """owner 2027-01-02: pre-start lets Home Assistant start without it; here it is said, and only then"""
        with tempfile.TemporaryDirectory() as tmp:
            da = os.path.join(tmp, "home-assistant", "homeassistant", "custom_components", "ofen")
            os.makedirs(da)
            with open(os.path.join(da, "manifest.json"), "w") as f:
                f.write('{"domain": "ofen", "version": "1"}')
            an = {"LAIB_DATA_DIR": tmp, "ERWEITERUNGEN": "ofen=https://x.test/a.tar.gz#" + "A" * 64}
            p, handed, log = self.run_hook(extra={"LAIB_DATA_DIR": tmp})
            self.assertEqual(p.returncode, 0, log)
            for stempel, code in ((None, 1), ("b" * 64, 1), ("a" * 64, 0)):
                if stempel:
                    with open(os.path.join(da, ".laib-archive"), "w") as f:
                        f.write(stempel + "\n")
                p, _, log = self.run_hook(tokens=handed, extra=an)
                self.assertEqual((p.returncode, "nicht in der freigegebenen Fassung" in log), (code, bool(code)), log)


    def test_homes_comes_into_the_menu_with_the_owners_yes_and_goes_again(self):   # homes ADR 0014, Ablauf L-231
        fresh()
        da = lambda: [(e["entry_id"], e["data"]["aussehen"]) for e in HA["entries"] if e["domain"] == "homes"]
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        os.makedirs(os.path.join(tmp.name, "home-assistant", "homeassistant"))
        weg = {"HOMES_BRUECKE_URL": "http://127.0.0.1:8653", "HOMES_BRUECKE_KEY": "bruecke-Q7", "LAIB_DATA_DIR": tmp.name}
        p, handed, log = self.run_hook(extra=weg)
        self.assertEqual((p.returncode, da()), (0, []), "without the owner's yes it is there")
        p, _, log = self.run_hook(tokens=handed, extra=dict(weg, HOMES_MENUE="on"))
        self.assertEqual((p.returncode, da()), (0, []), log)
        self.assertIn("does not know Homes' extension", log)
        HA["homes_da"] = "ein-anderer"
        p, _, log = self.run_hook(tokens=handed, extra=dict(weg, HOMES_MENUE="on"))
        self.assertEqual((p.returncode, da()), (0, []), log)
        self.assertIn("cannot_connect", log)
        HA["homes_da"] = "bruecke-Q7"
        for _ in range(2):   # the second run finds it there
            p, _, log = self.run_hook(tokens=handed, extra=dict(weg, HOMES_MENUE="on"))
            self.assertEqual((p.returncode, [a for _, a in da()]), (0, [False]), log)
            self.assertNotIn("bruecke-Q7", log)
        self.assertIn("Homes is in the menu\n", log)
        p, _, log = self.run_hook(tokens=handed, extra=dict(weg, HOMES_MENUE="aussehen"))
        self.assertEqual([a for _, a in da()], [True], log)
        vorher, HA["homes_alt"] = da(), "aufraeumen"   # Home Assistant started before the new Homes: its extension does not know the wish yet
        p, _, log = self.run_hook(tokens=handed, extra=dict(weg, HOMES_MENUE="ganz"))
        self.assertEqual((p.returncode, da()), (0, vorher), "the entry that was there is gone: " + log)
        self.assertIn("the menu stays as it was", log)
        HA["entries"] = [e for e in HA["entries"] if e["domain"] != "homes"]
        p, _, log = self.run_hook(tokens=handed, extra=dict(weg, HOMES_MENUE="ganz"))
        self.assertEqual([a for _, a in da()], [True], "none there: better without the wish than no menu: " + log)
        del HA["homes_alt"]
        p, _, log = self.run_hook(tokens=handed, extra=dict(weg, HOMES_MENUE="ganz"))
        self.assertEqual([(e["data"]["aussehen"], e["data"].get("aufraeumen")) for e in HA["entries"] if e["domain"] == "homes"], [(True, True)], log)
        for _ in range(2):
            p, _, log = self.run_hook(tokens=handed, extra=dict(weg, HOMES_MENUE=""))
            self.assertEqual((p.returncode, da()), (0, []), log)

    def test_the_robot_vacuum_comes_in_through_bumper_once(self):   # laib#1598, Ablauf L-198
        fresh()
        HA["bumper_up"] = True
        p, handed, log = self.run_hook(extra={"ECOVACS_BUMPER": "127.0.0.1", "ZUHAUSE_COUNTRY": "DE"})
        self.assertEqual(p.returncode, 0, log)
        eco = [e for e in HA["entries"] if e["domain"] == "ecovacs"]
        self.assertEqual([(e["data"]["override_rest_url"], e["data"]["override_mqtt_url"], e["data"]["country"]) for e in eco],
                         [("http://127.0.0.1:8007", "mqtt://127.0.0.1:1884", "DE")], log)
        self.assertIn("Ecovacs entry added", log)
        p, _, log = self.run_hook(tokens=handed, extra={"ECOVACS_BUMPER": "127.0.0.1"})
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(len([e for e in HA["entries"] if e["domain"] == "ecovacs"]), 1, "a second Ecovacs entry")
        self.assertIn("Ecovacs entry is there", log)

    def test_without_bumper_answering_the_apply_is_red_and_without_the_value_nothing_happens(self):   # Ablauf L-198
        fresh()
        p, _, log = self.run_hook(extra={"ECOVACS_BUMPER": "127.0.0.1"})   # bumper_up unset: cannot_connect
        self.assertEqual(p.returncode, 1, "an Ecovacs entry HA refused left the apply green: " + log)
        self.assertIn("Ecovacs entry NOT set up", log)
        self.assertIn("cannot_connect", log)
        self.assertEqual([e for e in HA["entries"] if e["domain"] == "ecovacs"], [])
        fresh()
        HA["bumper_up"] = True
        p, _, log = self.run_hook()
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual([e for e in HA["entries"] if e["domain"] == "ecovacs"], [], "an Ecovacs entry without ECOVACS_BUMPER")
        self.assertIn("no ECOVACS_BUMPER", log)

    def test_the_calendars_come_in_as_has_own_radicale_account_once(self):   # #495
        fresh()
        HA["radicale_pw"] = "-ha-cal-pw"
        p, handed, log = self.run_hook(tokens={"HA_RADICALE_PASSWORD": "-ha-cal-pw"})
        self.assertEqual(p.returncode, 0, log)
        cal = [e for e in HA["entries"] if e["domain"] == "caldav"]
        self.assertEqual([(e["title"], e["data"]["url"]) for e in cal], [("homeassistant", "http://127.0.0.1:5232/")], log)
        p, _, log = self.run_hook(tokens=dict(handed, HA_RADICALE_PASSWORD="-ha-cal-pw"))
        self.assertEqual(len([e for e in HA["entries"] if e["domain"] == "caldav"]), 1, "a second CalDAV entry")
        HA["radicale_pw"] = "other"
        HA["entries"].clear()
        p, _, log = self.run_hook(tokens={"HA_RADICALE_PASSWORD": "-ha-cal-pw"})
        self.assertEqual(p.returncode, 0, "a refused CalDAV entry fails the apply: " + log)
        self.assertIn("CalDAV entry NOT set up", log)
        fresh()
        p, _, log = self.run_hook()
        self.assertEqual(p.returncode, 0, log)
        self.assertIn("no HA_RADICALE_PASSWORD", log)


class Sentences(Hook):
    """#933: pre-start writes Laib's media sentences and their intent_script and leaves a marker when they
    changed; Home Assistant reads them only on a reload, which an apply that changed no unit does not do.
    post-deploy reloads them once (conversation, intent_script, and automation for the mute while a satellite
    listens, #1272), or restarts Home Assistant when one was not set up at its start; no marker, no call."""

    # Ablauf L-62
    def test_changed_sentences_are_reloaded_once(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        conf = Path(d, "home-assistant", "homeassistant")
        conf.mkdir(parents=True)
        fresh()
        marker = conf / ".laib-sentences-changed"
        marker.write_text("")
        p, _, log = self.run_hook(data_dir=d)
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual([c[0] for c in HA["calls"] if "reload" in c[0] or "restart" in c[0]],
                         ["/api/services/conversation/reload", "/api/services/intent_script/reload", "/api/services/automation/reload"], log)
        self.assertFalse(marker.exists(), "the marker stays: the next apply reloads again")
        HA["calls"].clear()
        p, _, log = self.run_hook(data_dir=d)
        self.assertEqual((p.returncode, [c for c in HA["calls"] if "reload" in c[0] or "restart" in c[0]]), (0, []), "no change, no reload: " + log)
        # intent_script was not in the configuration at Home Assistant's start: its reload is unknown, a restart loads it
        marker.write_text("")
        HA["no_intent_script"] = True
        p, _, log = self.run_hook(data_dir=d)
        self.assertEqual(p.returncode, 0, log)
        self.assertIn(("/api/services/homeassistant/restart", {}), HA["calls"], log)
        self.assertFalse(marker.exists())
        # #1272: the same for the automation: a package's automation: that Home Assistant did not load at its start
        HA["calls"].clear()
        marker.write_text("")
        HA["no_intent_script"], HA["no_automation"] = False, True
        p, _, log = self.run_hook(data_dir=d)
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual([c[0] for c in HA["calls"] if "reload" in c[0] or "restart" in c[0]][-2:],
                         ["/api/services/automation/reload", "/api/services/homeassistant/restart"], log)
        self.assertIn("loaded by the restart (automation)", log)
        self.assertFalse(marker.exists())


class Extensions(Hook):
    """#528: HA_INSTALL, the extensions a person approved (the Operator proposed them from the check's
    finding). Installed only while HA offers exactly that version; firmware a person did not name stays.
    After the install the integration must lie where HA loads it, custom_components/<domain>/manifest.json."""

    def setUp(self):
        Hook.setUp(self)   # Firmware borrows this setUp
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = self.tmp.name
        fresh()
        upd = lambda old, new, cls=None, feat=1: {"state": "on", "attributes": {"installed_version": old, "latest_version": new, "device_class": cls,
                                                                              "supported_features": feat, "in_progress": False}}
        HA["states"].update({"update.senec": upd("2026.6.3", "2026.10.0", feat=23), "update.meross": upd("1.0", "1.2"),
                             "update.plug_firmware": upd("9.5.52", "9.5.60", "firmware")})
        hacs(self.d, ("update.senec", "606471314", "senec"), ("update.meross", "1", "meross_lan"))
        unpack(self.d, "senec", "2026.6.3")
        unpack(self.d, "meross_lan", "1.0")
        self.cc = Path(self.d, "home-assistant", "homeassistant", "custom_components")

    def manifest(self, domain):
        return json.loads((self.cc / domain / "manifest.json").read_text())

    def test_an_approved_extension_is_installed_once_and_ha_restarts(self):
        HA["unpack"] = lambda eid: unpack(self.d, "senec", "2026.10.0")
        p, _, log = self.run_hook(install="update.senec=2026.10.0,update.meross=1.1", data_dir=self.d)
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(HA["calls"], [("/api/services/update/install", {"entity_id": "update.senec", "version": "2026.10.0"}),
                                       ("/api/services/homeassistant/restart", {})], log)
        self.assertIn("update.meross 1.1: nichts zu installieren (installiert: 1.0, angeboten: 1.2)", log)
        self.assertEqual(HA["states"]["update.plug_firmware"]["state"], "on")
        self.assertEqual(self.manifest("senec")["version"], "2026.10.0")
        HA["calls"].clear()
        p, _, log = self.run_hook(install="update.senec=2026.10.0", data_dir=self.d)
        self.assertEqual((p.returncode, HA["calls"]), (0, []), "installed is installed: no second install, no restart: " + log)

    def test_a_restart_home_assistant_refuses_is_asked_again(self):
        # #1326: the new files were there, the old code went on running
        HA["unpack"] = lambda eid: unpack(self.d, "senec", "2026.10.0")
        HA["refuses"] = 2
        p, _, log = self.run_hook(install="update.senec=2026.10.0", data_dir=self.d)
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual([c[0] for c in HA["calls"]].count("/api/services/homeassistant/restart"), 3, log)
        self.assertIn("Home Assistant startet neu", log)

    def test_a_restart_home_assistant_never_takes_is_said(self):
        HA["unpack"] = lambda eid: unpack(self.d, "senec", "2026.10.0")
        HA["refuses"] = 10**6
        p, _, log = self.run_hook(install="update.senec=2026.10.0", data_dir=self.d, wait="1")
        HA["refuses"] = 0
        self.assertEqual(p.returncode, 1, log)
        self.assertIn("in der alten Fassung", log)

    def test_the_owners_approval_is_the_marketplace_consent_for_laibs_user(self):
        # Ablauf L-49. #1209: HA's marketplace asks each user to accept its warning; the box's update.install
        # answered 500 "Open the Marketplace and read the warning first" for Laib's own administrator
        HA["marketplace"] = {"accepted": set(), "accepts": []}
        HA["unpack"] = lambda eid: unpack(self.d, "senec", "2026.10.0")
        p, _, log = self.run_hook(install="update.senec=2026.10.0", data_dir=self.d)
        self.assertEqual(p.returncode, 0, log)
        installer = next(iter(HA["marketplace"]["accepted"]))
        self.assertEqual(HA["marketplace"]["accepts"], [username(installer)], "accepted once, for the user that installs: " + log)
        self.assertIn(("/api/services/update/install", {"entity_id": "update.senec", "version": "2026.10.0"}), HA["calls"], log)
        self.assertIn("Warnhinweis des Marktplatzes für Laibs Benutzer bestätigt", log)
        self.assertNotIn("laib-wartet", log)
        HA["calls"].clear()
        HA["states"]["update.senec"]["attributes"].update(installed_version="2026.10.0", latest_version="2026.11.0", in_progress=False)
        HA["states"]["update.senec"]["state"] = "on"
        p, _, log = self.run_hook(install="update.senec=2026.11.0", data_dir=self.d)
        self.assertEqual(len(HA["marketplace"]["accepts"]), 1, "accepted already: not again: " + log)
        HA["marketplace"]["accepted"].clear()   # a newer WARNING_VERSION: info says not accepted, so once more
        HA["states"]["update.senec"]["state"] = "on"
        HA["states"]["update.senec"]["attributes"].update(installed_version="2026.10.0", latest_version="2026.11.0", in_progress=False)
        p, _, log = self.run_hook(install="update.senec=2026.11.0", data_dir=self.d)
        self.assertEqual(len(HA["marketplace"]["accepts"]), 2, log)

    def test_no_marketplace_asks_nobody(self):
        HA["unpack"] = lambda eid: unpack(self.d, "senec", "2026.10.0")
        p, _, log = self.run_hook(install="update.senec=2026.10.0", data_dir=self.d)
        self.assertEqual(p.returncode, 0, log)
        self.assertNotIn("Warnhinweis", log)

    def test_a_consent_home_assistant_refuses_installs_nothing_and_names_the_owners_task(self):
        # Ablauf L-48, L-49. #1209: not red inside the run for HA's reason alone: the run holds the card for this task
        HA["marketplace"] = {"accepted": set(), "accepts": [], "refuse": "Marketplace is disabled"}
        p, out, log = self.run_hook(install="update.senec=2026.10.0,update.meross=1.2", data_dir=self.d)
        self.assertEqual(p.returncode, 1, log)
        self.assertNotIn("/api/services/update/install", [c[0] for c in HA["calls"]], log)
        wait = [l for l in log.splitlines() if l.startswith("laib-wartet: ")]
        self.assertEqual(len(wait), 1, log)
        titel, warum = wait[0][len("laib-wartet: "):].split(" | ")
        self.assertIn("Marktplatz", titel)
        self.assertIn("Hake die Aufgabe dann ab", warum)
        self.assertNotIn("disabled", wait[0], "HA's raw words stay in the hook's output, not in the owner's task")

    def test_an_extension_home_assistant_has_not_set_up_yet_is_waited_for(self):
        # the box (v0.26): approve snapshots HA stopped (quiesce, #40), HA starts again, the hook asks
        # before HACS has set up its update entities: 404, and the hook said "installiert: None, angeboten: None"
        HA["late"] = {"update.senec": 5}
        HA["unpack"] = lambda eid: unpack(self.d, "senec", "2026.10.0")
        p, _, log = self.run_hook(install="update.senec=2026.10.0", data_dir=self.d)
        self.assertEqual(p.returncode, 0, log)
        self.assertNotIn("None", log)
        self.assertIn(("/api/services/update/install", {"entity_id": "update.senec", "version": "2026.10.0"}), HA["calls"], log)

    def test_an_extension_home_assistant_never_shows_is_red_not_silent(self):
        p, _, log = self.run_hook(install="update.gone=1.0", data_dir=self.d, wait="1")
        self.assertEqual(p.returncode, 1, log)
        self.assertIn("update.gone", log)
        self.assertIn("kennt", log)
        self.assertEqual(HA["calls"], [])

    def test_hacs_unpacking_one_level_too_deep_is_straightened(self):
        # HACS 2.0.5 unpacked marq24/ha-senec-v3 into custom_components/senec/senec/, a dummy __init__.py on
        # top: "Setup failed for 'senec': Integration not found". Laib waits for the download, then straightens it
        HA["progress"] = {"update.senec": 4}
        HA["unpack"] = lambda eid: unpack(self.d, "senec", "2026.10.0", nested=True)
        p, _, log = self.run_hook(install="update.senec=2026.10.0", data_dir=self.d)
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(self.manifest("senec")["version"], "2026.10.0", log)
        self.assertEqual((self.cc / "senec" / "__init__.py").read_text(), "# the integration\n")
        self.assertFalse((self.cc / "senec" / "senec").exists())
        kept = list(Path(self.d, "home-assistant", "homeassistant", ".laib-senec-sicherung").glob("*/senec/__init__.py"))
        self.assertEqual([k.read_text() for k in kept], ['"""Dummy init so that pytest works."""\n'], "what HACS left on top is kept")
        self.assertIn("eine Ebene zu tief", log)
        self.assertEqual([c for c in HA["calls"] if c[0].endswith("/restart")], [("/api/services/homeassistant/restart", {})])

    def test_an_extension_without_its_manifest_is_red(self):
        HA["unpack"] = lambda eid: unpack(self.d, "senec", "2026.10.0", manifest=False)
        (self.cc / "senec" / "manifest.json").unlink()
        p, _, log = self.run_hook(install="update.senec=2026.10.0", data_dir=self.d)
        self.assertEqual(p.returncode, 1, log)
        self.assertIn("custom_components/senec/manifest.json fehlt", log)

    def test_an_install_that_deletes_the_extension_and_fails_puts_it_back(self):
        # 2026-11-21: update.install answered 500 and meross_lan/senec had lost their manifest.json
        import shutil
        HA["install_breaks"] = lambda eid: shutil.rmtree(self.cc / "senec")
        p, _, log = self.run_hook(install="update.senec=2026.10.0", data_dir=self.d)
        self.assertEqual(p.returncode, 1, log)
        self.assertIn("update.install update.senec 2026.10.0: HTTP 500", log)
        self.assertEqual(self.manifest("senec")["version"], "2026.6.3", "the working version is back: " + log)
        self.assertIn("Erweiterung senec: die Installation scheiterte", log)

    def test_a_version_other_than_the_approved_one_is_said(self):
        # the box: update.install with version 2026.6.3 still unpacked 2026.10.0
        HA["unpack"] = lambda eid: unpack(self.d, "senec", "2026.10.7")
        p, _, log = self.run_hook(install="update.senec=2026.10.0", data_dir=self.d)
        self.assertEqual(p.returncode, 0, log)
        self.assertIn("senec: installiert ist 2026.10.7, freigegeben war 2026.10.0", log)

    def test_a_nested_extension_is_straightened_on_any_apply(self):
        # an update from HA's own updates page unpacks the same way; the next apply straightens it
        unpack(self.d, "senec", "2026.10.0", nested=True)
        p, _, log = self.run_hook(data_dir=self.d)
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(self.manifest("senec")["version"], "2026.10.0", log)
        self.assertEqual(HA["calls"], [("/api/services/homeassistant/restart", {})], log)
        HA["calls"].clear()
        p, _, log = self.run_hook(data_dir=self.d)
        self.assertEqual((p.returncode, HA["calls"]), (0, []), "straight is straight: " + log)


class Firmware(Hook):
    """HA_FIRMWARE (owner, 2026-11-02: „Sollten das nicht eher Freigaben sein und dann macht Laib das?“): the device
    firmware a person approved, started while HA offers exactly that version; never red, a rollback brings no
    firmware back; no restart of Home Assistant for it."""
    setUp = Extensions.setUp

    def test_approved_firmware_is_flashed_once_without_a_restart(self):
        p, _, log = self.run_hook(firmware="update.plug_firmware=9.5.60", data_dir=self.d)
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(HA["calls"], [("/api/services/update/install", {"entity_id": "update.plug_firmware"})], log)
        self.assertIn("Firmware update.plug_firmware 9.5.60: eingespielt", log)
        self.assertEqual(HA["states"]["update.senec"]["state"], "on", "an extension nobody approved stays")
        HA["calls"].clear()
        p, _, log = self.run_hook(firmware="update.plug_firmware=9.5.60", data_dir=self.d)
        self.assertEqual((p.returncode, HA["calls"]), (0, []), "flashed is flashed: " + log)
        self.assertIn("schon eingespielt", log)

    def test_a_flash_that_runs_longer_than_the_hook_waits_is_said_not_red(self):
        HA["progress"] = {"update.plug_firmware": 10**6}   # a Zigbee device: many minutes
        p, _, log = self.run_hook(firmware="update.plug_firmware=9.5.60", data_dir=self.d, wait="1")
        self.assertEqual(p.returncode, 0, log)
        self.assertIn("wird noch eingespielt", log)

    def test_a_version_ha_no_longer_offers_and_a_device_that_is_away_are_said_not_red(self):
        HA["states"]["update.plug_firmware"]["attributes"]["latest_version"] = "9.6.0"
        p, _, log = self.run_hook(firmware="update.plug_firmware=9.5.60,update.weg=1.0", data_dir=self.d, wait="1")
        self.assertEqual((p.returncode, HA["calls"]), (0, []), log)
        self.assertIn("nichts einzuspielen (drauf: 9.5.52, angeboten: 9.6.0)", log)
        self.assertIn("Firmware update.weg 1.0: das Gerät antwortet gerade nicht", log)


class Names(Hook):
    """#760: „Schalte Sofa-Licht aus“ missed HA's intents for a light named „Sofalicht“. post-deploy runs
    home-assistant-names.py once per apply (its timer every 15 minutes) with the token of HA's user
    „Laib-Namen“, an administrator: the logbook names the machine that added an alias (#591)."""

    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.conf = Path(self.tmp.name, "home-assistant", "homeassistant")
        self.conf.mkdir(parents=True)

    def test_an_exposed_compound_gets_its_spellings_once(self):
        fresh()
        HA["registry"].append({"entity_id": "light.a", "config_entry_id": "e-z", "platform": "zwave_js", "disabled_by": None,
                               "options": {"conversation": {"should_expose": True}}, "aliases": [None, "Spots"]})
        HA["states"]["light.a"] = {"state": "off", "attributes": {"friendly_name": "Sofalicht"}}
        p, handed, log = self.run_hook(data_dir=self.tmp.name)
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(HA.get("alias_updates"), [("laib-namen", "light.a", [None, "Spots", "Sofa-Licht", "Sofa Licht"])], log)
        self.assertEqual(json.loads((self.conf / ".laib-aliases.json").read_text())["entities"]["light.a"]["added"], ["Sofa-Licht", "Sofa Licht"])
        p, _, log = self.run_hook(tokens=handed, data_dir=self.tmp.name)
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(len(HA["alias_updates"]), 1, "a second apply changed the aliases again")
        self.assertIn("names: as set", log)

    def test_a_failed_run_says_so_and_the_apply_stays_green(self):
        fresh()
        HA["registry"].append({"entity_id": "light.a", "config_entry_id": "e-z", "disabled_by": None,
                               "options": {"conversation": {"should_expose": True}}, "aliases": []})
        HA["states"]["light.a"] = {"state": "off", "attributes": {"friendly_name": "Sofalicht"}}
        (self.conf / ".laib-aliases.json").write_text("{not json")
        p, _, log = self.run_hook(data_dir=self.tmp.name)
        self.assertEqual(p.returncode, 0, log)
        self.assertIn("NOT", log)
        self.assertIsNone(HA.get("alias_updates"))


class Stimme(Hook):
    """#540: Solaris off, Stimme on. HA's post-deploy adds Stimme's Wyoming entries once, found by
    host and port in HA's .storage (the REST list has no data), takes over the one Solaris' Whisper
    left on 10300, and moves a pipeline part whose engine is gone to Stimme or Frage; a part that
    works, or a legacy provider, stays the owner's choice."""

    def setUp(self):
        super().setUp()
        self.socks = []
        for _ in range(3):   # Stimme's three Wyoming servers: a port that answers
            sk = socket.socket()
            sk.bind(("127.0.0.1", 0))
            sk.listen(8)
            self.socks.append(sk)
            self.addCleanup(sk.close)
        self.ports = tuple(sk.getsockname()[1] for sk in self.socks)
        self.frage = fake_frage()
        self.addCleanup(self.frage.shutdown)
        self.url = f"http://127.0.0.1:{self.frage.server_port}"
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def kraftwerk(self):
        """the Kraftwerk after its Solaris units went (#540): Solaris' Whisper entry on 10300 (now Stimme's port)
        waits in setup_retry, its TTS on 10203 and its Ollama facade on 8787 are gone, the pipeline used them"""
        fresh()
        HA["storage"] = os.path.join(self.tmp.name, "home-assistant", "homeassistant", ".storage", "core.config_entries")
        w, pi, ww = self.ports
        HA["wyoming_up"] = {w: "faster-whisper", pi: "piper", ww: "openwakeword"}
        HA["entries"] += [{"entry_id": "e-sol-whisper", "domain": "wyoming", "title": "faster-whisper", "state": "setup_retry", "data": {"host": "localhost", "port": w}},
                          {"entry_id": "e-sol-tts", "domain": "wyoming", "title": "Solaris TTS", "state": "setup_retry", "data": {"host": "127.0.0.1", "port": 10203}},
                          {"entry_id": "e-sol", "domain": "ollama", "title": "http://127.0.0.1:8787/ollama", "state": "setup_retry", "data": {"url": "http://127.0.0.1:8787/ollama"}}]
        HA["registry"] += [{"entity_id": "stt.faster_whisper", "config_entry_id": "e-sol-whisper", "platform": "wyoming", "disabled_by": None},
                           {"entity_id": "tts.solaris_tts", "config_entry_id": "e-sol-tts", "platform": "wyoming", "disabled_by": None},
                           {"entity_id": "conversation.solaris", "config_entry_id": "e-sol", "platform": "ollama", "disabled_by": None}]
        HA["states"].update({"stt.faster_whisper": {"state": "unavailable"}, "tts.solaris_tts": {"state": "unavailable"},
                             "conversation.solaris": {"state": "unavailable"}, "tts.google_translate_de": {"state": "unknown"},
                             "conversation.home_assistant": {"state": "unknown"}})
        HA["engines"] = {"stt": [{"engine_id": "stt.faster_whisper", "supported_languages": ["de", "en"]}],
                         "tts": [{"engine_id": "tts.piper", "supported_languages": ["de_DE"]}, {"engine_id": "tts.google_translate_de", "supported_languages": ["de"]}]}
        pipe = lambda i, name, stt, tts, conv: {"id": i, "name": name, "language": "de", "stt_engine": stt, "stt_language": "de", "tts_engine": tts,
                                                "tts_language": "de", "tts_voice": "martin", "conversation_engine": conv, "conversation_language": "de",
                                                "wake_word_entity": None, "wake_word_id": None, "prefer_local_intents": False}
        HA["pipelines"] = [pipe("p-sol", "Solaris", "stt.faster_whisper", "tts.solaris_tts", "conversation.solaris"),
                           pipe("p-own", "Eigene", "cloud", "tts.google_translate_de", "conversation.home_assistant")]
        save()

    def wyoming(self):
        return sorted((e["data"]["port"], e["title"]) for e in HA["entries"] if e["domain"] == "wyoming")

    def test_stimme_is_wired_once_and_a_pipeline_whose_engines_went_follows(self):
        self.kraftwerk()
        w, pi, ww = self.ports
        p, handed, log = self.run_hook(frage=self.url, stimme=self.ports, data_dir=self.tmp.name)
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(self.wyoming(), sorted([(w, "faster-whisper"), (10203, "Solaris TTS"), (pi, "piper"), (ww, "openwakeword")]),
                         "Solaris' Whisper entry on Stimme's port is Stimme's; nothing deleted, nothing twice")
        self.assertEqual(HA["reloads"], ["e-sol-whisper"], "the entry that gave up while 10300 was dark was not set up again")
        sol, own = HA["pipelines"]
        self.assertEqual((sol["stt_engine"], sol["tts_engine"], sol["tts_language"], sol["tts_voice"], sol["conversation_engine"]),
                         ("stt.faster_whisper", "tts.piper", "de_DE", None, "conversation.frage"), log)
        self.assertIn('Assist pipeline "Solaris"', log)
        self.assertTrue(sol["prefer_local_intents"], "#557: with Frage as the agent, HA's own intents must answer first")
        self.assertFalse(own["prefer_local_intents"], "a pipeline on HA's own agent is the owner's choice")
        self.assertEqual(own["stt_engine"], "cloud", "a legacy provider was replaced")
        self.assertEqual((own["tts_engine"], own["conversation_engine"]), ("tts.google_translate_de", "conversation.home_assistant"),
                         "a part that works is the owner's choice")
        self.assertEqual(HA["pipeline_updates"], ["p-sol"])
        HA["reloads"].clear()
        p, _, log = self.run_hook(tokens=handed, frage=self.url, stimme=self.ports, data_dir=self.tmp.name)
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(len(self.wyoming()), 4, "a second run added a Wyoming entry")
        self.assertEqual((HA["pipeline_updates"], HA["reloads"]), (["p-sol"], []), "a second run changed something")
        self.assertIn("Stimme's Wyoming entries are there", log)

    def test_without_stimme_nothing_is_wired_and_the_apply_stays_green(self):
        self.kraftwerk()
        p, _, log = self.run_hook(data_dir=self.tmp.name)   # Stimme's ports answer nothing, no Frage
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(len(self.wyoming()), 2)
        self.assertEqual(HA["pipeline_updates"], [], "a pipeline moved to nothing")
        self.assertIn("after laib add stimme: laib apply home-assistant", log)

    def test_unreadable_storage_adds_no_entry_it_might_have_twice_and_is_red(self):
        self.kraftwerk()
        p, handed, log = self.run_hook(stimme=self.ports)   # LAIB_DATA_DIR without HA's .storage
        self.assertEqual(p.returncode, 1, "#557/#588: green with a NOT set up line\n" + log)
        self.assertEqual(len(self.wyoming()), 2)
        self.assertIn("Wyoming for Stimme NOT set up", log)
        self.assertIn("BOTE_HA_TOKEN", handed, "the tokens are handed back before the red")

    def test_home_assistant_restarting_under_the_hook_is_waited_for(self):   # #557: laib add stimme while HA restarted
        self.kraftwerk()
        HA["restarts"] = 1
        p, _, log = self.run_hook(frage=self.url, stimme=self.ports, data_dir=self.tmp.name)
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(len(self.wyoming()), 4, log)
        self.assertNotIn("NOT set up", log)
        self.assertIn("waiting for Home Assistant", log)

    def test_home_assistant_that_stays_away_is_red_not_green(self):
        self.kraftwerk()
        HA["restarts"] = 99
        p, _, log = self.run_hook(frage=self.url, stimme=self.ports, data_dir=self.tmp.name, wait="1")
        self.assertEqual(p.returncode, 1, log)
        self.assertIn("Wyoming for Stimme NOT set up", log)
        self.assertIn("laib apply home-assistant", log)

    def test_a_pipeline_already_on_frage_prefers_has_intents_once(self):   # #557
        self.kraftwerk()
        HA["pipelines"][1].update(conversation_engine="conversation.frage")
        p, handed, log = self.run_hook(frage=self.url, stimme=self.ports, data_dir=self.tmp.name)
        self.assertEqual(p.returncode, 0, log)
        self.assertTrue(all(x["prefer_local_intents"] for x in HA["pipelines"]), HA["pipelines"])
        self.assertIn("prefer_local_intents", log)
        n = len(HA["pipeline_updates"])
        p, _, log = self.run_hook(tokens=handed, frage=self.url, stimme=self.ports, data_dir=self.tmp.name)
        self.assertEqual((p.returncode, len(HA["pipeline_updates"])), (0, n), "a second run changed a pipeline")

    def test_a_stimme_that_does_not_speak_the_language_leaves_the_part(self):
        self.kraftwerk()
        HA["engines"]["tts"] = [{"engine_id": "tts.piper", "supported_languages": ["en_US"]}]
        p, _, log = self.run_hook(frage=self.url, stimme=self.ports, data_dir=self.tmp.name)
        self.assertEqual(p.returncode, 0, log)
        sol = HA["pipelines"][0]
        self.assertEqual((sol["tts_engine"], sol["conversation_engine"]), ("tts.solaris_tts", "conversation.frage"))
        self.assertIn("tts.piper speaks no de", log)


class Voice(Stimme):
    """#634: one Assist pipeline named after the assistant (box.yml assistant, ADR 0030): Frage with
    HA's local intents first, Stimme's Whisper and speaking, okay_nabu where openWakeWord offers it
    and never one the engine does not offer. Preferred, and every satellite's pipeline select on
    it; the Solaris-era pipelines and Joshua's go once nothing uses them, else they are renamed. The
    satellites' end-of-speech setting is VOICE_VAD. A fictitious household: two satellites."""

    def box(self, offered=("hey_jarvis", "alexa"), device=("Hey Jarvis", "Alexa")):
        """the Kraftwerk as it ran on 2026-10-24: „Home Assistant“ (en), „Sol“ and „Solaris“ (de, Frage, the
        wake word solaris), „Solaris“ preferred, a Voice PE on „Solaris“ in both slots"""
        self.kraftwerk()
        w, pi, ww = self.ports
        self.env = {"LAIB_ASSISTANT": "Homes", "VOICE_VAD": "aggressive", "VOICE_OLD_PIPELINES": "Sol,Solaris"}
        pipe = lambda i, name, lang, conv: {"id": i, "name": name, "language": lang, "stt_engine": "stt.faster_whisper", "stt_language": lang,
                                            "tts_engine": "tts.piper", "tts_language": "de_DE", "tts_voice": None, "conversation_engine": conv,
                                            "conversation_language": lang, "wake_word_entity": "wake_word.openwakeword", "wake_word_id": "solaris",
                                            "prefer_local_intents": True}
        own = dict(pipe("p-ha", "Home Assistant", "en", "conversation.home_assistant"), stt_engine=None, stt_language=None, tts_engine=None,
                   tts_language=None, wake_word_entity=None, wake_word_id=None, prefer_local_intents=False)
        HA["pipelines"] = [own, pipe("p-sol", "Sol", "de", "conversation.frage"), pipe("p-solaris", "Solaris", "de", "conversation.frage")]
        HA["preferred"] = "p-solaris"
        HA["states"]["stt.faster_whisper"] = {"state": "unknown"}
        HA["wake_words"] = {"wake_word.openwakeword": list(offered)}
        names = ["preferred", "Home Assistant", "Sol", "Solaris"]
        sel = lambda state, options, **kw: dict({"state": state, "attributes": {"options": list(options)}}, **kw)
        for dev in ("kueche", "flur"):
            HA["registry"] += [{"entity_id": f"select.voice_{dev}_{tk}", "config_entry_id": f"e-esp-{dev}", "platform": "esphome", "device_id": f"d-{dev}",
                                "translation_key": tk, "disabled_by": None} for tk in ("pipeline", "pipeline_n", "vad_sensitivity", "wake_word")]
            HA["states"].update({f"select.voice_{dev}_pipeline": sel("Solaris", names, pipeline_select=True),
                                 f"select.voice_{dev}_pipeline_n": sel("Solaris", names, pipeline_select=True),
                                 f"select.voice_{dev}_vad_sensitivity": sel("default", ["default", "relaxed", "aggressive"]),
                                 f"select.voice_{dev}_wake_word": sel("no_wake_word", ["no_wake_word", *device])})
        # the Wyoming entries Stimme's flow adds on the first run: the engines' languages for the pipeline
        HA["engines"]["stt"] = [{"engine_id": "stt.faster_whisper", "supported_languages": ["de", "en"]}]
        HA["engines"]["tts"] = [{"engine_id": "tts.piper", "supported_languages": ["de_DE", "en_US"]}]

    def hook(self, tokens=None, **env):
        return self.run_hook(tokens=tokens, frage=self.url, stimme=self.ports, data_dir=self.tmp.name, voice=dict(self.env, **env))

    def ours(self):
        return next((p for p in HA["pipelines"] if p["name"] == "Homes"), None)

    def selects(self, tk):
        return {k: v["state"] for k, v in HA["states"].items() if k.startswith("select.voice_") and k.endswith("_" + tk)}

    def test_the_assistants_pipeline_is_preferred_the_satellites_follow_and_the_old_ones_go_once(self):
        self.box()
        p, handed, log = self.hook()
        self.assertEqual(p.returncode, 0, log)
        j = self.ours()
        self.assertIsNotNone(j, log)
        self.assertEqual({k: j[k] for k in ("language", "conversation_engine", "conversation_language", "prefer_local_intents", "stt_engine",
                                            "stt_language", "tts_engine", "tts_language", "tts_voice")},
                         {"language": "de", "conversation_engine": "conversation.frage", "conversation_language": "de", "prefer_local_intents": True,
                          "stt_engine": "stt.faster_whisper", "stt_language": "de", "tts_engine": "tts.piper", "tts_language": "de_DE",
                          "tts_voice": None}, "tts_voice None is the one voice Stimme speaks with")
        self.assertEqual(HA["preferred"], j["id"])
        self.assertEqual(set(self.selects("pipeline").values()) | set(self.selects("pipeline_n").values()), {"Homes"}, log)
        self.assertEqual(set(self.selects("vad_sensitivity").values()), {"aggressive"})
        self.assertEqual(set(self.selects("wake_word").values()), {"no_wake_word"}, "the device has no Okay Nabu: its wake word stays")
        self.assertEqual(sorted(HA["deleted"]), ["p-sol", "p-solaris"], log)
        self.assertEqual([p["name"] for p in HA["pipelines"]], ["Home Assistant", "Homes"], "the owner's own pipeline went")
        self.assertIn('Assist pipeline "Homes" created', log)
        self.assertIn('"Sol" deleted', log)
        HA["pipeline_updates"].clear()
        HA["calls"].clear()
        p, _, log = self.hook(tokens=handed)
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual((HA["pipeline_updates"], [c for c in HA["calls"] if "select" in c[0]]), ([], []), "a second run changed something: " + log)
        self.assertIn('Assist pipeline "Homes" is there', log)

    def test_whisper_goes_through_stimme_wakes_once_it_answers(self):
        # #825: stimme-wakes sits in front of Whisper and counts the wakes; HA's Whisper entry is the one on its port
        self.box()
        wakes = socket.socket()
        wakes.bind(("127.0.0.1", 0))
        wakes.listen(8)
        self.addCleanup(wakes.close)
        port = wakes.getsockname()[1]
        HA["wyoming_up"][port] = "faster-whisper"
        HA["engines"]["stt"].append({"engine_id": "stt.faster_whisper_2", "supported_languages": ["de", "en"]})
        p, handed, log = self.hook(STIMME_WAKES_PORT=str(port))
        self.assertEqual(p.returncode, 0, log)
        self.assertIn((port, "faster-whisper"), self.wyoming(), log)
        self.assertEqual(self.ours()["stt_engine"], "stt.faster_whisper_2", "the assistant's pipeline hears through stimme-wakes")
        self.assertIn(f"Wyoming Whisper added (127.0.0.1:{port}", log)
        n = len(self.wyoming())
        p, _, log = self.hook(tokens=handed, STIMME_WAKES_PORT=str(port))
        self.assertEqual((p.returncode, len(self.wyoming())), (0, n), "a second run added an entry: " + log)
        wakes.close()   # stimme-wakes away: the next run finds Whisper itself, as before
        p, _, log = self.hook(tokens=handed, STIMME_WAKES_PORT=str(port))
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(self.ours()["stt_engine"], "stt.faster_whisper", log)

    def test_a_dead_wake_word_is_not_carried_and_the_log_says_why(self):
        # solaris was the pipelines' wake word; Stimme's openWakeWord has no such model: a pipeline on it never wakes
        self.box()
        p, _, log = self.hook()
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual((self.ours()["wake_word_entity"], self.ours()["wake_word_id"]), (None, None), log)
        self.assertIn("okay_nabu", log)
        self.assertIn("solaris", log)

    def test_the_current_wake_word_stays_while_openwakeword_lacks_okay_nabu(self):
        self.box(offered=("hey_jarvis", "solaris"))
        p, handed, log = self.hook()
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual((self.ours()["wake_word_entity"], self.ours()["wake_word_id"]), ("wake_word.openwakeword", "solaris"), log)
        HA["wake_words"]["wake_word.openwakeword"].append("okay_nabu_v0.1")   # built in; wyoming-openwakeword may carry the version
        p, _, log = self.hook(tokens=handed)
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(self.ours()["wake_word_id"], "okay_nabu_v0.1", log)

    def test_the_servers_wake_word_moves_from_hey_mycroft_to_okay_nabu(self):
        # ADR 0030, amended 2026-12-04: the pipeline Laib set on hey_mycroft wakes on okay_nabu (wyoming-openwakeword 2.x)
        self.box(offered=("hey_mycroft", "okay_nabu"))
        for p in HA["pipelines"][1:]:
            p["wake_word_id"] = "hey_mycroft"
        p, handed, log = self.hook()
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual((self.ours()["wake_word_entity"], self.ours()["wake_word_id"]), ("wake_word.openwakeword", "okay_nabu"), log)

    def test_joshuas_pipeline_from_before_goes_and_is_no_longer_preferred(self):
        # ADR 0030: the pipeline was named after the persona; with the name fixed it is one from before
        self.box()
        HA["pipelines"].append(dict(HA["pipelines"][1], id="p-j", name="Joshua"))
        HA["preferred"] = "p-j"
        for dev in ("kueche", "flur"):
            HA["states"][f"select.voice_{dev}_pipeline"]["state"] = "Joshua"
            HA["states"][f"select.voice_{dev}_pipeline"]["attributes"]["options"].append("Joshua")
        p, _, log = self.hook(VOICE_OLD_PIPELINES="Sol,Solaris")
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(HA["preferred"], self.ours()["id"], log)
        self.assertIn("p-j", HA["deleted"], log)
        self.assertEqual(set(self.selects("pipeline").values()), {"Homes"}, log)

    def test_a_satellite_on_hey_mycroft_moves_to_okay_nabu_once_and_a_chosen_word_stays(self):
        # ADR 0030, amended 2026-12-04: Laib had selected „Hey Mycroft“; it woke the Voice PE 4× in 3 days, all
        # false alarms. The device on it moves; one a person set to Hey Jarvis stays; a second run moves nothing
        self.box(device=("Okay Nabu", "Hey Jarvis", "Hey Mycroft"))
        HA["states"]["select.voice_kueche_wake_word"]["state"] = "Hey Mycroft"
        HA["states"]["select.voice_flur_wake_word"]["state"] = "Hey Jarvis"
        p, handed, log = self.hook()
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(self.selects("wake_word"), {"select.voice_kueche_wake_word": "Okay Nabu", "select.voice_flur_wake_word": "Hey Jarvis"}, log)
        self.assertIn("select.voice_kueche_wake_word Hey Mycroft -> Okay Nabu", log)
        HA["calls"].clear()
        p, _, log = self.hook(tokens=handed)
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual([c for c in HA["calls"] if "wake_word" in str(c)], [], "a second run moved a wake word: " + log)

    def test_box_yml_wakeword_moves_laibs_word_before_and_a_chosen_one_stays(self):
        # Ablauf L-90. owner 2026-12-04: the wake word is a box setting, not a code change. okay_nabu, then hey_jarvis: the pipeline
        # wakes on hey_jarvis, a satellite on Laib's „Okay Nabu“ moves, one a person put on „Hey Mycroft“ since stays
        self.box(offered=("okay_nabu", "hey_jarvis"), device=("Okay Nabu", "Hey Jarvis", "Hey Mycroft"))
        HA["states"]["select.voice_kueche_wake_word"]["state"] = "Okay Nabu"
        HA["states"]["select.voice_flur_wake_word"]["state"] = "Hey Mycroft"
        p, handed, log = self.hook()
        self.assertEqual(p.returncode, 0, log)
        memory = Path(self.tmp.name, "home-assistant", "homeassistant", ".laib-wakeword.json")
        self.assertEqual(json.loads(memory.read_text()), {"wort": "Okay Nabu", "vorher": ["Hey Mycroft"]}, log)
        self.assertEqual(set(self.selects("wake_word").values()), {"Okay Nabu"}, "without the file: Hey Mycroft was Laib's (#1329)")
        HA["states"]["select.voice_flur_wake_word"]["state"] = "Hey Mycroft"   # a person chose it again, by hand
        jarvis = dict(LAIB_WAKEWORD="hey_jarvis", LAIB_WAKEWORD_PHRASE="Hey Jarvis")
        p, _, log = self.hook(tokens=handed, **jarvis)
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(self.ours()["wake_word_id"], "hey_jarvis", log)
        self.assertEqual(self.selects("wake_word"), {"select.voice_kueche_wake_word": "Hey Jarvis", "select.voice_flur_wake_word": "Hey Mycroft"}, log)
        self.assertEqual(json.loads(memory.read_text()), {"wort": "Hey Jarvis", "vorher": ["Okay Nabu"]}, log)
        HA["states"]["select.voice_flur_wake_word"]["state"] = "Okay Nabu"   # a device away during the change comes back
        HA["calls"].clear()
        p, _, log = self.hook(tokens=handed, **jarvis)
        self.assertEqual(self.selects("wake_word")["select.voice_flur_wake_word"], "Hey Jarvis", log)
        HA["calls"].clear()
        p, _, log = self.hook(tokens=handed, **jarvis)
        self.assertEqual([c for c in HA["calls"] if "wake_word" in str(c)], [], "a further run moved a wake word: " + log)

    def test_a_device_without_okay_nabu_wakes_on_the_fallback(self):
        # the owner, 2026-10-24: a device without the house's word listens to the word it has
        self.box(device=("Hey Jarvis", "Alexa"))
        p, _, log = self.hook(VOICE_WAKE_FALLBACK="Hey Jarvis")
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(set(self.selects("wake_word").values()), {"Hey Jarvis"}, log)

    def test_okay_nabu_wins_over_the_fallback(self):
        self.box(device=("Okay Nabu", "Hey Jarvis", "Hey Mycroft"))
        HA["states"]["select.voice_kueche_wake_word"]["state"] = "Hey Mycroft"
        p, _, log = self.hook(VOICE_WAKE_FALLBACK="Hey Jarvis")
        self.assertEqual(HA["states"]["select.voice_kueche_wake_word"]["state"], "Okay Nabu", log)

    def test_a_fallback_the_device_lacks_is_not_set(self):
        self.box(device=("Alexa",))
        p, _, log = self.hook(VOICE_WAKE_FALLBACK="Hey Jarvis")
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(set(self.selects("wake_word").values()), {"no_wake_word"}, log)
        self.assertIn("VOICE_WAKE_FALLBACK Hey Jarvis", log)

    def test_a_pipeline_something_else_names_is_renamed_not_deleted(self):
        self.box()
        Path(self.tmp.name, "home-assistant", "homeassistant", "automations.yaml").write_text("- action: x\n  data: {pipeline_id: p-sol}\n")
        p, _, log = self.hook()
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(HA["deleted"], ["p-solaris"], log)
        self.assertEqual(next(p["name"] for p in HA["pipelines"] if p["id"] == "p-sol"), "Sol (alt)", log)
        self.assertIn("automations.yaml", log)

    def test_vad_follows_the_value_and_an_unknown_one_is_said(self):
        self.box()
        p, _, log = self.hook(VOICE_VAD="")
        self.assertEqual(set(self.selects("vad_sensitivity").values()), {"default"}, "an empty VOICE_VAD is the owner's setting")
        p, _, log = self.hook(VOICE_VAD="schnell")
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(set(self.selects("vad_sensitivity").values()), {"default"})
        self.assertIn("VOICE_VAD schnell", log)

    def test_without_stimme_no_pipeline_and_nothing_goes(self):
        self.box()
        p, _, log = self.run_hook(frage=self.url, data_dir=self.tmp.name, voice=self.env)   # Stimme's ports answer nothing
        self.assertEqual(p.returncode, 0, log)
        self.assertIsNone(self.ours())
        self.assertEqual(HA["deleted"], [])
        self.assertIn('no Assist pipeline "Homes"', log)

    def test_without_the_name_nothing_changes(self):
        self.box()
        p, _, log = self.hook(LAIB_ASSISTANT="")
        self.assertEqual(p.returncode, 0, log)
        self.assertIsNone(self.ours())
        self.assertEqual(HA["deleted"], [])

    def test_the_check_unit_carries_the_name_so_a_new_name_applies_this_hook(self):
        unit = (HOOK.parent / "home-assistant-check.service").read_text()
        for v in ("${ASSISTANT}", "${WAKEWORD}", "${WAKEWORD_PHRASE}", "${VOICE_VAD}"):
            self.assertIn(v, unit, "a new name or wake word (box.yml) changes the unit, so laib applies this hook again")
        self.assertIn("VOICE_VAD: default", (HOOK.parent / "values.example.yml").read_text())


class Zuhause(Hook):
    """#561: box.yml zuhause is Home Assistant's home (latitude, longitude, elevation, time zone,
    country), set through config/core/update only when it differs; without coordinates HA's
    location stays as the owner set it, and the hook says why (Laib never looks an address up).
    A fictitious household; the coordinates never reach the log."""
    HOME = {"ZUHAUSE_STREET": "Musterweg 12", "ZUHAUSE_CITY": "Musterstadt", "ZUHAUSE_COUNTRY": "DE",
            "ZUHAUSE_LATITUDE": "52.1234", "ZUHAUSE_LONGITUDE": "8.0456", "ZUHAUSE_ELEVATION": "63"}

    def test_the_unit_names_zuhause_so_laib_hands_it_to_this_hook_and_applies_it_on_a_move(self):
        self.assertIn("${ZUHAUSE_REV}", (HOOK.parent / "home-assistant.container").read_text())

    def test_the_household_coordinates_become_has_home_once(self):
        fresh(onboarded=("laib", ADMIN_PW))
        p, _, log = self.run_hook(zuhause=self.HOME)
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual({k: HA["core"].get(k) for k in ("latitude", "longitude", "elevation", "time_zone", "country")},
                         {"latitude": 52.1234, "longitude": 8.0456, "elevation": 63, "time_zone": "Europe/Berlin", "country": "DE"}, log)
        self.assertEqual(HA["core_updates"], 1)
        self.assertNotIn("52.1234", log, "the coordinates in the hook's log")
        self.assertNotIn("Musterweg", log, "the street in the hook's log")
        p, _, log = self.run_hook(zuhause=self.HOME)
        self.assertEqual((p.returncode, HA["core_updates"]), (0, 1), "the same home twice is one update: " + log)

    def test_without_coordinates_has_location_stays(self):
        fresh(onboarded=("laib", ADMIN_PW))
        HA["core"].update(latitude=1.5, longitude=2.5)
        p, _, log = self.run_hook(zuhause={"ZUHAUSE_CITY": "Musterstadt", "ZUHAUSE_LATITUDE": "", "ZUHAUSE_LONGITUDE": ""})
        self.assertEqual((p.returncode, HA["core_updates"]), (0, 0), log)
        self.assertIn("no latitude/longitude", log)
        p, _, log = self.run_hook()
        self.assertEqual((p.returncode, HA["core_updates"], HA["core"]["latitude"]), (0, 0, 1.5), log)
        self.assertNotIn("zuhause", log, "without the block the hook has nothing to say about it")


class FakeMA(BaseHTTPRequestHandler):
    """Music Assistant 2.10.7's JSON-RPC API, the part HA's hook speaks: its Home Assistant
    plugin (providers/hass/setup_flow.py: one form, url, verify_ssl, token)"""
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def reply(self, code, body=None):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)))
        if MA["tokens"].get((self.headers.get("Authorization") or "")[7:]) is None:
            return self.reply(401, "Authentication required")
        c, a = b["command"], b.get("args") or {}
        form = lambda fid: {"flow_id": fid, "type": "form", "step_id": "user", "errors": {},
                            "entries": [{"key": "url"}, {"key": "verify_ssl"}, {"key": "token"}]}
        if c == "auth/me":
            return self.reply(200, {"username": "laib"})
        if c == "config/providers":
            return self.reply(200, [p for p in MA["providers"].values() if p["domain"] == a.get("provider_domain")])
        if c == "config/providers/setup" and a["provider_domain"] == "hass":
            MA["flows"]["h1"] = None
            return self.reply(200, form("h1"))
        if c == "config/providers/reconfigure":
            MA["flows"]["h2"] = a["instance_id"]
            return self.reply(200, form("h2"))
        if c == "config/flows/submit":
            v, iid = a["values"], MA["flows"].pop(a["flow_id"])
            uid = HA["tokens"].get(v.get("token"))
            if uid is None or not is_admin(uid):   # MA reads HA's users (config/auth/list): an administrator's token
                return self.reply(200, dict(form(a["flow_id"]), errors={"base": "auth_failed"}))
            iid = iid or "hass"
            MA["providers"][iid] = {"instance_id": iid, "domain": "hass", "status": "loaded", "url": v["url"], "token": v["token"]}
            return self.reply(200, {"flow_id": a["flow_id"], "type": "finish", "step_id": "finish", "result": {"instance_id": iid}})
        self.reply(400, f"Invalid Command: {c}")


class MusicAssistant(Hook):
    """#526: Home Assistant's post-deploy connects Music Assistant both ways once MA's
    post-deploy handed it a token: MA's Home Assistant plugin (the family's login into
    MA) and HA's Music Assistant integration, whose browser step the hook answers with
    that token, as MA's /login would."""

    def setUp(self):
        super().setUp()
        self.ma = ThreadingHTTPServer(("127.0.0.1", 0), FakeMA)
        self.ma.daemon_threads = True
        threading.Thread(target=self.ma.serve_forever, daemon=True).start()
        self.addCleanup(self.ma.server_close)
        self.addCleanup(self.ma.shutdown)
        self.url = f"http://127.0.0.1:{self.ma.server_port}"

    def entries(self):
        return [e for e in HA["entries"] if e["domain"] == "music_assistant"]

    def test_music_assistant_is_connected_both_ways_once(self):
        fresh()
        p, handed, log = self.run_hook(tokens={"HA_MUSIC_ASSISTANT_TOKEN": "ma-tok"}, ma=self.url)
        self.assertEqual(p.returncode, 0, log)
        self.assertIn("MUSIC_ASSISTANT_HA_TOKEN", handed)
        self.assertEqual(self.kind(handed["MUSIC_ASSISTANT_HA_TOKEN"]), "admin", "MA reads HA's users: an administrator's token")
        self.assertEqual(HA["names"][handed["MUSIC_ASSISTANT_HA_TOKEN"]], (HA["creds"]["music-assistant"][1], "laib: music-assistant"),
                         "Music Assistant's token on a person's user, not its own (#591)")
        self.assertEqual(HA["users"][HA["creds"]["music-assistant"][1]]["name"], "Music Assistant")
        (plug,) = MA["providers"].values()
        self.assertEqual((plug["url"], plug["token"]), ("https://home.box.test", handed["MUSIC_ASSISTANT_HA_TOKEN"]),
                         "MA sends the browser to the plugin's URL to sign in: 127.0.0.1 would be the phone itself")
        (entry,) = self.entries()
        self.assertEqual(MA["tokens"][entry["token"]], "laib")
        self.assertNotIn("NOT connected", log)
        HA["logins"].clear()
        p, again, log = self.run_hook(tokens=dict(handed, HA_MUSIC_ASSISTANT_TOKEN="ma-tok"), ma=self.url)
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(again, {}, "a working token was replaced")
        self.assertEqual(len(self.entries()), 1, "a second Music Assistant entry")
        self.assertEqual(list(MA["providers"].values())[0]["token"], handed["MUSIC_ASSISTANT_HA_TOKEN"])
        self.assertEqual(HA["logins"], [], "logged in although every token works")

    def test_an_old_plugin_token_on_the_owner_moves_and_goes_once_the_plugin_has_the_new_one(self):
        owner, old = old_box()
        old["MUSIC_ASSISTANT_HA_TOKEN"] = token_for(owner, True, "laib: music-assistant")
        _, handed, _ = self.run_hook(tokens=dict(old, HA_MUSIC_ASSISTANT_TOKEN="ma-tok"), ma=self.url)
        self.assertEqual(MA["providers"]["hass"]["token"], handed["MUSIC_ASSISTANT_HA_TOKEN"])
        self.assertIn(old["MUSIC_ASSISTANT_HA_TOKEN"], HA["tokens"])
        p, again, log = self.run_hook(tokens=dict(old, **handed, HA_MUSIC_ASSISTANT_TOKEN="ma-tok"), ma=self.url)
        self.assertEqual((p.returncode, again), (0, {"HA_RETIRED_TOKENS": ""}), log)
        self.assertNotIn(old["MUSIC_ASSISTANT_HA_TOKEN"], HA["tokens"])
        self.assertEqual(MA["providers"]["hass"]["token"], handed["MUSIC_ASSISTANT_HA_TOKEN"])

    def test_a_plugin_whose_token_ha_revoked_gets_a_new_one(self):
        fresh()
        _, handed, _ = self.run_hook(tokens={"HA_MUSIC_ASSISTANT_TOKEN": "ma-tok"}, ma=self.url)
        del HA["tokens"][handed["MUSIC_ASSISTANT_HA_TOKEN"]]
        MA["providers"]["hass"]["status"] = "auth_required"
        p, again, log = self.run_hook(tokens=dict(handed, HA_MUSIC_ASSISTANT_TOKEN="ma-tok"), ma=self.url)
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(self.kind(again["MUSIC_ASSISTANT_HA_TOKEN"]), "admin")
        self.assertEqual(MA["providers"]["hass"]["token"], again["MUSIC_ASSISTANT_HA_TOKEN"], "the plugin keeps the revoked token")

    def test_an_integration_asking_to_sign_in_again_gets_the_token(self):
        fresh()
        _, handed, _ = self.run_hook(tokens={"HA_MUSIC_ASSISTANT_TOKEN": "ma-tok"}, ma=self.url)
        (entry,) = self.entries()
        del MA["tokens"][entry["token"]]   # HA's MA token expired (MA's long-lived tokens last a year)
        entry["state"], HA["ma_reauth"], HA["flows"]["mr1"] = "setup_error", True, "reauth_confirm"
        p, _, log = self.run_hook(tokens=dict(handed, HA_MUSIC_ASSISTANT_TOKEN="ma-tok"), ma=self.url)
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(entry["state"], "loaded")
        self.assertIn(entry["token"], MA["tokens"])

    def test_without_music_assistant_nothing_is_wired(self):
        fresh()
        p, handed, log = self.run_hook(ma=self.url)
        self.assertEqual(p.returncode, 0, log)
        self.assertNotIn("MUSIC_ASSISTANT_HA_TOKEN", handed, "an administrator token for a Music Assistant that is not there")
        self.assertEqual((self.entries(), MA["providers"]), ([], {}))
        self.assertIn("laib add music-assistant", log)

    def test_a_music_assistant_that_refuses_its_token_leaves_the_apply_green(self):
        fresh()
        p, handed, log = self.run_hook(tokens={"HA_MUSIC_ASSISTANT_TOKEN": "revoked"}, ma=self.url)
        self.assertEqual(p.returncode, 0, log)
        self.assertIn("Music Assistant NOT connected", log)
        self.assertEqual(self.entries(), [])


class LoginSperre(Hook):
    """#703: HA_LOGIN_SPERRE, Home Assistant's own ban (http ip_ban_enabled,
    login_attempts_threshold), in HA's HTTP config store since 2026.8 (the
    YAML http: block is ignored there): http/config, configure, promote"""

    def test_empty_leaves_home_assistant_as_it_is(self):
        fresh(onboarded=("laib", ADMIN_PW))
        p, _, log = self.run_hook()
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(HA["http_calls"], ["http/config"], "read for the proxy trust, nothing written")
        self.assertNotIn("HA_LOGIN_SPERRE", log)

    def test_a_number_turns_the_ban_on_keeps_the_rest_and_is_promoted_once(self):
        fresh(onboarded=("laib", ADMIN_PW))
        p, _, log = self.run_hook(extra={"HA_LOGIN_SPERRE": "5"})
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual((HA["http"]["ip_ban_enabled"], HA["http"]["login_attempts_threshold"]), (True, 5), log)
        self.assertEqual(HA["http"]["cors_allowed_origins"], ["https://cast.home-assistant.io"], "the owner's own HTTP settings were lost")
        self.assertEqual(HA["http"]["trusted_proxies"], ["127.0.0.1/32", "::1/128"])
        self.assertIsNone(HA["http_pending"], "not promoted: HA reverts it after five minutes")
        self.assertIn("bans an address after 5 failed logins", log)
        HA["http_calls"].clear()
        p, _, log = self.run_hook(extra={"HA_LOGIN_SPERRE": "5"})
        self.assertEqual((p.returncode, HA["http_calls"]), (0, ["http/config"]), "the same value twice restarts Home Assistant again: " + log)

    def test_the_http_settings_wait_until_home_assistant_is_running(self):
        """the box, 2026-10-26: right after the apply's restart HA answers but refuses configure
        (NOT_RUNNING); the apply of #150 went red and rolled back"""
        fresh(onboarded=("laib", ADMIN_PW))
        HA["http"]["trusted_proxies"] = ["127.0.0.1/32", "10.0.0.0/8"]
        HA["not_running"] = 3
        p, _, log = self.run_hook(extra={"HA_WAIT_SECONDS": "30", "HA_RETRY_SECONDS": "0"})
        self.assertEqual(p.returncode, 0, log)
        self.assertNotIn("10.0.0.0/8", HA["http"]["trusted_proxies"], log)

    def test_aus_turns_it_off(self):
        fresh(onboarded=("laib", ADMIN_PW))
        HA["http"]["login_attempts_threshold"] = 5
        p, _, log = self.run_hook(extra={"HA_LOGIN_SPERRE": "aus"})
        self.assertEqual((p.returncode, HA["http"]["login_attempts_threshold"]), (0, -1), log)

    def test_without_the_proxy_trust_it_comes_with_the_ban_in_one_restart(self):
        # #724: post-deploy sets the trust itself, so the ban never sees Caddy's 127.0.0.1 for every login
        fresh(onboarded=("laib", ADMIN_PW))
        HA["http"]["use_x_forwarded_for"] = False
        p, _, log = self.run_hook(extra={"HA_LOGIN_SPERRE": "5"})
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(HA["http_calls"], ["http/config", "http/config/configure", "http/config/promote"], log)
        self.assertEqual((HA["http"]["use_x_forwarded_for"], HA["http"]["login_attempts_threshold"]), (True, 5), log)

    def test_a_value_that_is_no_number_is_refused(self):
        fresh(onboarded=("laib", ADMIN_PW))
        p, _, log = self.run_hook(extra={"HA_LOGIN_SPERRE": "fünf"})
        self.assertNotEqual(p.returncode, 0, log)
        self.assertEqual(HA["http_calls"], ["http/config"])
        self.assertIn("HA_LOGIN_SPERRE", log)


HA_DEFAULT_HTTP = {"use_x_forwarded_for": False, "trusted_proxies": [], "ip_ban_enabled": True, "login_attempts_threshold": -1,
                   "server_port": 8123, "cors_allowed_origins": ["https://cast.home-assistant.io"], "created_at": "2026-10-26T08:00:00+00:00",
                   "error": None, "error_message": None}


class ProxyTrust(Hook):
    """#724: Caddy, on this host, reaches HA on 127.0.0.1. HA answers a forwarded request from a proxy it
    does not trust with 400, so post-deploy makes HA trust loopback (use_x_forwarded_for, trusted_proxies
    127.0.0.1/32 and ::1/128) through its HTTP config store, and nothing wider"""

    def test_a_fresh_home_assistant_trusts_loopback_once(self):
        fresh()
        HA["http"] = dict(HA_DEFAULT_HTTP)
        p, handed, log = self.run_hook()
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(HA["http_calls"], ["http/config", "http/config/configure", "http/config/promote"], log)
        self.assertIsNone(HA["http_pending"], "not promoted: HA reverts it after five minutes")
        self.assertTrue(HA["http"]["use_x_forwarded_for"])
        self.assertEqual(HA["http"]["trusted_proxies"], ["127.0.0.1/32", "::1/128"], "loopback only, nothing wider")
        self.assertEqual(HA["http"]["cors_allowed_origins"], ["https://cast.home-assistant.io"], "HA's other HTTP settings were lost")
        self.assertIn("trusts Caddy now", log)
        HA["http_calls"].clear()
        p, _, log = self.run_hook(tokens=handed)
        self.assertEqual((p.returncode, HA["http_calls"]), (0, ["http/config"]), "a second apply restarted Home Assistant again: " + log)

    def test_a_home_assistant_without_any_http_setting_stored(self):
        fresh()
        HA["http"] = {}
        p, _, log = self.run_hook()
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual((HA["http"]["use_x_forwarded_for"], HA["http"]["trusted_proxies"]), (True, ["127.0.0.1/32", "::1/128"]), log)

    def test_the_private_ranges_from_servicebay_are_reduced_to_loopback(self):
        # #729: the box's own .storage/http, carried from ServiceBay: 127.0.0.1 and the private ranges, so a LAN
        # device talking to HA on 8123 could claim any address in X-Forwarded-For. Laib owns the list: one restart
        fresh(onboarded=("laib", ADMIN_PW))
        HA["http"].update(trusted_proxies=["127.0.0.1/32", "192.168.0.0/16", "10.0.0.0/8", "172.16.0.0/12"])
        p, handed, log = self.run_hook()
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(HA["http_calls"], ["http/config", "http/config/configure", "http/config/promote"], log)
        self.assertEqual((HA["http"]["use_x_forwarded_for"], HA["http"]["trusted_proxies"]), (True, ["127.0.0.1/32", "::1/128"]), log)
        self.assertEqual(HA["http"]["cors_allowed_origins"], ["https://cast.home-assistant.io"], "HA's other HTTP settings were lost")
        self.assertIn("192.168.0.0/16", log, "the log names what was removed")
        HA["http_calls"].clear()
        p, _, log = self.run_hook(tokens=handed)
        self.assertEqual((p.returncode, HA["http_calls"]), (0, ["http/config"]), "a second apply restarted Home Assistant again: " + log)

    def test_an_entry_of_its_own_is_removed_and_loopback_is_added(self):
        fresh(onboarded=("laib", ADMIN_PW))
        HA["http"].update(trusted_proxies=["10.0.0.0/8"])
        p, _, log = self.run_hook()
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(HA["http"]["trusted_proxies"], ["127.0.0.1/32", "::1/128"], log)

    def test_forwarded_for_off_is_turned_on(self):
        fresh(onboarded=("laib", ADMIN_PW))
        HA["http"]["use_x_forwarded_for"] = False
        p, _, log = self.run_hook()
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual((HA["http"]["use_x_forwarded_for"], HA["http"]["trusted_proxies"]), (True, ["127.0.0.1/32", "::1/128"]), log)

    def test_the_owners_extra_proxy_from_the_value_stays(self):
        # #729: HA_TRUSTED_PROXIES, the owner's own proxies in values.yml; a bare address is a /32
        fresh(onboarded=("laib", ADMIN_PW))
        HA["http"].update(trusted_proxies=["127.0.0.1/32", "192.168.0.0/16", "10.0.0.0/8"])
        extra = {"HA_TRUSTED_PROXIES": "192.168.178.2, 10.0.0.0/8"}
        p, handed, log = self.run_hook(extra=extra)
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(sorted(HA["http"]["trusted_proxies"]), sorted(["127.0.0.1/32", "::1/128", "192.168.178.2/32", "10.0.0.0/8"]), log)
        HA["http_calls"].clear()
        p, _, log = self.run_hook(tokens=handed, extra=extra)
        self.assertEqual((p.returncode, HA["http_calls"]), (0, ["http/config"]), "the same value twice restarts Home Assistant again: " + log)

    def test_the_same_set_in_another_order_is_no_change(self):
        fresh(onboarded=("laib", ADMIN_PW))
        HA["http"].update(trusted_proxies=["10.0.0.0/8", "::1/128", "127.0.0.1/32"])
        before = dict(HA["http"])
        p, _, log = self.run_hook(extra={"HA_TRUSTED_PROXIES": "10.0.0.0/8"})
        self.assertEqual(p.returncode, 0, log)
        self.assertEqual(HA["http_calls"], ["http/config"], "no change, no restart: " + log)
        self.assertEqual(HA["http"], before)
        self.assertIn("as set", log)

    def test_a_value_that_is_no_address_is_refused_in_german(self):
        fresh(onboarded=("laib", ADMIN_PW))
        HA["http"].update(trusted_proxies=["127.0.0.1/32", "192.168.0.0/16"])
        before = dict(HA["http"])
        p, _, log = self.run_hook(extra={"HA_TRUSTED_PROXIES": "192.168.0.0/16, das ganze LAN"})
        self.assertNotEqual(p.returncode, 0, log)
        self.assertIn("HA_TRUSTED_PROXIES", log)
        self.assertIn("keine IP-Adresse", log)
        self.assertEqual(HA["http_calls"], ["http/config"], "a refused value changes nothing: " + log)
        self.assertEqual(HA["http"], before)

    def test_a_refused_value_on_a_fresh_home_assistant_still_trusts_loopback(self):
        # without the trust home.<domain> answers 400: a typo in the value must not cost the household HA
        fresh()
        HA["http"] = dict(HA_DEFAULT_HTTP)
        p, _, log = self.run_hook(extra={"HA_TRUSTED_PROXIES": "300.1.1.1"})
        self.assertNotEqual(p.returncode, 0, log)
        self.assertEqual((HA["http"]["use_x_forwarded_for"], HA["http"]["trusted_proxies"]), (True, ["127.0.0.1/32", "::1/128"]), log)

    def test_a_refused_configure_is_red_not_green(self):
        fresh(onboarded=("laib", ADMIN_PW))
        HA["http"] = dict(HA_DEFAULT_HTTP, created_at="x")
        HA["http_refuse"] = True
        p, _, log = self.run_hook()
        self.assertNotEqual(p.returncode, 0, log)
        self.assertIn("proxy trust", log)
        self.assertFalse(HA["http"]["use_x_forwarded_for"])

if __name__ == "__main__":
    unittest.main()


class TheVmGrepsTheSentenceThePostDeployPrints(unittest.TestCase):
    """vm-install greps the second apply for the token sentence; twice a consumer was added to the sentence and
    not to the grep (94817391, the names user; #1218, Frage), and vm-install went red on main only."""

    def test_every_token_sentence_the_vm_greps_is_printed(self):
        workflow = (HOOK.parent.parent.parent / ".github" / "workflows" / "vm-install.yml").read_text()
        printed = [l for l in HOOK.read_text().splitlines() if "tokens for the check" in l and "print(" in l]
        self.assertEqual(len(printed), 1, printed)
        grepped = re.findall(r'grep -q "(tokens for the check[^"]*)"', workflow)
        self.assertTrue(grepped, "vm-install greps no token sentence any more")
        for g in grepped:
            self.assertIn(g, printed[0], "vm-install greps a token sentence the post-deploy does not print")

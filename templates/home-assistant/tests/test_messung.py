"""ADR 0037 §9, field bug 2026-12-03: home-assistant-messung.py measures every
integration for laib before and after an apply — here against a fake Home
Assistant and a /config as the box had it the morning meross_lan crashed."""
import importlib.util, json, os, subprocess, sys, tempfile, threading, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "home-assistant-messung.py"

LOG = """2026-12-03 07:16:01.011+01:00 WARNING (SyncWorker_0) [homeassistant.loader] We found a custom integration meross_lan which has not been tested by Home Assistant.
2026-12-03 07:16:05.125+01:00 ERROR (MainThread) [homeassistant.components.cover] Error while setting up meross_lan platform for cover
Traceback (most recent call last):
  File "/config/custom_components/meross_lan/cover.py", line 12, in <module>
AttributeError: module 'homeassistant.helpers.entity' has no attribute 'UNDEFINED'
2026-12-03 07:16:06.000+01:00 ERROR (MainThread) [custom_components.meross_lan] Setup failed for custom integration 'meross_lan'
2026-12-03 07:16:09.125+01:00 ERROR (MainThread) [habluetooth.manager] Missing required permissions for Bluetooth management
"""


def fake_ha(states, entries, status=200):
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            body = {"/api/states": states, "/api/config/config_entries/entry": entries, "/api/config": {"version": "2026.12.0"}}.get(self.path)
            ok = self.headers.get("Authorization") == "Bearer tok"
            self.send_response(status if ok else 401)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def log_message(self, *a):
            pass
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def config(d):
    os.makedirs(os.path.join(d, ".storage"))
    os.makedirs(os.path.join(d, "custom_components", "meross_lan"))
    os.makedirs(os.path.join(d, "custom_components", "senec"))
    reg = [{"entity_id": "cover.garagentor", "platform": "meross_lan"}, {"entity_id": "switch.steckdose", "platform": "meross_lan"},
           {"entity_id": "light.flur", "platform": "hue"}, {"entity_id": "light.alt", "platform": "hue", "disabled_by": "user"},
           {"entity_id": "update.meross_lan_update", "platform": "hacs", "unique_id": "1234"}]
    json.dump({"data": {"entities": reg}}, open(os.path.join(d, ".storage", "core.entity_registry"), "w"))
    json.dump({"data": {"1234": {"domain": "meross_lan", "category": "integration", "full_name": "krahabb/meross_lan"}}}, open(os.path.join(d, ".storage", "hacs.repositories"), "w"))
    json.dump({"domain": "meross_lan", "name": "Meross LAN", "version": "6.0.2", "issue_tracker": "https://github.com/krahabb/meross_lan/issues"},
              open(os.path.join(d, "custom_components", "meross_lan", "manifest.json"), "w"))
    json.dump({"domain": "senec", "version": "2026.11.4", "documentation": "https://github.com/marq24/ha-senec-v3"},
              open(os.path.join(d, "custom_components", "senec", "manifest.json"), "w"))
    open(os.path.join(d, "home-assistant.log"), "w").write(LOG)


class Messung(unittest.TestCase):
    def run_script(self, srv, d, token="tok"):
        env = {"PATH": os.environ["PATH"], "HA_URL": f"http://127.0.0.1:{srv.server_port}", "HA_TOKEN": token, "HA_CONFIG": d}
        return subprocess.run([sys.executable, str(SCRIPT)], env=env, capture_output=True, text=True, timeout=30)

    def test_the_morning_meross_lan_crashed(self):
        # Ablauf L-83
        with tempfile.TemporaryDirectory() as d:
            config(d)
            srv = fake_ha([{"entity_id": "cover.garagentor", "state": "unavailable"}, {"entity_id": "light.flur", "state": "on"}, {"entity_id": "update.meross_lan_update", "state": "on"}],
                          [{"domain": "meross_lan", "title": "Meross LAN", "state": "setup_error"}, {"domain": "hue", "title": "Philips Hue", "state": "loaded"}])
            p = self.run_script(srv, d)
            self.assertEqual(p.returncode, 0, p.stderr)
            m = json.load(open(os.path.join(d, ".laib-messung.json")))
            meross = m["teile"]["meross_lan"]
            self.assertEqual((meross["gesamt"], meross["kaputt"], meross["fehlgeschlagen"]), (2, 2, True))  # no state at all counts as not answering
            self.assertEqual((meross["version"], meross["quelle"], meross["update"], meross["name"]), ("6.0.2", "krahabb/meross_lan", "update.meross_lan_update", "Meross LAN"))
            self.assertEqual(meross["fehler"], 2)
            self.assertEqual(meross["beispiel"], "AttributeError: module 'homeassistant.helpers.entity' has no attribute 'UNDEFINED'")
            self.assertEqual(m["teile"]["hue"], {"gesamt": 1, "kaputt": 0, "name": "Philips Hue"})  # the disabled one does not count
            self.assertEqual(m["teile"]["senec"]["quelle"], "marq24/ha-senec-v3")
            self.assertNotIn("habluetooth", m["teile"])
            self.assertEqual(m["version"], "2026.12.0")
            self.assertIn("nicht erreichbar: meross_lan", p.stdout)

    def test_a_home_assistant_that_does_not_answer_is_not_measured(self):
        with tempfile.TemporaryDirectory() as d:
            config(d)
            p = self.run_script(fake_ha([], []), d, token="falsch")
            self.assertEqual(p.returncode, 1)
            self.assertIn("nicht messbar", p.stderr)
            self.assertFalse(os.path.exists(os.path.join(d, ".laib-messung.json")))

    def test_one_that_is_starting_is_waited_for_until_no_more_comes_back(self):
        """Field bug 2026-12-29: measured two seconds after the backup's restart, it was refused, and nothing was compared."""
        spec = importlib.util.spec_from_file_location("messung", SCRIPT)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        weg, da = {"state": "unavailable"}, {"state": "on"}
        states = [[weg, weg, weg], [weg, weg, da], [weg, da, da]] + [[weg, da, da]] * 9
        config = [ConnectionRefusedError(), ConnectionRefusedError(), {"state": "STARTING"}, {"state": "RUNNING"}]
        asked = []

        def get(base, token, path):
            asked.append(path)
            r = (states if path == "/api/states" else config).pop(0)
            if isinstance(r, Exception):
                raise r
            return r
        m.get = get
        m.settled("", "", 5, 0)
        self.assertEqual(asked, ["/api/config"] * 4 + ["/api/states"] * 7)
        asked.clear()
        config.append({"state": "RUNNING"})
        m.settled("", "", 5, 0)
        self.assertEqual(asked, ["/api/config"], "one that runs is measured at once")

    def test_the_unit_runs_it_in_the_container_with_the_token_off_argv(self):
        unit = (SCRIPT.parent / "home-assistant-messung.service").read_text()
        self.assertIn("StandardInput=file:%h/.config/containers/systemd/home-assistant/home-assistant-messung.py", unit)
        self.assertIn("podman exec -i -e HA_TOKEN systemd-home-assistant python3 -", unit)
        self.assertNotIn("[Install]", unit)


if __name__ == "__main__":
    unittest.main()

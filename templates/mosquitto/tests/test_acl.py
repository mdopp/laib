"""#1286: an ACL per login. mosquitto's acl_file is rendered from logins.json
by both hooks; the broker then lets each login read and send only its topics
and refuses a login without a `user` section everything.

The file is checked twice: byte for byte against tests/acl.golden (what the
broker gets on the box with MQTT_USER homeassistant), and by meaning, with a
small evaluator of mosquitto's acl_file rules (security_default.c: topics
before the first `user` line are the anonymous clients', a `user` section is
that login's only, `+` one level, `#` the rest, a pattern starting with a
wildcard never reaches a `$` topic). The evaluator is this test's reading of
mosquitto, not the broker: whether the real broker takes the file is seen on
the box (`laib status mosquitto` counts the same devices, HA still shows the
Scanner)."""
import importlib.util, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))   # CI runs templates/*/tests/test_*.py from the repo's root
from test_hooks import HERE, USER, Box

GOLDEN = Path(__file__).resolve().parent / "acl.golden"


def parse(text):
    """acl_file → {login: [(access, pattern)]}; None is the anonymous clients'"""
    rules, who = {None: []}, None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        word, _, rest = line.partition(" ")
        if word == "user":
            who = rest.strip()
            rules.setdefault(who, [])
        elif word == "topic":
            parts = rest.split()
            access, pattern = (parts[0], parts[1]) if len(parts) == 2 else ("readwrite", parts[0])
            rules[who].append((access, pattern))
        else:
            raise AssertionError(f"a line the test does not model (pattern lines would reach every login): {line}")
    return rules


def matches(pattern, topic):
    if topic.startswith("$") and pattern[:1] in ("+", "#"):
        return False
    p, t = pattern.split("/"), topic.split("/")
    for i, level in enumerate(p):
        if level == "#":
            return True
        if i >= len(t) or (level != "+" and level != t[i]):
            return False
    return len(p) == len(t)


def allowed(rules, login, access, topic):
    return any(matches(pat, topic) and (a == "readwrite" or a == access) for a, pat in rules.get(login, []))


def scan_topics():
    """the topics scan-mqtt really uses: its own module's names, so the ACL cannot drift from it"""
    spec = importlib.util.spec_from_file_location("scan_mqtt", HERE.parent / "scan" / "scan-mqtt.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Acl(unittest.TestCase):
    def setUp(self):
        self.box = Box(tempfile.mkdtemp())
        self.box.apply(first=True)
        self.text = (self.box.cfg / "acl").read_text()
        self.rules = parse(self.text)

    def test_the_rendered_acl_is_the_golden_file(self):
        self.assertEqual(self.text, GOLDEN.read_text(), "acl differs from tests/acl.golden; if the change is meant, write the new file there")

    def test_the_broker_is_told_to_use_it(self):
        conf = (self.box.cfg / "mosquitto.conf").read_text()
        self.assertIn("acl_file /mosquitto/config/acl\n", conf)
        self.assertIn("allow_anonymous false\n", conf)

    def test_nothing_for_anonymous_and_no_pattern_for_everyone(self):
        self.assertEqual(self.rules[None], [], "a topic line before the first user line is the anonymous clients'")
        self.assertNotIn("\npattern ", self.text)

    def test_home_assistant_and_the_devices_keep_every_topic_and_the_check_its_sys(self):
        for t in ("zigbee2mqtt/tuer/set", "homeassistant/lock/nuki/config", "laib/scan/befehl", "tele/sensor/STATE"):
            self.assertTrue(allowed(self.rules, USER, "write", t), t)
            self.assertTrue(allowed(self.rules, USER, "read", t), t)
        self.assertTrue(allowed(self.rules, USER, "read", "$SYS/broker/clients/connected"), "mosquitto-check reads $SYS as MQTT_USER (#785)")

    def test_scan_reaches_only_its_own_topics(self):
        m = scan_topics()
        own = [m.BEFEHL, m.ZUSTAND, m.DA, f"{m.PREFIX}/button/{m.NODE}/haushalt/config", f"{m.PREFIX}/sensor/{m.NODE}/zustand/config"]
        for t in own:
            self.assertTrue(allowed(self.rules, "scan", "write", t), t)
            self.assertTrue(allowed(self.rules, "scan", "read", t), t)
        # its subscription to its own configs (the leftovers it clears) is inside its pattern
        self.assertTrue(allowed(self.rules, "scan", "read", f"{m.PREFIX}/button/{m.NODE}/anna/config"))
        for t in ("zigbee2mqtt/tuer/set", "homeassistant/lock/nuki/config", "homeassistant/status",
                  "nuki/123/lockAction", "laib/andere/befehl", "$SYS/broker/clients/connected"):
            self.assertFalse(allowed(self.rules, "scan", "write", t), t)
            self.assertFalse(allowed(self.rules, "scan", "read", t), t)

    def test_a_login_without_declared_topics_gets_nothing(self):
        passwd = self.box.cfg / "passwd"
        passwd.write_text(passwd.read_text() + "tuer:$7$101$AAAA$BBBB\n")   # a login added by hand
        out = self.box.apply(first=True)
        rules = parse((self.box.cfg / "acl").read_text())
        self.assertNotIn("tuer", rules)
        for t in ("#", "zigbee2mqtt/tuer/set", "tuer/state", "$SYS/broker/uptime"):
            self.assertFalse(allowed(rules, "tuer", "read", t), t)
            self.assertFalse(allowed(rules, "tuer", "write", t), t)
        self.assertIn("login tuer is in passwd but not in logins.json", out, "the hook says which login is now refused")

    def test_every_login_post_deploy_makes_has_its_topics(self):
        for u in self.box.broker:
            self.assertIn(u, self.rules, f"{u} logs in but the ACL gives it nothing")
            self.assertTrue(self.rules[u])

    def test_an_apply_without_pre_start_writes_the_same_acl(self):
        (self.box.cfg / "acl").unlink()
        self.box.apply(first=False)
        self.assertEqual((self.box.cfg / "acl").read_text(), self.text)
        self.assertEqual(oct((self.box.cfg / "acl").stat().st_mode & 0o777), "0o600")

    def test_the_acl_is_handed_to_the_brokers_user(self):
        log = (Path(self.box.root) / "chown.log").read_text()
        self.assertRegex(log, r"1883:1883 .*/mosquitto/config/acl")

    def test_the_conf_never_names_a_missing_acl(self):
        with tempfile.TemporaryDirectory() as d:
            b = Box(d)
            b.hook("pre-start")
            self.assertTrue((b.cfg / "acl").exists())


if __name__ == "__main__":
    unittest.main()

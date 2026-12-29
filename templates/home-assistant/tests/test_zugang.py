"""zugang.py against a fake Home Assistant: whose access ended is signed out,
also on the phone's app, and only that one (owner 2026-12-29)."""
import contextlib, importlib.util, io, json, os, unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parent.parent / "zugang.py"


class FakeWS:
    def __init__(self, users):
        self.users, self.calls = users, []

    def __call__(self, type, **kw):
        if type == "config/auth/list":
            return self.users
        self.calls.append((type.rsplit("/", 1)[1], *kw.values()))

    def close(self):
        self.calls.append("closed")


class Zugang(unittest.TestCase):
    def ende(self, users, *who):
        os.environ["LAIB_SECRET_HA_NAMES_TOKEN"] = "t"
        spec = importlib.util.spec_from_file_location("zugang", TOOL)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        ws = FakeWS(users)
        m.names.WS = lambda base, token: ws
        with contextlib.redirect_stdout(io.StringIO()) as o, contextlib.suppress(SystemExit):
            m.ende(*who)
        return ws.calls, o.getvalue()

    USERS = [{"id": "1", "username": "laib", "name": "Laib"}, {"id": "2", "username": None, "name": "Anna Muster"},
             {"id": "3", "username": "ben", "name": "Ben"}, {"id": "4", "username": None, "name": "ben", "system_generated": True}]

    def test_a_person_from_the_family_login_by_name(self):
        self.assertEqual(self.ende(self.USERS, "anna", "a@box.test", "Anna Muster")[0], [("update", "2", False), ("update", "2", True), "closed"])

    def test_one_with_a_password_of_home_assistants_own_loses_it(self):
        self.assertEqual(self.ende(self.USERS, "ben", "b@box.test", "Ben")[0], [("delete", "ben"), ("update", "3", False), ("update", "3", True), "closed"])

    def test_nobody_there_and_two_of_one_name(self):
        self.assertEqual(self.ende(self.USERS, "carla", "c@box.test", "Carla")[0], ["closed"])
        calls, said = self.ende(self.USERS + [{"id": "5", "username": None, "name": "Anna Muster"}], "anna", "a@box.test", "Anna Muster")
        self.assertEqual(calls, ["closed"])
        self.assertIn("2 Personen", json.loads(said)["error"])


if __name__ == "__main__":
    unittest.main()

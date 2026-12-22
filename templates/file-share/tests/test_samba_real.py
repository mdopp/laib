"""The network drive on the real Samba image, as the unit starts it: smbclient as two people and the shared account."""
import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from samba_box import Box, SHARED, required


@unittest.skipUnless(required(), "no podman")
class Drive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.box = Box()
        cls.addClassCleanup(cls.box.close)

    def ok(self, *a, **kw):
        code, out = self.box.smb(*a, **kw)
        self.assertEqual(code, 0, out + self.box.logs())
        return out

    # Ablauf L-168
    def test_who_still_comes_the_old_way_is_noted(self):
        seen = self.box.accounts / "seen"
        self.ok("data", "anna", "ls")
        self.assertEqual([p.name for p in (seen / "shared").iterdir()], [], "a person's own account is no one's business")
        self.ok("data", SHARED, "ls")
        self.assertEqual([p.name for p in (seen / "shared").iterdir()], ["127.0.0.1"])
        self.assertEqual([p.name for p in (seen / "smb2").iterdir()], [])
        self.ok("data", "anna", "ls", "-m", "SMB2_10")
        self.assertEqual([p.name for p in (seen / "smb2").iterdir()], ["127.0.0.1"])
        self.assertNotIn("anna", " ".join(str(p) for p in seen.rglob("*")))


if __name__ == "__main__":
    unittest.main()

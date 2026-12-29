"""#785: file-share-check.py writes the share's detail line for the Box page:
the space left on the share's disk (statvfs) and who has a network-drive
password (samba-accounts.sh's status file). A part that cannot be measured
says so, never a number."""
import json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "file-share-check.py"


def run(accounts="admin 0\ncdopp 1761400000\nmdopp 1761500000\n", share=None, seen=None):
    d, acc = tempfile.mkdtemp(), tempfile.mkdtemp()
    if accounts is not None:
        Path(acc, "status").write_text(accounts)
    for name, days in (seen or {}).items():   # samba-seen.sh's record: file, last connection days ago
        f = Path(acc, "seen", name)
        for sub in ("shared", "smb2"):
            Path(acc, "seen", sub).mkdir(parents=True, exist_ok=True)
        f.touch(); os.utime(f, (time.time() - days * 86400,) * 2)
    env = {"PATH": os.environ["PATH"], "ACCOUNTS_DIR": acc, "SHARE_DIR": share or tempfile.gettempdir(), "STATUS_DIR": d}
    r = subprocess.run([sys.executable, "-"], input=SCRIPT.read_text(), text=True, capture_output=True, env=env, timeout=60)
    with open(os.path.join(d, "laib-status.json")) as f:
        return r, json.load(f)


class Check(unittest.TestCase):
    def test_space_and_accounts(self):
        r, st = run()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(st["detail"], r"^\d+(,\d)? (TB|GB) frei von \d+(,\d)? (TB|GB) · Netzlaufwerk: 2 von 3 Personen mit Passwort$")
        self.assertEqual([f["topic"] for f in st["findings"]], ["netzlaufwerk.admin"])   # #1168: admin has none

    def test_a_member_without_password_asks_for_their_task(self):
        # #1168: one ask per member without a password, for that person, the way to Homes' page;
        # the finding's words name nobody (the admins read the count), and a name the kernel
        # could not take as a login asks for nothing
        _, st = run(accounts="anna 0\nbert 1761400000\nCarl 0\nmdopp 0\n")
        self.assertIn("Netzlaufwerk: 1 von 4 Personen mit Passwort", st["detail"])
        asks = {f["topic"]: f for f in st["findings"]}
        self.assertEqual(sorted(asks), ["netzlaufwerk.anna", "netzlaufwerk.mdopp"])
        a = asks["netzlaufwerk.anna"]
        self.assertEqual((a["severity"], a["neue_aufgabe"]["fuer"], a["neue_aufgabe"]["weg"]), ("info", "person:anna", {"seite": "/netzlaufwerk"}))
        self.assertEqual(a["neue_aufgabe"]["titel"], "Netzlaufwerk-Passwort festlegen")
        self.assertNotIn("anna", a["detail"])
        self.assertFalse(a.get("unmeasured"))
        _, st = run(accounts="anna 1761400000\n")
        self.assertEqual(st["findings"], [], "everyone has one: nothing asked, an open task closes")

    def test_who_still_comes_the_old_way(self):
        def said(**kw):
            _, st = run(accounts="anna 1761400000\n", **kw)
            return {f["topic"]: f["detail"] for f in st["findings"]}
        self.assertEqual(said(), {})
        got = said(seen={"since": 5, "shared/192.168.1.20": 1, "shared/192.168.1.21": 40, "smb2/192.168.1.30": 2})
        self.assertIn("192.168.1.20 am ", got["netzlaufwerk-gemeinsames-konto"])
        self.assertNotIn("192.168.1.21", got["netzlaufwerk-gemeinsames-konto"])   # not for a month: gone
        self.assertIn("192.168.1.30 am ", got["netzlaufwerk-unverschluesselt"])
        self.assertEqual(said(seen={"since": 5}), {}, "five days say nothing yet")
        got = said(seen={"since": 31, "shared/192.168.1.21": 40})
        self.assertEqual(list(got), ["netzlaufwerk-gemeinsames-konto"])
        self.assertIn("kann weg", got["netzlaufwerk-gemeinsames-konto"])

    def test_size_words(self):
        sys.path.insert(0, str(SCRIPT.parent))
        import importlib.util
        spec = importlib.util.spec_from_file_location("fsc", SCRIPT)
        m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        self.assertEqual(m.size(1_234_000_000_000), "1,2 TB")
        self.assertEqual(m.size(420_800_000_000), "420,8 GB")
        self.assertEqual(m.size(3_600_000_000_000), "3,6 TB")

    def test_no_share_is_not_measured_the_rest_stays(self):
        _, st = run(share="/gibt/es/nicht")
        self.assertIn("Speicherplatz nicht gemessen", st["detail"])
        self.assertIn("Netzlaufwerk: 2 von 3 Personen mit Passwort", st["detail"])
        self.assertTrue(any(f.get("unmeasured") for f in st["findings"]))

    def test_no_accounts_yet(self):
        _, st = run(accounts=None)
        self.assertIn("frei von", st["detail"])
        self.assertNotIn("Netzlaufwerk", st["detail"], "no status file yet: nothing to say about passwords")


if __name__ == "__main__":
    unittest.main()

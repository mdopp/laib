"""The network drive on the real Samba image, as the unit starts it: smbclient as two people and the shared account.
Each rule of smb.conf and samba-accounts.sh has its test here."""
import re, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from samba_box import Box, SHARED, required

MINE, PHOTOS, OLD, ALL = "Meine Dateien", "Meine Fotos", "Mein bisheriger Ordner", "Gemeinsam"


def tree(data):
    """a grown share: private folders of three kinds, copies Syncthing kept, links that lead there"""
    for f, text in {"personen/ben/geheim.txt": "ben", "photos/ben/bild.jpg": "ben", "Ben/alt.txt": "ben", "personen/olda/geheim.txt": "olda",
                    "olda/alt.txt": "olda", ".stversions/Ben/alt.txt": "ben", "photos/anna/bild.jpg": "anna", "anna/alt.txt": "anna",
                    "photos/shared/urlaub.jpg": "alle", "music/lied.mp3": "alle", "music/live/lied.mp3": "alle", "notes/a.md": "alle"}.items():
        (data / f).parent.mkdir(parents=True, exist_ok=True)
        (data / f).write_text(text)
    for link, to in {"ordner": "../Ben", "datei": "../Ben/alt.txt", "person": "../personen/ben", "foto": "../photos/ben/bild.jpg", "kopie": "../.stversions/Ben/alt.txt",
                     "baum": "/tree/Ben", "etc": "/etc", "live2": "live"}.items():
        (data / "music" / link).symlink_to(to)


class Real(unittest.TestCase):
    def ok(self, *a, **kw):
        code, out = self.box.smb(*a, **kw)
        self.assertEqual(code, 0, out + self.box.logs())
        self.assertNotIn("NT_STATUS", out)
        return out

    def no(self, *a, **kw):
        _, out = self.box.smb(*a, **kw)
        self.assertRegex(out, r"NT_STATUS_(ACCESS_DENIED|OBJECT_\w+_NOT_FOUND|BAD_NETWORK_NAME|NOT_SUPPORTED|LOGON_FAILURE|CONNECTION_\w+|INVALID_\w+)")
        return out


    def none(self, commands):
        """anna in the common share: each command ends in an error of its own"""
        _, out = self.box.smb(ALL, "anna", "; ".join(commands))
        self.assertEqual(len(re.findall("NT_STATUS_", out)), len(commands), out)


@unittest.skipUnless(required(), "no podman")
class Drive(Real):
    @classmethod
    def setUpClass(cls):
        cls.box = Box(admins=["ben"], tree=tree)
        cls.addClassCleanup(cls.box.close)

    # Ablauf L-213
    def test_a_person_sees_their_own_shares_and_the_common_one(self):
        self.assertEqual(self.box.shares("anna"), sorted([ALL, OLD, PHOTOS, MINE]))
        self.assertEqual(self.box.shares("ben"), sorted([ALL, OLD, PHOTOS, MINE, "werkstatt"]))
        self.assertEqual(self.box.shares(SHARED), [ALL], "the shared account is nobody")
        self.ok(MINE, "anna", "put /etc/hostname brief.txt")
        self.assertTrue((self.box.data / "personen/anna/brief.txt").exists())
        self.assertIn("geheim.txt", self.ok(MINE, "ben", "ls"))
        self.assertIn("geheim.txt", self.ok(MINE, "Ben", "ls"), "a phone writes the name with a capital")
        self.assertNotIn("geheim", self.ok(MINE, "anna", "recurse; ls"))
        self.assertIn("alt.txt", self.ok(OLD, "ben", "ls"))
        self.assertIn("bild.jpg", self.ok(PHOTOS, "ben", "ls"))

    def test_nobody_reaches_another_persons_files_through_the_common_share(self):
        for who in ("anna", "ben", SHARED):   # ben is an admin: no exception over Samba
            for share in (ALL, "data"):
                out = self.ok(share, who, "recurse; ls")
                self.assertIn("lied.mp3", out)
                self.assertIn("urlaub.jpg", out)
                self.assertNotRegex(out, r"(?i)\bben\b|olda|geheim|alt\.txt|bild\.jpg|stversions|personen|passwd")
        self.none([f'ls "{p}\\*"' for p in ("Ben", "ben", "BEN", "olda", "personen", "personen\\ben", "photos\\ben", "PHOTOS\\Ben", ".stversions", ".stversions\\Ben",
                     "music\\..\\Ben", "music\\ordner", "music\\person", "music\\baum", "music\\etc", "@GMT-2026.12.01-00.00.00\\Ben")])
        for path in ("Ben\\alt.txt", "ben\\alt.txt", "music\\datei", "music\\foto", "music\\kopie", "music\\baum\\alt.txt", "personen\\ben\\geheim.txt"):
            with self.subTest(path=path):
                self.none([f'get "{path}" /tmp/x', f'put /etc/hostname "{path}"', f'rename "{path}" weg.txt', f'del "{path}"'])
        self.none(["mkdir BEN", "rename music\\live ben\\live", "rename notes ben"])
        self.assertEqual((self.box.data / "Ben/alt.txt").read_text(), "ben")
        self.assertNotIn("geheim", self.box.smb(MINE, "anna", "ls ..\\ben\\*; cd ..; ls; cd ben; ls")[1])

    def test_links_inside_the_common_share_still_work(self):
        self.assertIn("lied.mp3", self.ok(ALL, "anna", "ls music\\live2\\*"))

    def test_the_covered_folders_are_empty_for_the_container_too(self):
        code, out = self.box.sh("ls -A /data/personen; ls /data/photos")
        self.assertEqual((code, out.split()), (0, ["urlaub.jpg"]))

    def test_only_encrypted_no_guest(self):
        self.no(ALL, "anna", "ls", "-m", "SMB2_10")
        self.no(ALL, "anna", "ls", "-m", "NT1")
        code, out = self.box.sh("smbclient //127.0.0.1/Gemeinsam -N -c ls; smbclient //127.0.0.1/Gemeinsam -U niemand%x -c ls; smbclient -N -L 127.0.0.1")
        self.assertNotRegex(out, "Disk|music")
        code, out = self.box.sh("testparm -sv 2>/dev/null")
        for line in ("server smb encrypt = required", "server signing = required", "ntlm auth = ntlmv2-only", "map to guest = Never", "wide links = No", "server min protocol = SMB3_00", "restrict anonymous = 2"):
            self.assertIn("\t" + line.lower() + "\n", out.lower())
        self.no(ALL, "anna", "ls", password="falsch")
        self.box.wait(lambda: "[anna]" in self.box.logs() and "NT_STATUS_WRONG_PASSWORD" in self.box.logs(), "the failed login's line (#703)", 10)
        self.assertNotIn("status [NT_STATUS_OK]", self.box.logs())

    # Ablauf L-214
    def test_what_is_deleted_waits_in_the_bin_of_the_same_people(self):
        d = self.box.data
        self.ok(ALL, "anna", "del music\\live\\lied.mp3; del photos\\urlaub.jpg")
        self.assertEqual((d / "Papierkorb/music/live/lied.mp3").read_text(), "alle")
        self.assertEqual((d / "Papierkorb/photos/urlaub.jpg").read_text(), "alle")   # another mount: crossrename
        self.ok(MINE, "ben", "put /etc/hostname weg.txt; del weg.txt")
        self.ok(PHOTOS, "ben", "put /etc/hostname weg.jpg; del weg.jpg")
        self.ok(OLD, "ben", "put /etc/hostname weg.txt; del weg.txt")
        out = self.ok(MINE, "ben", "recurse; ls Papierkorb\\*")
        for f in ("Papierkorb/weg.txt", "Papierkorb/Fotos/weg.jpg", "Papierkorb/Bisheriger Ordner/weg.txt"):
            self.assertTrue((d / "personen/ben" / f).exists(), f)
            self.assertIn(f.rsplit("/", 1)[1], out)
        self.assertNotIn("weg", self.ok(ALL, "anna", "recurse; ls Papierkorb\\*"))
        self.ok(ALL, "anna", "put /etc/hostname music/live/lied.mp3; put /etc/hostname photos/urlaub.jpg")
        self.ok(ALL, "anna", "del Papierkorb\\music\\live\\lied.mp3; del Papierkorb\\photos\\urlaub.jpg")
        self.assertFalse((d / "Papierkorb/music/live/lied.mp3").exists(), "deleted from the bin is gone")

    def test_the_werkstatt_share_is_the_admins_and_keeps_its_owner(self):
        self.no("werkstatt", "anna", "ls")
        self.no("werkstatt", SHARED, "ls")
        self.box.sh("chown 1000:1000 /werkstatt")
        self.ok("werkstatt", "ben", "put /etc/hostname a.txt")
        self.assertEqual(self.box.sh("stat -c %u /werkstatt/a.txt")[1].strip(), "1000")

    # Ablauf L-212
    def test_who_still_comes_the_old_way_is_noted(self):
        seen = self.box.accounts / "seen"
        for f in (seen / "shared").glob("*"):
            f.unlink()
        self.ok(ALL, "anna", "ls")
        self.assertEqual([p.name for p in (seen / "shared").iterdir()], [], "a person's own account is no one's business")
        self.ok("data", SHARED, "ls")
        self.assertEqual([p.name for p in (seen / "shared").iterdir()], ["127.0.0.1"])
        self.assertNotIn("anna", " ".join(str(p) for p in seen.rglob("*")))

    def test_the_drive_is_announced_and_holds_few_rights(self):
        for daemon in ("avahi-daemon", "wsdd2"):
            self.box.wait(lambda: not self.box.sh("pidof " + daemon)[0], daemon, 20)
        self.assertNotIn("Failed to", self.box.logs())
        self.assertEqual(self.box.sh("grep NoNewPrivs /proc/1/status")[1].split()[-1], "1")
        caps = int(self.box.sh("grep CapBnd /proc/1/status")[1].split()[-1], 16)
        self.assertFalse(caps & (1 << 21 | 1 << 19 | 1 << 2 | 1 << 12 | 1 << 13), "SYS_ADMIN, SYS_PTRACE, DAC_READ_SEARCH, NET_ADMIN, NET_RAW")


@unittest.skipUnless(required(), "no podman")
class People(Real):
    def setUp(self):
        self.box = None

    def start(self, **kw):
        self.box = Box(tree=tree, **kw)
        self.addCleanup(self.box.close)

    def test_who_comes_and_who_goes(self):
        self.start(members=("anna", "ben"))
        self.box.members(["anna", "carl"])
        self.box.password("carl")
        self.ok(MINE, "carl", "put /etc/hostname a.txt")
        self.no(MINE, "ben", "ls")
        self.no(ALL, "ben", "ls")
        self.no(ALL, "anna", "ls Ben\\*")    # gone, still private
        self.no(ALL, "anna", "ls olda\\*")

    # Ablauf L-216
    def test_a_phone_is_its_person_until_it_is_removed(self):
        self.start(admins=("anna",))
        anna, ben = self.box.phone("anna", "0a1b2c3d4e5f"), self.box.phone("ben", "ffeeddccbbaa")
        self.assertIn("werkstatt", self.box.shares("anna"))   # an admin, on the PC
        self.assertEqual(self.box.shares(anna), [s for s in self.box.shares("anna") if s != "werkstatt"])
        self.no("werkstatt", anna, "ls")
        self.assertEqual(self.box.shares(ben), self.box.shares("ben"))
        self.assertNotIn("werkstatt", self.box.shares(ben))
        self.ok(MINE, anna, "put /etc/hostname vom-handy.txt")
        self.assertIn("vom-handy.txt", self.ok(MINE, "anna", "ls"))
        self.assertNotIn("vom-handy.txt", self.ok(MINE, ben, "recurse; ls"))
        self.ok(MINE, anna, "del vom-handy.txt")
        self.assertIn("vom-handy.txt", self.ok(MINE, "anna", "ls Papierkorb\\*"))
        self.assertNotRegex(self.ok(ALL, anna, "recurse; ls"), r"(?i)\bben\b|olda|geheim")
        # connections that stay open while the phone is removed
        self.box.sh("echo 'touch /tmp/$1.on; while [ ! -e /tmp/go ]; do sleep 0.2; done' > /tmp/hold")
        for who in (anna, "anna"):
            self.box.sh(f"(printf 'ls\\n!sh /tmp/hold {who}\\nls\\n' | smbclient '//127.0.0.1/{MINE}' -U {who}%pw-{who}-1 >/tmp/{who}.out 2>&1; touch /tmp/{who}.done) >/dev/null 2>&1 &")
            self.box.wait(lambda: not self.box.sh(f"ls /tmp/{who}.on")[0], "the open connection", 20)
        self.box.line("forget 0a1b2c3d4e5f")
        self.box.wait(lambda: "0a1b2c3d4e5f" not in self.box.sh("cat /samba-accounts/devices; smbstatus -p")[1], "the phone gone", 20)
        self.box.sh("touch /tmp/go")
        self.box.wait(lambda: not self.box.sh(f"ls /tmp/{anna}.done /tmp/anna.done")[0], "both clients", 40)
        self.assertRegex(self.box.sh(f"cat /tmp/{anna}.out")[1], "NT_STATUS_CONNECTION_")
        self.assertNotIn("NT_STATUS", self.box.sh("cat /tmp/anna.out")[1])
        self.no(ALL, anna, "ls")
        # ben leaves the household: his phone goes without anybody telling Samba about it
        self.box.members(["anna"])
        self.box.wait(lambda: "ffeeddccbbaa" not in self.box.sh("cat /samba-accounts/devices")[1], "ben's phone gone")
        self.no(ALL, ben, "ls")

    def test_without_a_member_list_nothing_is_open(self):
        self.start()
        (self.box.accounts / "members").unlink()
        self.box.sh("sh /laib/samba-accounts.sh shares")
        self.no(ALL, SHARED, "ls")
        self.no(ALL, "anna", "ls")


if __name__ == "__main__":
    unittest.main()

"""file-share's Samba accounts (#296): samba-members.py reads who may have
one from LLDAP, samba-accounts.sh keeps the passdb in step and takes each
person's password from Homes through a FIFO.

LLDAP is a fake GraphQL server; pdbedit, smbpasswd, adduser, deluser and id
are fakes over a passdb text file in smbpasswd's format, which record their
argv and what reached their stdin. The script runs under bash here (the
image's busybox ash on the box; the VM proves that one, vm-install).

#214: no password on any argv, none in the output."""
import base64, json, os, shutil, signal, subprocess, sys, tempfile, threading, time, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
MEMBERS, ACCOUNTS = HERE / "samba-members.py", HERE / "samba-accounts.sh"
READER_PW = "-r3ader_pw"
LLDAP = {"up": True, "groups": {}}


class FakeLLDAP(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if not LLDAP["up"]:
            self.send_response(503); self.end_headers(); return
        if self.path == "/auth/simple/login":
            if body != {"username": "file-share", "password": READER_PW}:
                self.send_response(401); self.end_headers(); return
            out = {"token": "jwt"}
        elif self.headers.get("Authorization") != "Bearer jwt":
            self.send_response(401); self.end_headers(); return
        else:
            out = {"data": {"groups": [{"displayName": g, "users": [{"id": u} for u in us]} for g, us in LLDAP["groups"].items()]}}
        data = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class Members(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), FakeLLDAP)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        LLDAP.update(up=True, groups={"family": ["anna", "ben", "Bad Name"], "admins": ["core", "anna"], "lldap_strict_readonly": ["file-share", "radicale"], "gaeste": ["gast"]})

    def tearDown(self):
        shutil.rmtree(self.dir)

    def run_once(self, pw=READER_PW):
        env = dict(os.environ, LLDAP_URL=f"http://127.0.0.1:{self.srv.server_port}", ACCOUNTS_DIR=self.dir, LDAP_PASSWORD=pw)
        return subprocess.run([sys.executable, str(MEMBERS), "--once"], env=env, capture_output=True, text=True, timeout=30)

    def members(self):
        return Path(self.dir, "members").read_text()

    def test_family_and_admins_only_one_name_a_line(self):
        r = self.run_once()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.members(), "anna\nben\ncore\n")
        self.assertIn("Bad Name", r.stdout + r.stderr)   # said, not taken
        self.assertNotIn(READER_PW, r.stdout + r.stderr)

    def test_the_werkstatts_test_account_gets_no_samba_account(self):
        # laib#1577: pruefer is in family for the pages only
        LLDAP["groups"].update(family=["anna", "ben", "pruefer"], laib_pruefer=["pruefer"])
        r = self.run_once()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.members(), "anna\nben\ncore\n")

    def test_the_admins_have_their_own_list_for_the_werkstatt_share(self):
        # #666: the Werkstatt share is the admins' only; family alone is not enough
        r = self.run_once()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(Path(self.dir, "admins").read_text(), "anna\ncore\n")

    def test_lldap_down_or_login_refused_leaves_the_list(self):
        Path(self.dir, "members").write_text("anna\n")
        LLDAP["up"] = False
        r = self.run_once()
        self.assertEqual(self.members(), "anna\n")
        self.assertIn("stays", r.stderr)
        LLDAP["up"] = True
        r = self.run_once(pw="wrong")
        self.assertEqual(self.members(), "anna\n")
        self.assertNotIn("wrong", r.stdout + r.stderr)


A, B = "0a1b2c3d4e5f", "ffeeddccbbaa"   # two phones' ids in Homes
FAKES = {
    # passdb lines: name:uid:LM:NT:[U          ]:LCT-HEX:. As the real one, pdbedit -L stops
    # at the first entry whose POSIX account is missing ("smbpasswd database is corrupt!")
    "pdbedit": r'''#!/bin/bash
echo "pdbedit $*" >> "$FAKE/argv"
case "$1" in
  -L) while IFS=: read -r n rest; do grep -qx "$n" "$FAKE/posix" || { echo "corrupt: $n" >&2; exit 0; }
        if [ "$2" = -w ]; then echo "$n:$rest"; else echo "$n:${rest%%:*}"; fi; done < "$FAKE/passdb" ;;
  -x) grep -q "^$3:" "$FAKE/passdb" || exit 1; grep -v "^$3:" "$FAKE/passdb" > "$FAKE/p.tmp"; mv "$FAKE/p.tmp" "$FAKE/passdb" ;;
esac''',
    "smbpasswd": r'''#!/bin/bash
echo "smbpasswd $*" >> "$FAKE/argv"
[ "$1" = -e ] && exit 0
u="${@: -1}"
grep -qx "$u" "$FAKE/posix" || exit 1
IFS= read -r a; IFS= read -r b
[ "$a" = "$b" ] || exit 1
printf '%s %s\n' "$u" "$a" >> "$FAKE/stdin"
grep -v "^$u:" "$FAKE/passdb" > "$FAKE/p.tmp"; mv "$FAKE/p.tmp" "$FAKE/passdb"
printf '%s:1000:XX:NT:[U          ]:LCT-%X:\n' "$u" "$(date +%s)" >> "$FAKE/passdb"''',
    "adduser": '#!/bin/bash\necho "adduser $*" >> "$FAKE/argv"; echo "${@: -1}" >> "$FAKE/posix"',
    "deluser": '#!/bin/bash\necho "deluser $*" >> "$FAKE/argv"; grep -vx "$1" "$FAKE/posix" > "$FAKE/x.tmp"; mv "$FAKE/x.tmp" "$FAKE/posix"',
    "id": '#!/bin/bash\ngrep -qx "${@: -1}" "$FAKE/posix"',
    "smbstatus": '#!/bin/bash\necho "PID     Username"; cat "$FAKE/open" 2>/dev/null',
    "smbcontrol": '#!/bin/bash\necho "smbcontrol $*" >> "$FAKE/argv"',
}


class Accounts(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.fake, self.dir, self.bin = self.root / "fake", self.root / "accounts", self.root / "bin"
        for d in (self.fake, self.dir, self.bin, self.root / "tree/personen"):
            d.mkdir(parents=True)
        for n, body in FAKES.items():
            (self.bin / n).write_text(body)
            (self.bin / n).chmod(0o755)
        # ServiceBay's passdb on a migrated box: anna and olda, and the shared account
        (self.fake / "passdb").write_text("samba:1000:XX:NT:[U          ]:LCT-6A000000:\nanna:1001:XX:NT:[U          ]:LCT-6A000001:\nolda:1002:XX:NT:[U          ]:LCT-6A000002:\n")
        (self.fake / "posix").write_text("samba\n")      # the entrypoint made the shared one; a restart lost the rest
        for f in ("argv", "stdin"):
            (self.fake / f).write_text("")
        self.proc = None

    def tearDown(self):
        self.stop()
        shutil.rmtree(self.root)

    def stop(self):
        # #913: the script and every fake it started are one process group;
        # all of it goes, and is gone, before anyone removes the folders
        if not self.proc:
            return
        pgid = self.proc.pid
        os.killpg(pgid, signal.SIGKILL)
        self.proc.wait()
        self.proc = None
        for _ in range(100):
            if not running(pgid):
                return
            time.sleep(0.05)
        self.fail(f"the script's processes outlived SIGKILL: group {pgid}")

    def start(self, members="anna\nben\n", admins=None):
        if members is not None:
            (self.dir / "members").write_text(members)
        if admins is not None:
            (self.dir / "admins").write_text(admins)
        env = dict(os.environ, PATH=f"{self.bin}:{os.environ['PATH']}", FAKE=str(self.fake), ACCOUNTS_DIR=str(self.dir), SHARE_USER="samba", TICK="1",
                   PASSDB=str(self.fake / "passdb"), TREE=str(self.root / "tree"), BOX=str(self.root / "box"))
        self.out = open(self.root / "out", "w+")
        self.proc = subprocess.Popen(["bash", str(ACCOUNTS)], env=env, stdout=self.out, stderr=subprocess.STDOUT, start_new_session=True)
        self.wait(lambda: "in step" in self.output())

    def output(self):
        return (self.root / "out").read_text()

    def wait(self, ok, what="the script"):
        for _ in range(100):
            if ok():
                return
            time.sleep(0.1)
        self.fail(f"{what} did not get there; output:\n{self.output()}")

    def status(self):
        p = self.dir / "status"
        return dict(l.split() for l in p.read_text().splitlines()) if p.exists() else {}

    def send(self, line):
        fd = os.open(self.dir / "passwords", os.O_WRONLY | os.O_NONBLOCK)
        os.write(fd, line.encode() + b"\n")
        os.close(fd)

    def test_start_keeps_members_and_the_shared_account_and_removes_the_rest(self):
        self.start()
        passdb = (self.fake / "passdb").read_text()
        self.assertIn("anna:", passdb)
        self.assertIn("samba:", passdb)          # the fallback stays
        self.assertNotIn("olda:", passdb)        # left LLDAP's family: gone
        self.assertIn("anna", (self.fake / "posix").read_text().split())   # its login works again after the restart
        self.assertEqual(self.status(), {"anna": str(0x6A000001), "ben": "0"})   # ben has none until he sets one
        self.assertTrue(stat_fifo(self.dir / "passwords"))

    def test_no_member_list_removes_nobody(self):
        self.start(members=None)
        self.assertIn("olda:", (self.fake / "passdb").read_text())

    def test_a_password_reaches_smbpasswd_on_stdin_only(self):
        self.start()
        pw = "Geheim äö 1 -x"
        self.send("set ben " + base64.b64encode(pw.encode()).decode())
        self.wait(lambda: self.status().get("ben", "0") != "0", "ben's password")
        self.assertEqual((self.fake / "stdin").read_text(), f"ben {pw}\n")
        for where in ((self.fake / "argv").read_text(), self.output()):
            self.assertNotIn(pw, where)
            self.assertNotIn(base64.b64encode(pw.encode()).decode(), where)
        self.assertIn("password set: ben", self.output())

    def test_only_members_get_one_and_clear_removes_it(self):
        self.start()
        self.send("set olda " + base64.b64encode(b"x").decode())
        self.send("set ../etc " + base64.b64encode(b"x").decode())
        self.send("clear anna")
        self.wait(lambda: self.status().get("anna") == "0", "anna's reset")
        self.assertEqual((self.fake / "stdin").read_text(), "")
        self.assertIn("refused: olda", self.output())

    def test_a_name_that_leaves_the_list_loses_its_account(self):
        self.start()
        (self.dir / "members").write_text("ben\n")
        self.wait(lambda: "anna:" not in (self.fake / "passdb").read_text(), "anna's removal")
        self.assertIn("samba:", (self.fake / "passdb").read_text())

    def test_stop_leaves_no_fake_writing_into_the_folder(self):
        # #913: the teardown killed bash only; a fake it had started kept
        # writing into fake while rmtree emptied it ("Directory not empty")
        self.start()
        (self.bin / "deluser").write_text('#!/bin/bash\necho "deluser $*" >> "$FAKE/argv"; sleep 0.5; echo late > "$FAKE/late"')
        (self.dir / "members").write_text("ben\n")
        self.wait(lambda: "deluser anna" in (self.fake / "argv").read_text(), "deluser started")
        self.stop()
        time.sleep(1)
        self.assertFalse((self.fake / "late").exists(), "a fake still ran after stop()")

    def share(self, name):
        p = self.root / "box" / name
        return p.read_text() if p.exists() else ""

    def test_only_admins_who_are_members_open_the_werkstatt_share(self):
        # #666: the shared account never, ben is family only
        self.start(admins="anna\nsamba\nfremd\n")
        self.assertEqual(self.share("werkstatt"), "available = yes\nvalid users = anna\n")

    def test_an_empty_list_opens_nothing(self):
        # "valid users =" with nobody after it would mean everybody
        self.start(members="", admins="")
        self.assertEqual((self.share("werkstatt"), self.share("gemeinsam")), ("", ""))

    def test_a_change_closes_the_open_connections_and_nothing_else_does(self):
        self.start(admins="anna\n")
        calls = lambda: [l for l in (self.fake / "argv").read_text().splitlines() if l.startswith("smbcontrol")]
        n = len(calls())
        self.send("set ben " + base64.b64encode(b"pw-ben").decode())
        self.wait(lambda: self.status().get("ben", "0") != "0", "ben's password")
        time.sleep(2)
        self.assertEqual(len(calls()), n, "a password or a tick interrupts nobody's copy")
        (self.dir / "admins").write_text("")
        self.wait(lambda: "smbcontrol smbd close-share werkstatt" in calls()[n:], "the share closed")
        self.assertEqual(self.share("werkstatt"), "")

    def devices(self):
        p = self.dir / "devices"
        return p.read_text() if p.exists() else ""

    def phone(self, who, i, pw="telefon"):
        self.send(f"device {who} {i} " + base64.b64encode(pw.encode()).decode())

    # Ablauf L-216
    def test_a_phone_opens_what_its_person_opens_and_nothing_else(self):
        (self.root / "tree/photos/anna").mkdir(parents=True)
        self.start(admins="anna\n")
        n = (self.fake / "argv").read_text().count("close-share")
        self.phone("anna", A)
        self.wait(lambda: A in self.share("gemeinsam"), "the phone in the common share")
        self.assertEqual(self.share("person-geraet-" + A), self.share("person-anna").replace("valid users = anna", "valid users = geraet-" + A))
        self.assertIn("path = " + str(self.root / "tree/personen/anna"), self.share("person-geraet-" + A))
        self.assertEqual(self.share("werkstatt"), f"available = yes\nvalid users = anna geraet-{A}\n")
        self.wait(lambda: self.devices() == f"{A} anna\n", "whose it is")
        # the files change first, then the share is closed (this failed once on a slow runner, 2026-12-22)
        self.wait(lambda: (self.fake / "argv").read_text().count("close-share") > n, "the werkstatt's share closed")
        self.phone("ben", B)
        self.wait(lambda: B in self.share("gemeinsam") and B in self.devices(), "ben's phone, no admin's")
        self.assertEqual((self.fake / "argv").read_text().count("close-share"), n + 1, "of all shares only the werkstatt's list closes one")
        self.assertNotIn("telefon", self.output() + (self.fake / "argv").read_text())
        self.assertNotIn("geraet", (self.dir / "status").read_text(), "Homes' list of passwords is of people")

    def test_a_phone_removed_loses_its_account_and_what_it_had_open(self):
        phone = subprocess.Popen(["sleep", "60"])
        other = subprocess.Popen(["sleep", "60"])
        self.addCleanup(other.kill)
        self.start()
        self.phone("anna", A)
        self.phone("ben", B)
        self.wait(lambda: B in self.devices(), "both phones")
        (self.fake / "open").write_text(f"{phone.pid} geraet-{A} x\n{other.pid} geraet-{B} x\n")
        self.send("forget " + A)
        self.wait(lambda: phone.poll() is not None, "the end of the open connection")
        self.assertIsNone(other.poll())
        self.wait(lambda: self.devices() == f"{B} ben\n", "the list")
        self.wait(lambda: A not in self.share("gemeinsam"), "the phone out of the common share")
        self.assertNotIn(A, (self.fake / "passdb").read_text())

    def test_a_phone_goes_with_its_person_and_without_an_owner(self):
        (self.fake / "passdb").write_text(f"samba:1000:XX:NT:[U ]:LCT-6A000000:\ngeraet-{A}:1003:XX:NT:[U ]:LCT-6A000001:\n")
        self.start()
        self.assertNotIn(A, (self.fake / "passdb").read_text(), "whose it is, nobody knows")
        self.phone("ben", B)
        self.wait(lambda: B in self.devices(), "ben's phone")
        (self.dir / "members").write_text("anna\n")
        self.wait(lambda: self.devices() == "", "ben's phone gone with him")
        self.assertNotIn(B, (self.fake / "passdb").read_text())

    def test_no_phone_for_a_stranger_or_by_a_strange_name(self):
        self.start(members=f"anna\ngeraet-{A}\n")
        pw = base64.b64encode(b"x").decode()
        for line in (f"device olda {A} {pw}", f"device anna ../../x {pw}", f"device anna {A}0 {pw}", f"device samba {A} {pw}", f"set geraet-{A} {pw}", "forget anna"):
            self.send(line)
        self.send("set anna " + pw)
        self.wait(lambda: "password set: anna" in self.output(), "the last line")
        self.assertEqual((self.fake / "stdin").read_text(), "anna x\n")
        self.assertEqual(self.devices(), "")

    def test_each_share_of_a_person_names_that_person_alone(self):
        # smbd picks the file by the login already; "valid users" holds should it ever pick another's
        for d in ("photos/ben", "BEN"):
            (self.root / "tree" / d).mkdir(parents=True)
        self.start()
        shares = self.share("person-ben").split("[")[1:]
        self.assertEqual([s.split("]")[0] for s in shares], ["Meine Dateien", "Meine Fotos", "Mein bisheriger Ordner"])
        for s in shares:
            self.assertIn("\tvalid users = ben\n", s)
        self.assertEqual(self.share("person-anna").count("path ="), 1)

    def test_names_that_could_break_the_rules_are_left_out(self):
        for n in ("Familie Meier", "x/y".replace("/", "|"), "%U", "olda"):
            (self.root / "tree/personen" / n).mkdir()
        self.start(members="anna\n../ben\n[global]\nsamba\n")
        self.assertIn("valid users = anna samba\nveto files = /personen/.stversions/anna/olda/\n", self.share("gemeinsam"))
        self.assertEqual(sorted(p.name for p in (self.root / "box").iterdir()), ["gemeinsam", "person-anna"])


def running(pgid):
    """Whether a live (not zombie) process is left in group pgid: an
    orphaned fake's zombie waits for a reaper the container may not run."""
    for d in Path("/proc").iterdir():
        try:
            st = (d / "stat").read_text()
        except (OSError, ValueError):
            continue
        state, _, pgrp = st.rsplit(")", 1)[1].split()[:3]
        if int(pgrp) == pgid and state != "Z":
            return True
    return False


def stat_fifo(p):
    import stat
    return stat.S_ISFIFO(os.stat(p).st_mode) and os.stat(p).st_mode & 0o777 == 0o600


if __name__ == "__main__":
    unittest.main()

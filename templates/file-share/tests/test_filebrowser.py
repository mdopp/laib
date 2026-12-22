"""File Browser's accounts (owner 2026-11-29: „neue Konten sehen nur ihren
Ordner plus den gemeinsamen“): filebrowser-start.sh keeps every account's
scope at / and holds each to the household's folders and its own
(personen/<login>, photos/<login>) with File Browser's rules; the admins see
all. A fake filebrowser keeps the database as JSON and prints what the real
CLI prints (v2.63: `rules ls`, `users ls`, `rules rm --index`); `visible`
is File Browser's own check (http/data.go: the global rules, then the
user's, the last match wins). The real binary was run against the script
by hand, its API looked at as anna, the admin and a new account (PR).
The script runs under the dev box's sh here (busybox ash on the box)."""
import json, os, re, shutil, subprocess, tempfile, time, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
SCRIPT = HERE / "filebrowser-start.sh"
CHECK = HERE / "file-share-check.py"

FAKE = r'''#!/usr/bin/env python3
import json, os, sys
db, a = os.environ["FB_DATABASE"], sys.argv[1:]
log = os.path.join(os.environ["FAKE"], "argv")
open(log, "a").write(" ".join(a) + "\n")
if os.path.exists(os.path.join(os.environ["FAKE"], "fail-" + "-".join(a[:2]))):
    sys.exit(1)
st = json.load(open(db)) if os.path.exists(db) else None
def save():
    json.dump(st, open(db, "w"))
def flag(name):
    for x in a:
        if x.startswith("--" + name + "="):
            return x.split("=", 1)[1]
def user(name):
    return next((u for u in st["users"] if u["username"] == name), None)
cmd = a[:2]
if cmd == ["config", "init"]:
    if st is not None: sys.exit(1)
    st = {"auth": None, "rules": [], "users": []}
if st is None: sys.exit(1)
if cmd[0] == "config":
    st["auth"] = flag("auth.method"), flag("auth.header")
elif cmd == ["users", "ls"]:
    print("ID  Username  Scope  Locale  V. Mode  S.Click  Red. After C/M  Admin  Execute")
    for i, u in enumerate(st["users"], 1):
        print(f"{i}   {u['username']}  {u['scope']}  en  list  false  false  {str(u['admin']).lower()}  false")
elif cmd == ["users", "add"]:
    if user(a[2]): sys.exit(1)
    st["users"].append({"username": a[2], "scope": "/", "admin": "--perm.admin" in a, "rules": [], "locked": "--lockPassword" in a})
elif cmd == ["users", "update"]:
    u = user(a[2])
    if not u: sys.exit(1)
    u["admin"] = u["admin"] or "--perm.admin" in a
elif cmd[0] == "rules":
    who = flag("username")
    rules = user(who)["rules"] if who else st["rules"]
    if cmd[1] == "add":
        rules.append({"allow": "--allow" in a, "regex": "--regex" in a, "raw": a[-1]})
    elif cmd[1] == "rm":
        if flag("index") is None: sys.exit(1)
        del rules[int(a[-1])]
    print(f"Rules for user {who}:\n" if who else "Global Rules:\n")
    for i, r in enumerate(rules):
        print(f"({i}) {'Allow' if r['allow'] else 'Disallow'} {'Regex' if r['regex'] else 'Path'}: \t{r['raw']}")
save()
'''


def visible(st, who, path):
    """File Browser's check: the global rules, then the user's; the last that matches wins"""
    allow = True
    for r in st["rules"] + next(u for u in st["users"] if u["username"] == who)["rules"]:
        if (re.search(r["raw"], path) if r["regex"] else path.startswith(r["raw"])):
            allow = r["allow"]
    return allow


class Start(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        for sub in ("bin", "srv", "acc", "check", "db", "fake"):
            (self.d / sub).mkdir()
        (self.d / "bin" / "filebrowser").write_text(FAKE)
        (self.d / "init").write_text("#!/bin/sh\necho started >> \"$FAKE/init\"\nexec sleep \"${INIT_FOR:-0}\"\n")
        for f in ("bin/filebrowser", "init"):
            os.chmod(self.d / f, 0o755)
        self.members("anna\nben\nmdopp\nanna.k\nBad Name\n", "mdopp\n")

    def tearDown(self):
        shutil.rmtree(self.d)

    def members(self, members, admins=""):
        (self.d / "acc" / "members").write_text(members)
        (self.d / "acc" / "admins").write_text(admins)

    def env(self, **kw):
        return dict(os.environ, PATH=f"{self.d / 'bin'}:{os.environ['PATH']}", FAKE=str(self.d / "fake"),
                    FB_USER_HEADER="geheim-X1", FB_DATABASE=str(self.d / "db" / "filebrowser.db"), SRV=str(self.d / "srv"),
                    ACCOUNTS_DIR=str(self.d / "acc"), STATUS=str(self.d / "check" / "filebrowser"),
                    INIT=str(self.d / "init"), TICK="1", FILEBROWSER_ADMIN_USER="admin", **kw)

    def start(self, **kw):
        (self.d / "fake" / "argv").write_text("")
        r = subprocess.run(["sh", str(SCRIPT)], env=self.env(**kw), capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r

    def db(self):
        return json.loads((self.d / "db" / "filebrowser.db").read_text())

    def writes(self):
        return [l for l in (self.d / "fake" / "argv").read_text().splitlines() if l.startswith(("rules add", "rules rm", "users add"))]

    def status(self):
        return (self.d / "check" / "filebrowser").read_text().splitlines()

    # Ablauf L-80
    def test_a_person_sees_the_households_folders_and_their_own_only(self):
        self.start()
        st = self.db()
        self.assertEqual(st["auth"], ["proxy", "geheim-X1"])
        for path in ("/music", "/notes/einkauf.md", "/photos", "/photos/shared/x.jpg", "/personen", "/personen/anna", "/personen/anna/a.txt", "/photos/anna/b.jpg"):
            self.assertTrue(visible(st, "anna", path), path)
        for path in ("/personen/ben", "/personen/ben/x", "/personen/mdopp/y", "/photos/mdopp/z.jpg", "/personen/anna.k", "/photos/annabelle", "/personen/anna2"):
            self.assertFalse(visible(st, "anna", path), path)
        self.assertTrue(visible(st, "anna.k", "/personen/anna.k/x"))
        self.assertFalse(visible(st, "anna.k", "/personen/annaxk/x"))   # the dot is a dot
        self.assertEqual(sorted(p.name for p in (self.d / "srv" / "personen").iterdir()), ["admin", "anna", "anna.k", "ben", "mdopp"])

    # Ablauf L-80
    def test_a_top_level_folder_named_like_a_login_is_that_persons(self):
        (self.d / "srv/personen/olda").mkdir(parents=True)   # has left, the folder stays private
        self.start()
        st = self.db()
        for path in ("/Ben", "/ben/a.txt", "/BEN/a.txt", "/olda/x", "/anna.k/x", "/.stversions/Ben/a.txt"):
            self.assertFalse(visible(st, "anna", path), path)
            self.assertTrue(visible(st, "mdopp", path), path)
        for path in ("/Anna", "/anna/a.txt", "/annaliese/x", "/music/ben/x", "/notes/.stversions/a.md"):
            self.assertTrue(visible(st, "anna", path), path)
        self.assertTrue(visible(st, "ben", "/Ben/a.txt"))

    # Ablauf L-80
    def test_the_admins_keep_the_whole_tree(self):
        # File Browser's admin and the LLDAP admins (mdopp is not File Browser's admin)
        self.start()
        st = self.db()
        self.assertTrue(next(u for u in st["users"] if u["username"] == "admin")["admin"])
        for who in ("admin", "mdopp"):
            for path in ("/personen/anna/a.txt", "/photos/ben/x.jpg", "/music"):
                self.assertTrue(visible(st, who, path), (who, path))
        self.assertEqual(self.status(), ["* eigen", "admin admin", "anna eigen", "ben eigen", "mdopp admin", "anna.k eigen"])

    def test_members_have_their_account_before_their_first_visit(self):
        self.start()
        users = {u["username"]: u for u in self.db()["users"]}
        self.assertEqual(sorted(users), ["admin", "anna", "anna.k", "ben", "mdopp"])   # "Bad Name" is no login
        self.assertTrue(all(u["locked"] and u["scope"] == "/" for u in users.values()))

    # Ablauf L-80
    def test_an_account_made_at_its_first_visit_sees_nobodys_folder(self):
        # proxy login makes "gast" with the defaults between two starts: the global rules hold it
        self.start()
        st = self.db()
        st["users"].append({"username": "gast", "scope": "/", "admin": False, "rules": [], "locked": True})
        (self.d / "db" / "filebrowser.db").write_text(json.dumps(st))
        for path in ("/personen/anna", "/photos/anna/b.jpg"):
            self.assertFalse(visible(st, "gast", path), path)
        self.assertTrue(visible(st, "gast", "/photos/shared/x.jpg"))
        self.start()   # the next start gives it its own folder
        self.assertTrue(visible(self.db(), "gast", "/personen/gast/x"))
        self.assertIn("gast eigen", self.status())

    def test_again_changes_nothing(self):
        self.start()
        before = self.db()
        self.start()
        self.assertEqual(self.writes(), [])
        self.assertEqual(self.db(), before)

    def test_a_rule_that_is_not_the_wanted_one_is_replaced_and_others_stay(self):
        self.start()
        st = self.db()
        mdopp = next(u for u in st["users"] if u["username"] == "mdopp")
        mdopp["rules"].insert(0, {"allow": False, "regex": False, "raw": "/music/hoerspiele"})   # an admin's own rule
        st["rules"].insert(0, {"allow": False, "regex": True, "raw": "\\.tmp$"})
        (self.d / "db" / "filebrowser.db").write_text(json.dumps(st))
        self.members("anna\nben\nmdopp\n")   # mdopp is no LLDAP admin any more
        self.start()
        st = self.db()
        self.assertFalse(visible(st, "mdopp", "/personen/anna/a.txt"))
        self.assertTrue(visible(st, "mdopp", "/personen/mdopp/a.txt"))
        self.assertFalse(visible(st, "mdopp", "/music/hoerspiele/x"))
        self.assertEqual(st["rules"][0]["raw"], "\\.tmp$")
        self.assertIn("rules rm --username=mdopp --index=1 1", self.writes())
        self.assertIn("mdopp eigen", self.status())

    # Ablauf L-80
    def test_a_rule_that_does_not_hold_is_said_and_the_check_finds_it(self):
        self.start()
        self.members("anna\nben\nmdopp\nneu\n", "mdopp\n")
        (self.d / "fake" / "fail-rules-add").write_text("")
        r = self.start()
        self.assertIn("neu offen", self.status())
        self.assertIn("did not hold", r.stderr)
        out = self.check()
        self.assertEqual(len(out["findings"]), 1, out)
        self.assertEqual(out["findings"][0]["topic"], "filebrowser.ordner")
        self.assertNotIn("neu", out["findings"][0]["detail"])   # the words name nobody
        (self.d / "fake" / "fail-rules-add").unlink()
        self.start()
        self.assertEqual(self.check()["findings"], [])

    def check(self):
        env = {"PATH": os.environ["PATH"], "SYNCTHING_URL": "http://127.0.0.1:9", "SYNCTHING_CONFIG": str(self.d / "none.xml"),
               "ACCOUNTS_DIR": str(self.d / "none"), "SHARE_DIR": str(self.d / "srv"), "STATUS_DIR": str(self.d / "check")}
        subprocess.run(["python3", "-"], input=CHECK.read_text(), text=True, env=env, check=True, timeout=60)
        out = json.loads((self.d / "check" / "laib-status.json").read_text())
        out["findings"] = [f for f in out["findings"] if not f.get("unmeasured")]
        return out

    def test_no_proxy_login_no_file_browser(self):
        (self.d / "fake" / "fail-config-init").write_text("")
        r = subprocess.run(["sh", str(SCRIPT)], env=self.env(), capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 1)
        self.assertFalse((self.d / "fake" / "init").exists())

    # Ablauf L-80
    def test_a_change_of_the_members_starts_file_browser_again(self):
        p = subprocess.Popen(["sh", str(SCRIPT)], env=self.env(INIT_FOR="30"), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            for _ in range(100):
                if (self.d / "fake" / "init").exists():
                    break
                time.sleep(0.1)
            time.sleep(1.5)
            self.assertIsNone(p.poll())   # nothing changed: it runs
            self.members("anna\nben\nmdopp\nneu\n", "mdopp\n")
            _, err = p.communicate(timeout=10)
            self.assertEqual(p.returncode, 0)   # systemd starts it again (Restart=always)
            self.assertIn("members changed", err)
        finally:
            p.kill()
            p.wait()

    def test_the_unit_runs_it_under_tini_with_what_it_reads(self):
        unit = (HERE / "file-share-filebrowser.container").read_text()
        self.assertIn("Entrypoint=/bin/tini\nExec=-g -- /bin/sh /laib/filebrowser-start.sh\n", unit)
        self.assertIn("Volume=./filebrowser-start.sh:/laib/filebrowser-start.sh:ro\n", unit)
        self.assertIn("Volume=${DATA_DIR}/file-share/samba-accounts:/samba-accounts:ro\n", unit)
        self.assertIn("Volume=${DATA_DIR}/file-share/check:/laib-check\n", unit)
        self.assertIn("- path: ${DATA_DIR}/file-share/data/personen", (HERE / "laib.yml").read_text())


if __name__ == "__main__":
    unittest.main()

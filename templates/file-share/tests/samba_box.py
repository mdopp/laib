"""The Samba container as file-share-samba.container describes it, for the tests: the real image, the unit's own
environment, capabilities, volumes and command, a temporary data folder, no host network (smbclient runs inside)."""
import base64, os, re, shlex, shutil, subprocess, tempfile, time, uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
UNIT = HERE / "file-share-samba.container"
PODMAN = shutil.which("podman")
SHARED = "samba"


def values():
    v = dict(re.findall(r"^([A-Z_]+): *([^#\n]*?) *(?:#.*)?$", (HERE / "values.example.yml").read_text(), re.M))
    return {**v, "SHARE_PW": "pw-" + SHARED + "-1", "TZ": "Europe/Berlin"}


class Box:
    def __init__(self, members=("anna", "ben"), admins=(), tree=None):
        """tree makes the share's folders before Samba starts; every member gets the password pw-<name>-1"""
        self.root, self.name = Path(tempfile.mkdtemp()), "samba-" + uuid.uuid4().hex[:8]
        self.data, self.accounts = self.root / "file-share/data", self.root / "file-share/samba-accounts"
        self.accounts.mkdir(parents=True)
        self.members(members, admins)
        values_, args, command = {**values(), "DATA_DIR": str(self.root)}, [], []
        text = re.sub(r"\$\{(\w+)\}", lambda m: values_[m[1]], UNIT.read_text()).replace("%%", "%")
        volumes = []
        for key, val in re.findall(r"^(\w+)=(.*)$", text.split("[Container]")[1].split("[Service]")[0], re.M):
            if key == "Environment":
                args += ["-e", shlex.split(val)[0]]
            elif key == "Volume":
                src, dst, *opt = val.split(":")
                volumes.append((HERE / src if src.startswith("./") else Path(src), dst, [o for o in opt if o != "z"]))
            elif key == "Tmpfs":
                args += ["--tmpfs", val]
            elif key == "DropCapability":
                args += ["--cap-drop", val]
            elif key == "AddCapability":
                args += [a for c in val.split() for a in ("--cap-add", c)]
            elif key == "NoNewPrivileges":
                args += ["--security-opt", "no-new-privileges"]
            elif key == "Exec":
                command = shlex.split(val)
        for src, dst, opt in volumes:
            if not src.exists():
                src.mkdir(parents=True)
            args += ["-v", ":".join([str(src), dst, *opt])]
        if tree:
            tree(self.data)
        r = self.podman("run", "-d", "--name", self.name, "--hostname", "box", "--security-opt", "label=disable", *args, values_["SAMBA_IMAGE"], *command)
        if r.returncode:
            raise RuntimeError(r.stdout)
        self.wait(lambda: (self.accounts / "passwords").is_fifo(), "samba-accounts.sh")
        for m in members:
            self.password(m)
        self.wait(lambda: not self.smb("IPC$", members[0], "q")[0], "smbd")

    def podman(self, *a, **kw):
        return subprocess.run([PODMAN, *a], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, timeout=300, **kw)

    def sh(self, script):
        r = self.podman("exec", self.name, "sh", "-c", script)
        return r.returncode, r.stdout

    def members(self, members, admins=()):
        for f, names in (("members", members), ("admins", admins)):
            (self.accounts / f).write_text("".join(n + "\n" for n in names))

    def password(self, who):
        self.sh(f"echo set {who} {base64.b64encode(f'pw-{who}-1'.encode()).decode()} > /samba-accounts/passwords")
        self.wait(lambda: re.search(rf"^{re.escape(who)} [1-9]", self.status(), re.M), f"{who}'s password")

    def line(self, text):
        """one line into the FIFO, as Homes writes it"""
        self.sh("echo " + shlex.quote(text) + " > /samba-accounts/passwords")

    def phone(self, who, i):
        """a phone's own account; its password is pw-geraet-<id>-1"""
        self.line(f"device {who} {i} " + base64.b64encode(f"pw-geraet-{i}-1".encode()).decode())
        self.wait(lambda: f"valid users = geraet-{i}" in self.sh(f"cat /etc/samba/box/person-geraet-{i}")[1], f"{who}'s phone")
        return "geraet-" + i

    def status(self):
        f = self.accounts / "status"
        return f.read_text() if f.exists() else ""

    def smb(self, share, who, command, *opts, password=None):
        """smbclient's exit code and what it printed"""
        login = f"{who}%{password or f'pw-{who.lower()}-1'}"
        return self.sh(shlex.join(["timeout", "30", "smbclient", f"//127.0.0.1/{share}", "-U", login, *opts, "-c", command]))

    def shares(self, who):
        _, out = self.sh(shlex.join(["timeout", "30", "smbclient", "-g", "-L", "127.0.0.1", "-U", f"{who}%pw-{who}-1"]))
        return sorted(l.split("|")[1] for l in out.splitlines() if l.startswith("Disk|"))

    def wait(self, ok, what, seconds=60):
        for _ in range(seconds * 4):
            if ok():
                return
            time.sleep(0.25)
        raise AssertionError(f"{what} did not get there:\n{self.logs()}")

    def logs(self):
        return self.podman("logs", self.name).stdout[-6000:]

    def close(self):
        self.podman("rm", "-f", "-t", "1", self.name)
        shutil.rmtree(self.root, ignore_errors=True)


def required():
    """a test of the real image is skipped where there is no podman, but never in CI"""
    if not PODMAN and os.environ.get("CI"):
        raise RuntimeError("CI has no podman: the real Samba is not tested")
    return bool(PODMAN)

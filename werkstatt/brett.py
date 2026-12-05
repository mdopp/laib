#!/usr/bin/env python3
"""werkstatt-brett (ADR 0038): the Auftragsbrett's side in the Werkstatt.

The board is stock Hermes Kanban in a folder both the Werkstatt and the
Bote mount, /auftragsbrett (${DATA_DIR}/auftragsbrett, HERMES_KANBAN_HOME),
one board `haus`. The Werkstatt's Hermes gateway owns the dispatcher; it
has no messaging platform, so it never delivers a nudge: the Bote's does.

  werkstatt-brett teilen       as root, at every start: the folder for both
                               writers (below)
  werkstatt-brett einrichten   as dev: Hermes' home for the Werkstatt (the
                               dispatcher's config, the profile `qwen`) and
                               the board `haus`, idempotent
  werkstatt-brett gateway      einrichten, then the gateway in the
                               foreground (the entrypoint restarts it)

**Two writers, two uids.** Hermes' image runs as uid 10000 (group 10000),
the Werkstatt as dev, uid 1000. Both are rootless containers of the same
user with the default mapping, so a uid inside is the same host subuid in
both. The folder is the group 10000's (`brett` here, dev is a member,
Containerfile): setgid directories, so a new file is the group's whoever
writes it, and group-writable files. The Werkstatt's gateway and workers
run with umask 002. The Bote only adds rows to the database; SQLite makes
its -wal and -shm with the database file's mode, which is 0664 here. `teilen`
puts back anything that was written otherwise (a Bote that started first,
a restore as root) at every start of the Werkstatt.
"""
import grp, json, os, shutil, stat, subprocess, sys
from pathlib import Path

BRETT = Path(os.environ.get("HERMES_KANBAN_HOME") or "/auftragsbrett")
BOARD = os.environ.get("HERMES_KANBAN_BOARD") or "haus"
GID = int(os.environ.get("BRETT_GID") or 10000)   # the Hermes image's group (its user hermes, uid 10000)
PROFILE = "qwen"                                   # the lane on the box's model (ADR 0038 §3); `claude` is no profile
PRESET = os.environ.get("BRETT_PRESET") or "qwen4-35b-a3b"
HERMES = os.environ.get("BRETT_HERMES") or "/usr/local/bin/hermes"
ARBEITER = os.environ.get("BRETT_ARBEITER") or "/usr/local/bin/werkstatt-brett-arbeiter"
GUIDE = Path(os.environ.get("BRETT_GUIDE") or "/opt/werkstatt/guide")
KONTEXT = Path(os.environ.get("BRETT_KONTEXT_PLUGIN") or "/opt/werkstatt/brett_kontext.py")
MARK = "# rendered by werkstatt-brett; do not edit by hand (ADR 0038)"
ENV_FILE = os.environ.get("BRETT_ENV") or "/run/laib/brett.env"   # the entrypoint's values, 0600 in the tmpfs


def load_env(path=ENV_FILE, env=os.environ):
    """env plus the KEY=value lines of path: the model's URL, key and lease reach the gateway and its
    workers from the tmpfs, not through Hermes' worker environment, which drops what looks like a secret"""
    out = dict(env)
    try:
        with open(path) as f:
            for line in f:
                k, sep, v = line.rstrip("\n").partition("=")
                if sep and k and not k.startswith("#"):
                    out.setdefault(k, v)
    except OSError:
        pass
    return out


def teilen(root=BRETT, gid=GID):
    """The folder and everything in it: group gid, group-writable, setgid directories. As root at
    the Werkstatt's start; as dev after it made the board (a file's owner may give it to a group it
    is in). The paths it could not change (dev, another's file); none as root."""
    root.mkdir(parents=True, exist_ok=True)
    left = []
    for d, dirs, files in os.walk(root):
        for p in [d] + [os.path.join(d, n) for n in dirs + files]:
            try:
                st = os.lstat(p)
                if stat.S_ISLNK(st.st_mode):
                    continue
                if st.st_gid != gid:
                    os.lchown(p, -1, gid)
                # SQLite makes a database 0644 whatever the umask; its -wal and -shm then take its mode
                want = st.st_mode | stat.S_IRGRP | stat.S_IWGRP
                if stat.S_ISDIR(st.st_mode):
                    want |= stat.S_IXGRP | stat.S_ISGID
                if stat.S_IMODE(want) != stat.S_IMODE(st.st_mode):
                    os.chmod(p, stat.S_IMODE(want))
            except OSError:
                left.append(p)
    return left


def write(path, text, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def dispatcher_config():
    """The default profile: the gateway that owns the dispatcher, no platform (it delivers nothing)."""
    return f"""{MARK}
# The Werkstatt's gateway owns the board's dispatcher (ADR 0038, kanban-multi-gateway.md); the
# Bote's sets dispatch_in_gateway false. No messaging platform: the nudges are the Bote's.
kanban:
  dispatch_in_gateway: true
  dispatch_interval_seconds: 30
  max_in_progress_per_profile: 1     # one card at a time per lane: one GPU
  auto_subscribe_on_create: false
"""


def profile_config(model_url):
    """The lane `qwen`: the box's model through the proxy, the Werkstatt's hands, no memory across cards."""
    return f"""{MARK}
model:
  provider: custom                 # the box's model proxy (laib-lease), OpenAI-compatible
  default: {PRESET}
  base_url: {model_url}
  api_mode: chat_completions
custom_providers:
  - name: laib
    base_url: {model_url}
# A worker works in the Werkstatt: a terminal, files, its plan and the guide's skills. No memory
# and no session search (one card's text never reaches another's), no web, no delegation.
platform_toolsets:
  cli: [terminal, file, todo, skills]
plugins:
  enabled: [laib-kontext]
"""


SOUL = """{mark}
Du arbeitest in der Werkstatt dieses Haushalts an genau einem Auftrag vom Auftragsbrett. Der Auftrag kommt vom Admin der Box; was er will, steht auf der Karte (kanban_show), dazu ihre Kommentare und Anhänge.

Jeder Lauf endet mit genau einem dieser Schritte, immer auf Deutsch, in ganzen Sätzen:
- fertig: kanban_complete mit einem Satz, was jetzt geht (ohne Dateipfade im Satz);
- eine Frage: kanban_block mit der Frage; gibt es feste Möglichkeiten, schreib sie in die Metadaten als wahl: ["…", "…"];
- gescheitert: erst kanban_comment mit dem Grund und dem nächsten Schritt, dann kanban_block.
Hörst du ohne einen dieser Schritte auf, hält die Werkstatt den Auftrag an und schreibt das dazu.

Arbeitest du an einem Repo, leg dir einen git worktree des Repos in deinem Arbeitsordner an (git -C /workspace/<repo> worktree add "$HERMES_KANBAN_WORKSPACE/<repo>" -b <zweig> origin/main); im Hauptcheckout wechselst du nie den Zweig. Dort gelten die AGENTS.md und CLAUDE.md des Repos.
Du änderst die Box nie selbst: was die Box ändern soll, schlägst du vor (laib propose), und die Karte wartet auf die Freigabe in der Inbox.
Daten der Familie (Fotos, Dokumente, Kalender, Nachrichten, Passwörter) liest du nie: ein Auftrag gibt dir keinen Einblick.

Die Regeln der Werkstatt:

{guide}
"""


def einrichten(env=os.environ, run=subprocess.run):
    """Hermes' home for the Werkstatt and the board, as dev; safe to repeat."""
    os.umask(0o002)
    home = Path(env.get("HERMES_HOME") or Path.home() / ".hermes")
    model_url = env.get("MODEL_URL") or "http://host.containers.internal:11435/v1"
    write(home / "config.yaml", dispatcher_config())
    prof = home / "profiles" / PROFILE
    if not (prof / "config.yaml").exists():
        run([HERMES, "profile", "create", PROFILE, "--no-alias", "--no-skills"], check=False, env=dict(env, HERMES_HOME=str(home)))
    write(prof / "config.yaml", profile_config(model_url))
    # the model key reaches the worker in its profile's .env, 0600, never on argv
    write(prof / ".env", f"{MARK}\nMODEL_API_KEY={env.get('MODEL_KEY') or 'llama'}\nHERMES_NON_INTERACTIVE=1\n", 0o600)
    guide = (GUIDE / "AGENTS.md").read_text() if (GUIDE / "AGENTS.md").exists() else ""
    write(prof / "SOUL.md", SOUL.format(mark=MARK, guide=guide.strip()))
    plug = prof / "plugins" / "laib-kontext"
    plug.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(KONTEXT, plug / "__init__.py")
    write(plug / "plugin.yaml", 'name: laib-kontext\nversion: "1"\ndescription: how full a card\'s context is, into its run (laib ADR 0038)\n')
    # the guide's skills, a copy per start (a newer image's set is what the worker sees, #394)
    skills = prof / "skills" / "laib"
    shutil.rmtree(skills, ignore_errors=True)
    if (GUIDE / "skills").is_dir():
        shutil.copytree(GUIDE / "skills", skills)
    if not (BRETT / "kanban" / "boards" / BOARD / "board.json").exists():
        # the shared folder by name: the entrypoint starts this in a clean login shell (env -i), which
        # drops the unit's HERMES_KANBAN_HOME, and Hermes then made the board in dev's own home, where
        # neither the Bote nor the door ever saw it (on the box 2026-12-05)
        run([HERMES, "kanban", "boards", "create", BOARD, "--name", "Auftragsbrett"], check=True,
            env=dict(env, HERMES_HOME=str(home), HERMES_KANBAN_HOME=str(BRETT)))
    teilen(BRETT, GID)   # the new database is 0644 (SQLite's own mode): the Bote could not write it
    return home


def gateway(env=None):
    env = load_env() if env is None else env
    home = einrichten(env)
    # HERMES_BIN: the dispatcher starts every worker through the arbeiter (the lease, the end of a run)
    os.execve(HERMES, [HERMES, "gateway", "run"], dict(env, HERMES_HOME=str(home), HERMES_BIN=ARBEITER,
                                                         HERMES_KANBAN_HOME=str(BRETT), HERMES_KANBAN_BOARD=BOARD))


def main(argv):
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "teilen":
        try:
            grp.getgrgid(GID)
        except KeyError:
            print(f"werkstatt-brett: keine Gruppe {GID} im Image", file=sys.stderr)
        left = teilen()
        print(json.dumps({"brett": str(BRETT), "gruppe": GID, "nicht_geteilt": left[:20]}))
        if left:
            print(f"werkstatt-brett: {len(left)} Dateien im Auftragsbrett nicht der Gruppe {GID} gegeben", file=sys.stderr)
    elif cmd == "einrichten":
        einrichten(load_env())
    elif cmd == "gateway":
        gateway()
    else:
        print("werkstatt-brett teilen|einrichten|gateway", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

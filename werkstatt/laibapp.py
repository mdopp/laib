#!/usr/bin/env python3
"""`laib-app`: the mechanics of a small Werkstatt app (#262), so an agent
runs commands instead of re-deriving them from prose.

  laib-app new <name> --site [--repo DIR] [--group family|admins] [--exposure internal|public] [--auth one_factor|none]
      a page (sites/<name>/: index.html, its template): files Caddy serves
      under <sites.host>.<domain>/<name>/, no container (#1333)
  laib-app new <name> [--path] [--repo DIR] [--owner O] [--port N] [--group family|admins] [--exposure internal|public]
      an app (Go, tests, Containerfile) and its Laib template in the app
      registry repo; the repo itself (CI, README, AGENTS.md) on first use.
      --path: under <sites.host>.<domain>/<name>/ instead of <name>.<domain> (#1330)
  laib-app register <git-url> ["<grund>"]
      propose the repo as the box's template registry (box.yml registries), once
  laib-app check <name>.<domain> | <sites.host>.<domain>/<name> [--cafile F] [--open] [--login-probe PATH]
      is the route done: public DNS, the certificate, the login — Authelia's,
      or for an auth: none route (`laib net`) the app's own at its
      loginProbe; a public page (a site, auth: none) has none by design.
      Exit 0 done, 8 a check failed (the output says what to do), 9 could
      not measure
  laib-app ship <name> [--public] [--repo DIR] [--wait MIN] ["<grund>"]
      one wish, one card (#1332, #1336): the page's preview looked at on a
      phone, its branch pushed and its pull request opened, then ONE Inbox
      card (laib propose --add --pr) the owner approves: Laib merges exactly
      that head and installs it, internal for the family first. Run again
      (or --wait) it waits for the tap, checks the page at home, and with
      --public files the second card, „aus dem Internet erreichbar“.
      Exit 0 card filed / done, 8 the preview or the check failed, 9 not measured
  laib-app live <owner/repo>#<pr> --dienst <service> [--warten MIN] [--json]
      how long a merged change took to run on the box (the owner on laib#1565,
      „4 ja“): the merge, the image of its commit (ghcr.io/…:<sha>), and the
      service's container running that image, from `laib inspect`. Live: the
      time from the merge to the container's start (at most: a later restart
      moves the start; --warten sees it go live), as a line on the card
      (werkstatt-fertig's logbook). Not yet: which step it waits for — the
      build, or the update run (`laib updates --now`) and a card in the Inbox.
      Exit 0 live, 8 not yet, 9 could not measure
  laib-app look <url | seite.html> [--phone | --fold | --size WxH] [--full] [--out FILE] [--login] [--spieltest F] [--rahmen SEL]
      the page in the Werkstatt's headless Chromium (#1334): a PNG screenshot,
      the HTTP status, the title, console errors, failed requests, and whether
      the page is wider than the screen. A page that is still a file here is
      looked at by its path. Exit 0
      looked and clean, 8 a console error, a script error or a non-2xx
      answer, 9 could not look. The box's own names go through its Caddy.
      --login (laib#1577, Q1): signed in as the Werkstatt's test account
      `pruefer` (family, no data of its own), only on a page of the family
      behind Authelia's one factor: Homes and the pages under the sites host;
      the password stays dev's (a worker asks through dev's proxy, without
      --spieltest: what a worker wrote never runs as dev). --spieltest: the
      page's play test played after the load (below); --rahmen: the frame
      the game runs in (the Spielhalle's player: #spiel)
  laib-app spieltest <ordner> [--html F] [--out FILE]
      a page's own play test (laib#1577): F (index.html) alone served here on
      loopback as the Spielhalle serves a game (its CSP: no request leaves the
      page; every other path 404, a page that loads one is red), loaded on a
      phone, then <ordner>/spieltest.json played:
      {"schritte": [{"tippe": "#start"}, {"druecke": "ArrowLeft", "mal": 3},
      {"halte": "ArrowUp", "ms": 400}, {"warte": 500}, {"pruefe": "<JS, truthy
      in the page>", "satz": "…", "bis": 3000}, {"ereignis": "<a [spiel]
      event>", "satz": "…"}]}. Exit 0 every check held and no script error,
      8 one did not, 9 could not play. ship's preview runs it too
  laib-app mermaid <in.mmd> <out.svg>
      a Mermaid diagram as SVG, in the same Chromium

The guide is /opt/werkstatt/guide/apps.md.
"""
import argparse, calendar, difflib, json, os, re, shutil, socket, ssl, subprocess, sys, time, urllib.error, urllib.parse, urllib.request, zlib
import http.client
from pathlib import Path

SCAFFOLD = Path(os.environ.get("LAIB_APP_SCAFFOLD") or "/opt/werkstatt/scaffold")
DEFAULT_REPO = os.environ.get("LAIB_APP_REPO") or "/workspace/laib-apps"
DOH = os.environ.get("LAIB_APP_DOH") or "https://cloudflare-dns.com/dns-query"
LAIB = os.environ.get("LAIB_APP_LAIB") or "laib"   # the box's routes: `laib net` (#774)
BOX = os.environ.get("LAIB_APP_BOX") or "host.containers.internal"   # Caddy, on the box's host network
BROWSER = Path(os.environ.get("LAIB_APP_BROWSER") or "/opt/werkstatt/browser")   # browser.mjs, Playwright, its Chromium
VIEWPORTS = {"phone": (412, 915), "fold": (884, 1104), "wide": (1280, 800)}   # a phone, the same phone unfolded, a desktop
NAME_RE = re.compile(r"^[a-z][a-z0-9]{1,29}$")
DONE, FAILED, UNMEASURED = 0, 8, 9


def die(msg: str, code: int = 1) -> int:
    print("laib-app: " + msg, file=sys.stderr)
    return code


def owner_of(repo: Path) -> str:
    try:
        url = subprocess.run(["git", "-C", str(repo), "remote", "get-url", "origin"], capture_output=True, text=True).stdout
    except OSError:
        url = ""
    m = re.search(r"github\.com[:/]([^/]+)/", url)
    return m.group(1) if m else (os.environ.get("GITHUB_OWNER") or "mdopp")


def fill(src: Path, dst: Path, subs: dict) -> list[Path]:
    """Copy a scaffold tree, replacing __KEY__ in names and contents."""
    out = []
    for p in sorted(src.rglob("*")):
        rel = str(p.relative_to(src))
        for k, v in subs.items():
            rel = rel.replace(k, v)
        target = dst / rel
        if p.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        text = p.read_text()
        for k, v in subs.items():
            text = text.replace(k, v)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
        out.append(target)
    return out


def cmd_new(a) -> int:
    name = a.name
    if not NAME_RE.match(name):
        return die(f"{name!r}: one lowercase word, letters and digits, 2-30 long (ADR 0021: a service is one noun)")
    if a.site and (a.port or a.path):
        return die("a site has no port and is always on a path: Caddy serves its files; an app with a server is laib-app new <name> --path")
    repo = Path(a.repo)
    if (repo / "apps" / name).exists() or (repo / "templates" / name).exists() or (repo / "sites" / name).exists():
        return die(f"{name} exists in {repo}; change it there instead of scaffolding again")
    fresh = not (repo / ".git").exists()
    if fresh:
        repo.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    owner = a.owner or owner_of(repo)
    port = a.port or 18000 + zlib.crc32(name.encode()) % 1000
    subs = {
        "__NAME__": name, "__Name__": name[:1].upper() + name[1:], "__PORT__": str(port),
        "__OWNER__": owner, "__REPO__": repo.name, "__REGISTRY__": registry_name(repo.name),
        "__MODULE__": f"github.com/{owner}/{repo.name}/apps/{name}",
        "__SECRET__": name.upper() + "_PROXY_SECRET", "__AUTH__": "one_factor",
        "__GROUP__": a.group, "__EXPOSURE__": a.exposure,
        "__ROUTE__": f"path: {name}" if a.path else f"host: {name}",
        "__WHERE__": (f"<sites.host>.<domain>/{name}/ (box.yml sites.host): no Strato record of its own; the app gets BASE_PATH=/{name}"
                      if a.path else f"{name}.<domain>: one Strato CNAME (ADR 0007), the owner creates it."),
        "__URL__": f"<sites.host>.<domain>/{name}/" if a.path else f"{name}.<domain>",
        # only on a path: a kernel from before laib#1330 does not know the builtin
        "__BASEPATH__": (f"# /{name} on the path of box.yml sites.host: the app builds its links from it (laib#1330)\n"
                         "Environment=BASE_PATH=${BASE_PATH}\n") if a.path else "",
    }
    if a.site:
        subs["__AUTH__"] = a.auth
    written = []
    if fresh or not (repo / ".github" / "workflows" / "apps.yml").exists():
        written += fill(SCAFFOLD / "repo", repo, subs)
    written += fill(SCAFFOLD / ("site" if a.site else "go"), repo, subs)
    # a placeholder starts with a capital (__NAME__, __Name__); __file__ in a script is Python's
    left = [str(p) for p in written if re.search(r"__[A-Z][A-Za-z]*__", p.read_text())]
    if left:
        return die("placeholders left in " + ", ".join(left))
    if a.site:
        login = "no login: anyone with the link" if a.auth == "none" else f"login through Authelia for group {a.group}"
        print(f"{name}: a page in sites/{name} (index.html, laib.yml, news): https://<sites.host>.<domain>/{name}/, {a.exposure}, {login}")
        ci = (repo / ".github" / "workflows" / "apps.yml")
        note = "" if "sites/*/" in (ci.read_text() if ci.exists() else "sites/*/") else (
            "\n  note: .github/workflows/apps.yml lints only templates/*/: add sites/*/ to its lint loop (the scaffold's apps.yml has it)")
        print(f"""next:
  open sites/{name}/index.html in a browser here; a page that must store something is an app (laib-app new {name} --path)
  cd {repo} && laib template lint sites/{name}
  git switch -c feat/{name} && git add -A && git commit -m "feat({name}): …"
  then: laib-app ship {name} "<grund>"   (preview, pull request, ONE card; again after the tap: the check)
  done when: laib-app check <sites.host>.<domain>/{name}   (the guide: /opt/werkstatt/guide/apps.md){note}""")
        return 0
    print(f"{name}: app in apps/{name}, template in templates/{name} (port {port}, route {subs['__URL__']}, "
          f"{a.exposure}, login through Authelia for group {a.group})")
    print(f"""next:
  cd {repo}/apps/{name} && go test ./...
  cd {repo} && laib template lint templates/{name}
  git switch -c feat/{name} && git add -A && git commit -m "feat({name}): …"
  first app in this repo: laib-app register https://github.com/{owner}/{repo.name}
  then: laib-app ship {name} "<grund>"   (pull request, its image, ONE card; the guide: /opt/werkstatt/guide/apps.md)""")
    return 0


def registry_name(repo: str) -> str:
    # the repo's own name is the registry's: unique per repo, never a fixed `apps` (#1240)
    return re.sub(r"[^a-z0-9-]", "-", repo.lower().removesuffix(".git")).strip("-")


def with_registry(box: str, name: str, url: str, ref: str) -> str:
    """box.yml's text with the entry added: under the one `registries:` key,
    or a new key at the end. Never a second key (#1240)."""
    lines = box.splitlines()
    at = [i for i, l in enumerate(lines) if re.match(r"registries:\s*(#.*)?$", l)]
    if not at:
        body = box.rstrip("\n") + "\n" if box.strip() else ""
        return body + f"registries:\n  - name: {name}\n    url: {url}\n    ref: {ref}\n"
    i, last, items = at[0] + 1, at[0], []
    while i < len(lines) and (not lines[i].strip() or lines[i][0] in " \t#-"):
        if lines[i].strip() and not lines[i].lstrip().startswith("#"):
            last = i
            if lines[i].lstrip().startswith("- "):
                items.append(lines[i])
        i += 1
    indent = items[0][: len(items[0]) - len(items[0].lstrip())] if items else "  "
    entry = [f"{indent}- name: {name}", f"{indent}  url: {url}", f"{indent}  ref: {ref}"]
    return "\n".join(lines[: last + 1] + entry + lines[last + 1 :]) + "\n"


def check_box(text: str, name: str) -> str:
    """What is wrong with the proposed box.yml, or "" (#1240): a top-level
    key twice, or the registry name twice."""
    keys = [m.group(1) for m in re.finditer(r"(?m)^([A-Za-z_][\w-]*):", text)]
    if twice := sorted({k for k in keys if keys.count(k) > 1}):
        return "box.yml hätte den Schlüssel " + ", ".join(twice) + " doppelt"
    if len(re.findall(rf"(?m)^\s*-?\s*name:\s*{re.escape(name)}\s*$", text.split("registries:", 1)[1])) > 1:
        return f"die Registry {name} stünde zweimal in box.yml"
    return ""


def cmd_register(a) -> int:
    p = subprocess.run([LAIB, "state", "box.yml"], capture_output=True, text=True)
    if p.returncode != 0:
        return die("laib state box.yml: " + (p.stderr or p.stdout).strip())
    got = json.loads(p.stdout)
    box, data = got["content"], got.get("data") or {}
    name = registry_name(a.url.rstrip("/").rsplit("/", 1)[-1])
    for r in data.get("registries") or []:
        if r.get("url", "").rstrip("/").removesuffix(".git") == a.url.rstrip("/").removesuffix(".git"):
            print(f"{a.url} ist schon als Registry {r.get('name')} eingetragen; nichts zu tun")
            return 0
        if r.get("name") == name:
            return die(f"der Name {name} ist schon vergeben (an {r.get('url')}); benenne das Repo um")
    new = with_registry(box, name, a.url, a.ref)
    if why := check_box(new, name):
        return die(why + "; nichts vorgeschlagen")
    patch = "".join(difflib.unified_diff(box.splitlines(True), new.splitlines(True), "a/box.yml", "b/box.yml"))
    reason = a.reason or f"Vorlagen der Werkstatt-Programme aus {a.url}"
    p = subprocess.run([LAIB, "propose", "--patch", reason], input=patch, capture_output=True, text=True)
    sys.stdout.write(p.stdout)
    sys.stderr.write(p.stderr)
    return p.returncode


# ── check ────────────────────────────────────────────────────────────────

def doh(name: str, rtype: str) -> list[dict]:
    q = urllib.parse.urlencode({"name": name, "type": rtype})
    req = urllib.request.Request(f"{DOH}?{q}", headers={"Accept": "application/dns-json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        body = json.load(r)
    return body.get("Answer") or []


def resolve(name: str) -> tuple[list[str], set[str]]:
    """(CNAME chain, A records) from public DNS."""
    answers = doh(name, "A")
    return [x["data"].rstrip(".") for x in answers if x.get("type") == 5], {x["data"] for x in answers if x.get("type") == 1}


def strato_line(fqdn: str, target: str) -> str:
    sub = fqdn[: -len(target) - 1] if fqdn.endswith("." + target) else fqdn
    line = f"Bei Strato unter {target} die Subdomain „{sub}“ anlegen und als CNAME-Ziel „{target}“ eintragen."
    if sub.count(".") > 0:   # a trial box under a sub-zone: port 80 reaches the Kraftwerk (ADR 0007, 2026-10-13)
        line += f" Dazu auf dem Kraftwerk im NPM einen Proxy-Host {fqdn}, nur HTTP (kein SSL), auf Port 80 dieser Box."
    return line


def check_dns(fqdn: str, target: str) -> tuple[int, str]:
    try:
        chain, addrs = resolve(fqdn)
        _, want = resolve(target)
    except (OSError, ValueError) as e:
        return UNMEASURED, f"public DNS could not be asked ({DOH}): {e}"
    if not addrs:
        return FAILED, f"{fqdn} does not resolve in public DNS. Owner: {strato_line(fqdn, target)} Then wait (Strato takes up to an hour) and check again."
    if want and not addrs & want:
        return FAILED, f"{fqdn} resolves to {sorted(addrs)}, {target} to {sorted(want)}: not the house. Owner: {strato_line(fqdn, target)}"
    via = f" via CNAME {' → '.join(chain)}" if chain else ""
    return DONE, f"{fqdn}{via} → {', '.join(sorted(addrs))}"


def tls_context(cafile: str | None) -> ssl.SSLContext:
    return ssl.create_default_context(cafile=cafile) if cafile else ssl.create_default_context()


def box_addr(box: str) -> tuple[str, int]:
    host, _, port = box.rpartition(":") if box.count(":") == 1 else (box, "", "")
    return (host, int(port)) if port else (box, 443)


def check_cert(fqdn: str, box: str, ctx: ssl.SSLContext) -> tuple[int, str]:
    try:
        with socket.create_connection(box_addr(box), timeout=10) as raw, ctx.wrap_socket(raw, server_hostname=fqdn) as s:
            cert = s.getpeercert()
    except ssl.SSLCertVerificationError as e:
        return FAILED, (f"no valid certificate for {fqdn} yet ({e.verify_message}). Caddy asks Let's Encrypt by HTTP-01 "
                        "once the name resolves and port 80 reaches the box; wait a few minutes, then `laib logs caddy --since 15m`")
    except (OSError, ssl.SSLError) as e:
        return UNMEASURED, f"Caddy did not answer on {box} for {fqdn}: {e}"
    start, end = ssl.cert_time_to_seconds(cert["notBefore"]), ssl.cert_time_to_seconds(cert["notAfter"])
    left = end - time.time()
    issuer = dict(x[0] for x in cert.get("issuer", ()))
    who = issuer.get("organizationName") or issuer.get("commonName", "?")
    # Caddy renews with a third of the lifetime left (Let's Encrypt: weeks, its own CA: hours)
    if left < (end - start) / 5:
        return FAILED, f"the certificate for {fqdn} ends in {left / 3600:.0f} hours ({who}): renewal is failing, `laib logs caddy`"
    return DONE, f"certificate for {fqdn} from {who}, valid for {left / 86400:.1f} more days"


class _Via(http.client.HTTPSConnection):
    """HTTPS to the box's Caddy, with the route's name as SNI and Host."""
    def __init__(self, fqdn, box, ctx):
        super().__init__(fqdn, 443, context=ctx, timeout=10)
        self._box, self._ctx = box, ctx

    def connect(self):
        self.sock = self._ctx.wrap_socket(socket.create_connection(box_addr(self._box), timeout=10), server_hostname=self.host)


def fetch(fqdn: str, box: str, ctx: ssl.SSLContext, path: str) -> tuple[int, str, str]:
    """(status, Location, start of the body) of a GET without a session"""
    c = _Via(fqdn, box, ctx)
    c.request("GET", path, headers={"Remote-User": "laib-app-check"})   # a forged login must not get through
    try:
        r = c.getresponse()
        return r.status, r.getheader("Location") or "", r.read(400).decode("utf-8", "replace")
    finally:
        c.close()


def box_route(fqdn: str) -> tuple[dict | None, str]:
    """the route as the box renders it (`laib net`, #439, #774), or why not"""
    try:
        p = subprocess.run([LAIB, "net"], capture_output=True, text=True, timeout=60)
        if p.returncode != 0:
            return None, f"`laib net` failed: {(p.stderr or p.stdout).strip()[:200]}"
        names = json.loads(p.stdout).get("names") or []
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        return None, f"`laib net` did not answer: {e}"
    return next((n for n in names if n.get("name") == fqdn), None), f"{fqdn} is not among the box's routes (`laib net`)"


def check_login(fqdn: str, box: str, ctx: ssl.SSLContext, open_route: bool, probe: str = "", why: str = "", base: str = "/", site: bool = False) -> tuple[int, str]:
    """the login at base: / for a name of its own, /<path>/ on the sites host (#1330)"""
    domain = fqdn.split(".", 1)[1]
    url = f"https://{fqdn}{base}"
    try:
        status, loc, body = fetch(fqdn, box, ctx, base)
    except (OSError, ssl.SSLError, http.client.HTTPException) as e:
        return UNMEASURED, f"{url} did not answer through {box}: {e}"
    if open_route:   # auth: none: nothing is in front of the app, its own login is what counts
        if status >= 500:
            return FAILED, f"{url} answers {status}: the app is down (`laib status`, `laib logs`)"
        if site:   # a page of files, open by design (#1333): it must answer, and not send to a login
            if status == 200:
                return DONE, f"auth: none, a page for everyone: {url} answers 200 without a login (a forged Remote-User sent along)"
            return FAILED, f"{url} answers {status} {loc}: the page is not served (`laib net`, `laib logs caddy --since 15m`)"
        if not probe:
            return UNMEASURED, (f"{url} answers {status} without Authelia (auth: none), the app's own login is not measured: "
                                "the route declares no loginProbe (a path the app refuses without a session); --login-probe PATH")
        path = base.rstrip("/") + "/" + probe.lstrip("/")
        try:
            got, loc, body = fetch(fqdn, box, ctx, path)
        except (OSError, ssl.SSLError, http.client.HTTPException) as e:
            return UNMEASURED, f"https://{fqdn}{path} did not answer through {box}: {e}"
        if got in (401, 403):
            return DONE, f"auth: none, the app logs in itself: {url} answers {status}, {path} without a session {got}"
        return FAILED, (f"https://{fqdn}{path} answers {got} {loc} without a session: the app's own login does not hold, and with "
                        f"auth: none nothing else is in front of it ({body[:80]!r})")
    if status in (301, 302, 303, 307) and urllib.parse.urlparse(loc).hostname == "auth." + domain:
        return DONE, f"without a login {url} sends to {urllib.parse.urlparse(loc).hostname} (Authelia)"
    if status == 401:
        return DONE, f"without a login {url} answers 401 (Authelia)"
    if status == 403 and not loc:
        return FAILED, f"{url} answers 403: an internal route seen from outside the home network, or the group is wrong"
    note = f"; the box's routes could not be read ({why}): an auth: none route takes --open --login-probe PATH" if why else ""
    return FAILED, f"{url} answers {status} {loc} without a login: the route is not behind Authelia ({body[:80]!r}){note}"


def cmd_check(a) -> int:
    # <sites.host>.<domain>/<name>: dns and certificate of the shared name, the login of the path (#1330)
    fqdn, _, path = a.fqdn.strip().lower().partition("/")
    fqdn, path = fqdn.rstrip("."), path.strip("/")
    base, shown = (f"/{path}/", f"{fqdn}/{path}") if path else ("/", fqdn)
    if fqdn.count(".") < 2 and not a.target:
        return die(f"{fqdn}: expected <name>.<domain> or <sites.host>.<domain>/<name>")
    target = a.target or ".".join(fqdn.split(".")[-2:])
    ctx = tls_context(a.cafile)
    results = [("dns", check_dns(fqdn, target)), ("cert", check_cert(fqdn, a.box, ctx))]
    if results[1][1][0] == DONE:
        route, why = (None, "") if a.open else box_route(fqdn + base if path else fqdn)
        open_route = a.open or (route is not None and not route.get("forwardAuth"))
        probe = a.login_probe or (route or {}).get("loginProbe", "")
        site = bool((route or {}).get("site"))
        results.append(("login", check_login(fqdn, a.box, ctx, open_route, probe, "" if route else why, base, site)))
    else:
        results.append(("login", (UNMEASURED, "not asked: without a valid certificate no browser gets that far")))
    codes = set()
    for what, (code, msg) in results:
        print(f"{ {DONE: 'ok  ', FAILED: 'FAIL', UNMEASURED: '??  '}[code]} {what:<5} {msg}")
        codes.add(code)
    # a failed check says what to do, so it wins over one that could not be measured
    worst = FAILED if FAILED in codes else UNMEASURED if UNMEASURED in codes else DONE
    print({DONE: f"route done: https://{shown}/", FAILED: "route not done", UNMEASURED: "route not measured: say so, do not call it done"}[worst])
    return worst


# ── ship: one wish, one card (#1332, #1336) ──────────────────────────────

GH = os.environ.get("LAIB_APP_GH") or "gh"


def laib_json(*args: str, stdin: str | None = None) -> tuple[int, object, str]:
    """(exit, parsed JSON or None, raw output) of one laib call"""
    p = subprocess.run([LAIB, *args], capture_output=True, text=True, input=stdin, timeout=600)
    try:
        return p.returncode, json.loads(p.stdout), p.stdout + p.stderr
    except ValueError:
        return p.returncode, None, p.stdout + p.stderr


GH = os.environ.get("LAIB_APP_GH") or "gh"
REGISTRY = os.environ.get("LAIB_APP_REGISTRY") or "https://ghcr.io"   # ghcr.io's API; a test points it elsewhere
MANIFESTS = ", ".join(("application/vnd.oci.image.index.v1+json", "application/vnd.docker.distribution.manifest.list.v2+json",
                       "application/vnd.oci.image.manifest.v1+json", "application/vnd.docker.distribution.manifest.v2+json"))
STARTED = re.compile(r"image=(\S+?)@(sha256:[0-9a-f]{64}).*?started=(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)")


def gemerged(repo: str, pr: str) -> tuple[float | None, str, str]:
    """(merged at, merge commit, why not) of one pull request"""
    p = subprocess.run([GH, "pr", "view", pr, "-R", repo, "--json", "mergedAt,mergeCommit,state"], capture_output=True, text=True, timeout=60)
    try:
        d = json.loads(p.stdout)
    except ValueError:
        return None, "", f"gh pr view {repo}#{pr} antwortet nicht: {(p.stderr or p.stdout).strip()[:200]}"
    if not d.get("mergedAt") or not (d.get("mergeCommit") or {}).get("oid"):
        return None, "", f"{repo}#{pr} ist nicht gemerged ({d.get('state', '?')})"
    t = calendar.timegm(time.strptime(d["mergedAt"][:19], "%Y-%m-%dT%H:%M:%S"))
    return t, d["mergeCommit"]["oid"], ""


def gebaut(image: str, tag: str) -> tuple[set[str] | None, str]:
    """the digests the registry has for image:tag (its index and each platform's manifest); None and why when
    it cannot say, an empty set when the tag is not there yet"""
    host, _, path = image.partition("/")
    if host != "ghcr.io":
        return None, f"{image}: nur Images von ghcr.io lassen sich hier nachsehen"
    try:
        with urllib.request.urlopen(f"{REGISTRY}/token?scope=repository:{path}:pull", timeout=30) as r:
            token = json.load(r)["token"]
        req = urllib.request.Request(f"{REGISTRY}/v2/{path}/manifests/{tag}", headers={"Authorization": "Bearer " + token, "Accept": MANIFESTS})
        with urllib.request.urlopen(req, timeout=30) as r:
            out = {r.headers.get("Docker-Content-Digest", "")}
            body = json.load(r)
    except urllib.error.HTTPError as e:
        return (set(), "") if e.code == 404 else (None, f"die Registry antwortet {e.code}")
    except (OSError, ValueError, KeyError) as e:
        return None, f"die Registry antwortet nicht ({type(e).__name__})"
    out |= {m.get("digest", "") for m in body.get("manifests") or [] if isinstance(m, dict)}
    return {d for d in out if d.startswith("sha256:")}, ""


def laeuft(dienst: str) -> tuple[list[tuple[str, str, float]] | None, str]:
    """[(image, digest, started)] of the service's containers from laib inspect; None and why when unread"""
    code, d, raw = laib_json("inspect", dienst)
    if code != 0 or not isinstance(d, dict):
        return None, f"laib inspect {dienst}: {raw.strip()[:200]}"
    out = []
    for c in (d.get("containers") or {}).values():
        m = STARTED.search(str(c))
        if m:
            out.append((m.group(1), m.group(2), calendar.timegm(time.strptime(m.group(3), "%Y-%m-%d %H:%M:%S"))))
    return (out, "") if out else (None, f"laib inspect {dienst} nennt keinen laufenden Container mit Image")


def dauer(minuten: float) -> str:
    m = round(minuten)
    if m < 90:
        return "einer Minute" if m == 1 else f"{m} Minuten"
    return f"{round(m / 60)} Stunden" if m < 48 * 60 else f"{round(m / 1440)} Tagen"


def uhr(t: float) -> str:
    return time.strftime("%d.%m. %H:%M", time.localtime(t))


def live_messen(repo: str, pr: str, dienst: str, now: float) -> tuple[int, str, dict]:
    """(exit, the sentence, the facts) of one look"""
    merged, sha, why = gemerged(repo, pr)
    if merged is None:
        return UNMEASURED, why, {}
    running, why = laeuft(dienst)
    if running is None:
        return UNMEASURED, why, {"gemerged": merged, "commit": sha}
    image = running[0][0]
    digests, why = gebaut(image, sha)
    fakten = {"gemerged": merged, "commit": sha, "image": image, "gebaut": sorted(digests or []), "laeuft": [r[1] for r in running]}
    if digests is None:
        return UNMEASURED, why, fakten
    seit = round((now - merged) / 60)
    if not digests:
        return FAILED, f"Noch nicht live: {repo}#{pr} ist seit {seit} Minuten gemerged, das Image {image}:{sha[:12]} ist noch nicht gebaut (die Prüfungen von {repo} laufen noch).", fakten
    hit = [r for r in running if r[1] in digests]
    if not hit:
        return FAILED, (f"Noch nicht live: {repo}#{pr} ist seit {seit} Minuten gemerged und gebaut, die Box läuft noch mit {running[0][1][:19]}. "
                        "Ein neues Image kommt mit dem nächtlichen Update oder `laib updates --now`; wartet es auf eine Freigabe, steht es in `laib inbox`."), fakten
    start = max(r[2] for r in hit)
    fakten.update(live=start, minuten=round((start - merged) / 60))
    # the container's start: it went live then or earlier (a later restart moves the start), so „höchstens“
    return DONE, (f"Live nach höchstens {dauer((start - merged) / 60)}: {repo}#{pr} gemerged {uhr(merged)}, läuft auf der Box seit "
                  f"{uhr(start)} ({dienst}, {hit[0][1][:19]})."), fakten


def karte(text: str) -> None:
    """a line on the card this command runs for (werkstatt-fertig's logbook, .karte.jsonl); nothing outside a card"""
    ws = os.environ.get("HERMES_KANBAN_WORKSPACE") or ""
    if ws and os.path.isdir(ws):
        try:
            with open(os.path.join(ws, ".karte.jsonl"), "a", encoding="utf-8") as f:
                f.write(json.dumps({"zeit": time.time(), "text": text[:2000]}, ensure_ascii=False) + "\n")
        except OSError:
            pass


def cmd_live(a) -> int:
    m = re.fullmatch(r"([\w.-]+/[\w.-]+)#(\d+)", a.pr)
    if not m:
        return die("live: <owner/repo>#<pr>, etwa mdopp/homes#480", 2)
    ende = time.time() + a.warten * 60
    while True:
        code, satz, fakten = live_messen(m.group(1), m.group(2), a.dienst, time.time())
        if code != FAILED or time.time() >= ende:
            break
        time.sleep(min(60, max(1, ende - time.time())))
    if code in (DONE, FAILED):   # a measured answer is the card's; one that could not be measured says so only here
        karte(satz)
    print(json.dumps(dict(fakten, satz=satz, exit=code), ensure_ascii=False) if a.json else satz)
    return code


def git_out(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


SPIELTEST = "spieltest.json"   # a page's own play test, beside its index.html (laib#1577)


def spieltest_unterwegs(path: Path) -> dict | None:
    """a play test's steps, or None when there is none; ValueError when it is not one"""
    if not path.is_file():
        return None
    try:
        t = json.loads(path.read_text())
    except ValueError as e:
        raise ValueError(f"{path.name} ist kein JSON: {e}") from e
    schritte = t.get("schritte") if isinstance(t, dict) else None
    if not isinstance(schritte, list) or not schritte or not all(isinstance(x, dict) for x in schritte) \
            or not any(x.get("pruefe") or x.get("ereignis") for x in schritte) or len(schritte) > 200:
        raise ValueError(f"{path.name}: „schritte“ ist eine Liste von höchstens 200 Schritten mit mindestens einer Prüfung "
                         "(pruefe oder ereignis)")
    return {"schritte": schritte}


# A game as the Spielhalle serves it (owner 2026-12-18: „unfair — die Spielhalle sollte das können, oder die
# Einschränkung sollte der Werkstatt bekannt sein“). Copied from mdopp/laib-apps apps/spielhalle/seiten.go, its
# spielCSP and shim (at d505f8b, 2026-12-14): it stores the one HTML and serves it under that header, with the shim
# before the first script. No test sees across the two repos: a change there is copied here, by hand.
SPIELHALLE_CSP = ("sandbox allow-scripts allow-pointer-lock; default-src 'none'; script-src 'unsafe-inline' 'unsafe-eval' blob:; "
                  "style-src 'unsafe-inline'; img-src data: blob:; font-src data:; media-src data: blob:; worker-src blob:; "
                  "connect-src 'none'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'")
SPIELHALLE_SHIM = r"""<script>(function(){var of=window.fetch,n=0,w={},sp={},K=function(){return Object.keys(sp)};
try{sp=JSON.parse(decodeURIComponent(location.hash.slice(1))||'{}')||{}}catch(e){}
function sv(){parent.postMessage({spielhalle:1,speicher:JSON.stringify(sp)},'*')}
var ls={getItem:function(k){return K().indexOf(String(k))<0?null:sp[k]},setItem:function(k,v){sp[String(k)]=String(v);sv()},
removeItem:function(k){delete sp[k];sv()},clear:function(){sp={};sv()},key:function(i){return K()[i]||null}};
Object.defineProperty(ls,'length',{get:function(){return K().length}});
try{Object.defineProperty(window,'localStorage',{value:ls,configurable:true})}catch(e){}
addEventListener('message',function(e){var d=e.data;if(e.source!==parent||!d||d.spielhalle!==1||!w[d.nr])return;var p=w[d.nr];delete w[d.nr];p(d);});
window.fetch=function(u,o){var s=String(u&&u.url||u).split(/[?#]/)[0];if(!/(^|\/)agent$/.test(s))return of.apply(this,arguments);o=o||{};
return new Promise(function(res,rej){var nr=++n,sig=o.signal;if(sig&&sig.aborted)return rej(new DOMException('Abgebrochen','AbortError'));
if(sig)sig.addEventListener('abort',function(){if(w[nr]){delete w[nr];rej(new DOMException('Abgebrochen','AbortError'));}});
w[nr]=function(d){if(d.fehler)rej(new TypeError(d.fehler));else res(new Response(d.body,{status:d.status,headers:{'Content-Type':'application/json'}}));};
parent.postMessage({spielhalle:1,nr:nr,body:typeof o.body==='string'?o.body:''},'*');});};})();</script>"""
NACHLADEN = ("Die Seite lädt {} nach; in der Spielhalle gibt es nur diese eine Datei und kein Nachladen. "
             "Bette es in die Seite ein.")
# Chromium's console line for a load the CSP refused: „Connecting to '<url>' violates …“, „Fetch API cannot load <url>.
# Refused …“, older „Refused to load the script '<url>' because it violates …“
CSP_VERWEIGERT = re.compile(r"'([^']+)' (?:because it )?violates the following Content Security Policy|cannot load (\S+?)\. Refused")


def mit_shim(html: str) -> str:
    """the shim before the game's first script, as the Spielhalle's mitShim: after <head>, else <html>, else the doctype"""
    for muster in (r"(?i)<head(\s[^>]*)?>", r"(?i)<html(\s[^>]*)?>", r"(?i)<!doctype[^>]*>"):
        m = re.search(muster, html)
        if m:
            return html[:m.end()] + SPIELHALLE_SHIM + html[m.end():]
    return SPIELHALLE_SHIM + html


def halle(page: Path, name: str):
    """(handler, the paths asked for): only this page, under the Spielhalle's header; every other path 404, listed"""
    from http.server import BaseHTTPRequestHandler
    body, fremd = mit_shim(page.read_text(encoding="utf-8", errors="replace")).encode(), []

    class Halle(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def antwort(self):
            pfad = urllib.parse.urlsplit(self.path).path
            if self.command == "GET" and pfad in ("/", "/" + name):
                inhalt = body
                self.send_response(200)
                self.send_header("Content-Security-Policy", SPIELHALLE_CSP)
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Type", "text/html; charset=utf-8")
            else:
                if pfad != "/favicon.ico":   # the browser's own, not the page's
                    fremd.append(urllib.parse.unquote(pfad.lstrip("/")))
                inhalt = "Dieses Spiel gibt es hier nicht (mehr).".encode()
                self.send_response(404)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(inhalt)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(inhalt)

        do_GET = do_POST = do_HEAD = do_PUT = do_PATCH = do_DELETE = antwort

    return Halle, fremd


def nachgeladen(got: dict, origin: str, name: str, fremd: list[str]) -> list[str]:
    """what the page tried to load besides itself: refused by the CSP (the console), failed, or asked of the server"""
    urls = [m.group(1) or m.group(2) for t in (got.get("console") or []) + (got.get("pageErrors") or [])
            for m in CSP_VERWEIGERT.finditer(t)]
    urls += [f.split(" ", 1)[1] for f in got.get("failed") or [] if " " in f]
    out = []
    for u in urls + fremd:
        p = urllib.parse.unquote(urllib.parse.urlsplit(u).path.lstrip("/")) if u.startswith(origin) else u
        if p not in ("", name, "favicon.ico") and not p.startswith(("data:", "blob:")) and p not in out:
            out.append(p)
    return out


def preview(folder: Path, out: str, html: str = "", spiel: dict | None = None,
            spielhalle: bool = False) -> tuple[int, list[str], str]:
    """the site's files served here on loopback, looked at on a phone, its play test played when it has one:
    (exit, lines, the card's sentence). spielhalle: only the one page, as the Spielhalle serves a game"""
    import functools, threading
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

    class Stumm(SimpleHTTPRequestHandler):
        extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".html": "text/html; charset=utf-8",
                          ".js": "text/javascript; charset=utf-8", ".json": "application/json"}

        def log_message(self, *a):
            pass

    fremd: list[str] = []
    if spielhalle:
        handler, fremd = halle(folder / (html or "index.html"), html or "index.html")
    else:
        handler = functools.partial(Stumm, directory=str(folder))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        w, h = VIEWPORTS["phone"]
        got = browser("look", {"url": f"{origin}/{html}", "width": w, "height": h, "mobile": True,
                               "out": os.path.abspath(out), "full": False, "timeout": 30000, "resolve": "",
                               **({"spieltest": spiel} if spiel else {})}, 180 if spiel else 90)
    finally:
        srv.shutdown()
        srv.server_close()
    code, lines = verdict(got)
    for p in nachgeladen(got, origin, html or "index.html", fremd) if spielhalle and got.get("ok") else []:
        code, lines = FAILED, lines + ["FAIL " + NACHLADEN.format(p)]
    if code == DONE and not (got.get("title") or "").strip():
        code, lines = FAILED, lines + ["FAIL the page has no title"]
    said = f"Vorschau auf dem Telefon (412×915) angesehen: Titel „{got.get('title')}“, keine Skriptfehler, Bild {os.path.abspath(out)}"
    if spiel and code == DONE:
        n = len(got.get("punkte") or [])
        said += f"; Spieltest gespielt: {n} von {n} Prüfungen erfüllt"
    return code, lines, said


def cmd_spieltest(a) -> int:
    folder = Path(a.ordner)
    html = a.html or "index.html"
    if not (folder / html).is_file():
        return die(f"{folder / html}: no page to play", UNMEASURED)
    try:
        spiel = spieltest_unterwegs(folder / SPIELTEST)
    except ValueError as e:
        return die(str(e), FAILED)
    if spiel is None:
        return die(f"no {SPIELTEST} in {folder}: write the page's play test first (laib-app --help, guide/apps.md „Spieltest“)", UNMEASURED)
    code, lines, said = preview(folder, a.out or f"spieltest-{folder.resolve().name}.png", html, spiel, spielhalle=True)
    print("\n".join(lines))
    if code == DONE:
        print(said)
    return code


def the_pr(repo: Path, branch: str) -> dict:
    """the branch's open pull request, opened when there is none"""
    view = [GH, "pr", "view", branch, "--json", "number,headRefOid,state,url"]
    p = subprocess.run(view, cwd=repo, capture_output=True, text=True)
    if p.returncode != 0 or json.loads(p.stdout or "{}").get("state") != "OPEN":
        subprocess.run([GH, "pr", "create", "--fill", "--head", branch], cwd=repo, check=True, capture_output=True, text=True)
        p = subprocess.run(view, cwd=repo, capture_output=True, text=True, check=True)
    return json.loads(p.stdout)


def card_for(pr: str) -> dict | None:
    """the open or decided card that names this pull request"""
    _, got, _ = laib_json("inbox", "--all", "--limit", "0")
    items = got if isinstance(got, list) else (got or {}).get("proposals") or [] if isinstance(got, dict) else []
    mine = [c for c in items if isinstance(c, dict) and c.get("pr") == pr]
    return max(mine, key=lambda c: c.get("id", 0)) if mine else None


def route_of(text: str) -> tuple[str, str]:
    """(path or host, exposure) of a template's first route"""
    where = re.search(r"(?m)^\s*-?\s*(path|host):\s*([a-z0-9-]+)", text)
    exp = re.search(r"(?m)^\s*exposure:\s*(\w+)", text)
    return (f"{where.group(1)}:{where.group(2)}" if where else ""), (exp.group(1) if exp else "internal")


def public_card(name: str, reason: str) -> int:
    """the second card (#1336): only the route's exposure, internal → public"""
    code, got, raw = laib_json("state", f"services/{name}/laib.yml")
    text = (got or {}).get("content") if isinstance(got, dict) else None
    if code != 0 or not text:
        return die(f"laib state services/{name}/laib.yml: {raw.strip()[:200]}")
    new = re.sub(r"(?m)^(\s*)exposure:\s*internal\b", r"\1exposure: public", text, count=1)
    if new == text:
        print(f"{name} ist schon öffentlich, oder seine Route sagt nicht exposure: internal: keine zweite Karte")
        return DONE
    patch = "".join(difflib.unified_diff(text.splitlines(True), new.splitlines(True), f"a/services/{name}/laib.yml", f"b/services/{name}/laib.yml"))
    p = subprocess.run([LAIB, "propose", "--patch", reason or f"„{name}“ aus dem Internet erreichbar machen"], input=patch, capture_output=True, text=True)
    sys.stdout.write(p.stdout)
    sys.stderr.write(p.stderr)
    return p.returncode


def cmd_ship(a) -> int:
    repo, name = Path(a.repo), a.name
    folder = next((repo / k / name for k in ("sites", "templates") if (repo / k / name / "laib.yml").exists()), None)
    if folder is None:
        return die(f"{name}: no sites/{name}/ or templates/{name}/ in {repo} (laib-app new {name} --site)")
    site = folder.parent.name == "sites"
    where, exposure = route_of((folder / "laib.yml").read_text())
    if exposure != "internal":
        return die(f"{name}: a new page runs at home first (#1336): set exposure: internal in {folder}/laib.yml and ship with --public; "
                   "the second card makes it public once you have looked")
    branch = git_out(repo, "rev-parse", "--abbrev-ref", "HEAD")
    if branch in ("main", "master", "HEAD") or git_out(repo, "status", "--porcelain"):
        return die(f"ship from a committed feature branch, not {branch!r} with uncommitted changes (git switch -c feat/{name}, commit)")
    registry = registry_name(repo.name)
    prs = [GH, "pr", "view", branch, "--json", "number"]
    known = subprocess.run(prs, cwd=repo, capture_output=True, text=True)
    pr = f"{registry}#{json.loads(known.stdout)['number']}" if known.returncode == 0 else ""
    card = card_for(pr) if pr else None
    if card is None:
        said = "Ein Programm mit Server: die Vorschau gibt es erst nach der Installation, zu Hause"
        if site:
            try:
                spiel = spieltest_unterwegs(folder / SPIELTEST)   # „the page loads“ is not „the game plays“ (laib#1577)
            except ValueError as e:
                return die(f"{e}: no pull request, no card", FAILED)
            code, lines, said = preview(folder, a.out or f"vorschau-{name}.png", spiel=spiel)
            print("\n".join(lines))
            if code != DONE:
                return die("the preview is not clean: no pull request, no card", code)
        subprocess.run(["git", "-C", str(repo), "push", "-q", "-u", "origin", branch], check=True)
        got = the_pr(repo, branch)
        pr, head = f"{registry}#{got['number']}", got["headRefOid"]
        print(f"pull request {got['url']} at {head[:12]}")
        values = []
        if not site:   # the image the card names is the one CI built from this head (scaffold apps.yml, #1332)
            if subprocess.run([GH, "pr", "checks", str(got["number"]), "--watch", "--fail-fast"], cwd=repo).returncode != 0:
                return die("the pull request's checks are red: no card", FAILED)
            values = [f"IMAGE=ghcr.io/{owner_of(repo)}/{name}:{head}"]
        p = subprocess.run([LAIB, "propose", "--add", name, "--pr", pr, *values, "--evidence", said,
                            a.reason or f"Neue Seite „{name}“ aus der Werkstatt"], capture_output=True, text=True)
        sys.stdout.write(p.stdout)
        sys.stderr.write(p.stderr)
        if p.returncode != 0:
            return p.returncode
        card = card_for(pr) or {}
    print(f"card #{card.get('id')} for {pr}: the owner approves it in the Inbox (one tap); then Laib merges and installs")
    deadline = time.time() + a.wait * 60
    while card.get("status") == "open" or card.get("outcome") == "waiting":
        if time.time() >= deadline:
            print(f"wartet auf den Tipp des Owners: Karte #{card.get('id')}; laib-app ship {name} setzt danach fort. "
                  "Auf einer Karte des Auftragsbretts: blockiere sie jetzt, die Werkstatt gibt sie dir nach seiner "
                  "Entscheidung zurück (laib#1577)")
            return DONE
        time.sleep(30)
        card = card_for(pr) or card
    if card.get("status") in ("rejected", "stale") or card.get("outcome") in ("rolled-back", "rejected", "no-effect"):
        return die(f"card #{card.get('id')} ended {card.get('status')}/{card.get('outcome')}: {card.get('rejectReason') or card.get('because') or card.get('staleReason') or ''}", FAILED)
    _, box, _ = laib_json("state", "box.yml")
    data = (box or {}).get("data") or {} if isinstance(box, dict) else {}
    domain, host = data.get("domain", ""), (data.get("sites") or {}).get("host") or "apps"
    kind, value = where.split(":", 1)
    target = f"{host}.{domain}/{value}" if kind == "path" else f"{value}.{domain}"
    print(f"installed: checking https://{target}/ at home")
    code = main(["check", target])
    if code != DONE:
        print(f"{name} runs at home only (internal, family), and its check is not green: nothing made public. "
              f"Say the reason on the wish's card; take it back with a card of its own (laib propose)")
        return code
    if a.public:
        return public_card(name, a.reason and f"„{name}“ aus dem Internet erreichbar machen: {a.reason}")
    return DONE


# ── look, mermaid ────────────────────────────────────────────────────────

def browser(mode: str, args: dict, timeout: float, extra: dict | None = None) -> dict:
    """one run of browser.mjs: its JSON line, or {"ok": False, "error": why}; extra: environment only for it (the
    test account's password: never argv, where ps shows it)"""
    env = dict(os.environ, PLAYWRIGHT_BROWSERS_PATH=str(BROWSER / "ms-playwright"), **(extra or {}))   # the image's, not a repo's ~/.cache
    try:
        p = subprocess.run(["node", str(BROWSER / "browser.mjs"), mode, json.dumps(args)], capture_output=True, text=True,
                           timeout=timeout, env=env)
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"ok": False, "error": f"the browser did not answer: {e}"}
    line = (p.stdout.strip().splitlines() or [""])[-1]
    try:
        return json.loads(line)
    except ValueError:
        return {"ok": False, "error": f"the browser did not start (exit {p.returncode}): {(p.stderr or p.stdout).strip()[-400:]}"}


def box_names() -> list[str]:
    """the box's route names (`laib net`), or none when it cannot say"""
    try:
        p = subprocess.run([LAIB, "net"], capture_output=True, text=True, timeout=60)
        # a page on a path (apps.<domain>/spielhalle/) is its host's name: Chromium maps hosts, and the page asks the host
        names = [n["name"].split("/")[0] for n in json.loads(p.stdout).get("names") or [] if n.get("name")] if p.returncode == 0 else []
        return list(dict.fromkeys(names))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return []


def resolver_rules(host: str, box: str, names: list[str]) -> str:
    """Chromium's --host-resolver-rules sending the box's names to its Caddy:
    inside the Werkstatt the box's LAN address does not answer, the host does
    (as for `laib-app check`). Only when the page is one of the box's routes,
    then all of them: its login redirects to auth.<domain>."""
    if host not in names:
        return ""
    try:
        ip = socket.gethostbyname(box_addr(box)[0])
    except OSError:
        return ""
    return ", ".join(f"MAP {n} {ip}" for n in names)


def verdict(got: dict) -> tuple[int, list[str]]:
    """(exit code, summary lines) of one look"""
    if not got.get("ok"):
        return UNMEASURED, [f"??   could not look at {got.get('url', 'the page')}: {got.get('error', '?')}",
                            "page not looked at: say so, do not call it done"]
    status, errors = got.get("status", 0), (got.get("pageErrors") or []) + (got.get("console") or [])
    lines = [f"{'ok  ' if 200 <= status < 300 else 'FAIL'} status {status} {got.get('finalUrl') or got.get('url')}",
             f"     title {got.get('title')!r}",
             f"{'ok  ' if not errors else 'FAIL'} console errors {len(errors)}"]
    lines += [f"       {e[:300]}" for e in errors[:10]]
    punkte = got.get("punkte")
    if punkte is not None:
        lines += [f"{'ok  ' if p.get('ok') else 'FAIL'} Spieltest: {p.get('satz')}" + ("" if p.get("ok") else f" ({p.get('grund')})")
                  for p in punkte]
    failed = got.get("failed") or []
    lines.append(f"     failed requests {len(failed)}")
    lines += [f"       {f[:300]}" for f in failed[:10]]
    if (got.get("finalUrl") or "").startswith(("https://auth.", "http://auth.")):
        lines.append("     the page sent to the login (auth.<domain>): what is seen is Authelia, not the app")
    breit, sicht = got.get("breite") or 0, got.get("sicht") or 0
    if sicht and breit > sicht + 1:   # said, not failed: a map or a table may scroll on purpose
        lines.append(f"!!   wider than the screen: the page needs {breit} px of {sicht}, "
                     + ("so something sticks out on the right" if got.get("viewport", True) else
                        'it has no <meta name="viewport" content="width=device-width">, so a phone shows it tiny'))
    lines.append(f"     screenshot {got.get('screenshot')}")
    if got.get("angemeldet"):
        lines.append("     signed in as the Werkstatt's test account (pruefer)")
    bad = not 200 <= status < 300 or errors or any(not p.get("ok") for p in punkte or [])
    if not bad:
        lines.append("page looked at: open the screenshot before you call it done")
    elif 200 <= status < 300 and not errors:
        lines.append("the play test is red: the game does not do what spieltest.json says")
    else:
        lines.append("page has errors")
    return (FAILED if bad else DONE), lines


PRUEFER = "pruefer"   # the Werkstatt's test account (laib#1577, Q1): family, no data of its own
DIENSTE = os.environ.get("WERKSTATT_DIENSTE") or "/run/laib/dienste.json"


def pruefer_passwort() -> str:
    """the test account's password, dev's alone (its 0600 file); "" for a worker or without the account"""
    try:
        with open(DIENSTE) as f:
            return str((json.load(f).get("pruefer") or {}).get("token") or "")
    except (OSError, ValueError, AttributeError):
        return ""


def login_erlaubt(url: str, routes: list[dict]) -> tuple[bool, str]:
    """(allowed, why not): --login only on a page of the family behind Authelia's one factor — Homes and the pages
    under the sites host (a route with a path) — never an admin's page, a second factor's, or one with its own login"""
    u = urllib.parse.urlparse(url)
    ziel = (u.hostname or "") + (u.path or "/")
    best = None
    for r in routes:
        name = str(r.get("name") or "")
        if (ziel + "/").startswith(name.rstrip("/") + "/") and (best is None or len(name) > len(best.get("name") or "")):
            best = r
    if best is None:
        return False, "keine Route der Box"
    family = "family" in str(best.get("subject") or "")
    homes = str(best.get("upstream") or "").split(" ")[0] == "homes"
    if best.get("forwardAuth") and best.get("policy") == "one_factor" and family and (homes or "/" in str(best.get("name"))):
        return True, ""
    return False, f"{best.get('name')} ist keine Seite der Familie hinter der einfachen Anmeldung (Homes oder eine Seite unter dem Namen der Seiten)"


def box_routes() -> list[dict]:
    try:
        p = subprocess.run([LAIB, "net"], capture_output=True, text=True, timeout=60)
        return json.loads(p.stdout).get("names") or [] if p.returncode == 0 else []
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return []


def look_ueber_proxy(a, size: str, out: str) -> int:
    """a worker's --login: dev's proxy looks (werkstatt ansehen) and hands back the lines and the picture"""
    import base64, socket
    pfad = os.environ.get("WERKSTATT_PROXY") or "/run/werkstatt-proxy/dienste.sock"
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(a.timeout + 120)
            s.connect(pfad)
            s.sendall(json.dumps({"tool": "ansehen", "arguments": {"url": a.url, "groesse": "phone" if a.phone else "fold" if a.fold else (a.size or "wide"),
                                                                    "rahmen": a.rahmen or "",
                                                                    "voll": bool(a.full)}}).encode())
            s.shutdown(socket.SHUT_WR)
            teile = []
            while b := s.recv(1 << 16):
                teile.append(b)
        r = json.loads(b"".join(teile)).get("antwort") or {}
    except (OSError, ValueError) as e:
        print(f"??   could not look through the Werkstatt's proxy: {e}\npage not looked at: say so, do not call it done")
        return UNMEASURED
    if r.get("grund"):
        print(f"??   {r['grund']}\npage not looked at: say so, do not call it done")
        return UNMEASURED
    if r.get("png"):
        Path(out).write_bytes(base64.b64decode(r["png"]))
    print(str(r.get("text") or "").replace(r.get("bild") or "\0", os.path.abspath(out)))
    return int(r.get("code", UNMEASURED))


def cmd_look(a) -> int:
    size = a.size or "x".join(map(str, VIEWPORTS["phone" if a.phone else "fold" if a.fold else "wide"]))
    if not (m := re.fullmatch(r"(\d{2,5})x(\d{2,5})", size)):
        return die(f"--size {size}: expected WIDTHxHEIGHT, e.g. 412x915")
    # a page that is still only a file here (2026-12-23: workers had one, no address, and built their own browser script)
    datei = Path(a.url)
    lokal = "://" not in a.url and datei.suffix.lower() in (".html", ".htm") and (datei.is_file() or "/" not in a.url)
    if lokal and not datei.is_file():
        return die(f"{a.url}: no such file here; nothing looked at", UNMEASURED)
    url = datei.resolve().as_uri() if lokal else a.url if "://" in a.url else "https://" + a.url
    host = urllib.parse.urlparse(url).hostname or (datei.stem if lokal else "")
    out = a.out or f"look-{re.sub(r'[^a-z0-9]+', '-', host.lower()).strip('-') or 'page'}-{size}.png"
    env = None
    if a.login:
        routes = box_routes()
        ok, warum = login_erlaubt(url, routes)
        if not ok:
            return die(f"--login: {warum or 'the box names no routes (laib net)'}; nothing looked at", UNMEASURED)
        pw = pruefer_passwort()
        if not pw:
            if a.spieltest:
                return die("--login with --spieltest runs only in the owner's sessions: a worker plays its game on its "
                           "own copy (laib-app spieltest), what a worker wrote never runs as dev", UNMEASURED)
            if not os.access(DIENSTE, os.R_OK) and os.path.exists(os.environ.get("WERKSTATT_PROXY") or "/run/werkstatt-proxy/dienste.sock"):
                return look_ueber_proxy(a, size, out)   # a worker: dev's proxy looks, the password stays there
            return die("--login: the Werkstatt has no test account (pruefer): the owner creates it with one card "
                       "(laib propose --set services/auth/values.yml:PRUEFER=an); not looked at", UNMEASURED)
        env = {"LAIB_APP_LOGIN_PASSWORT": pw}
    try:
        spiel = spieltest_unterwegs(Path(a.spieltest)) if a.spieltest else None
    except ValueError as e:
        return die(str(e), FAILED)
    if a.spieltest and spiel is None:
        return die(f"{a.spieltest}: no such file", UNMEASURED)
    rules = "" if a.direct else resolver_rules(host, a.box, box_names())
    args = {"url": url, "width": int(m.group(1)), "height": int(m.group(2)), "mobile": a.phone or a.fold,
            "out": os.path.abspath(out), "full": a.full, "timeout": int(a.timeout * 1000), "resolve": rules,
            **({"login": PRUEFER} if env else {}), **({"spieltest": spiel} if spiel else {}),
            **({"rahmen": a.rahmen} if a.rahmen else {})}
    got = browser("look", args, a.timeout + (180 if spiel else 60) + (60 if env else 0), env)
    got.setdefault("url", url)
    code, lines = verdict(got)
    print(f"look {url} at {size}" + (" through the box's Caddy" if rules else ""))
    print("\n".join(lines))
    return code


def cmd_mermaid(a) -> int:
    try:
        src = Path(a.src).read_text()
    except OSError as e:
        return die(f"{a.src}: {e}")
    got = browser("mermaid", {"src": src, "out": os.path.abspath(a.out)}, 120)
    if not got.get("ok"):
        return die(f"{a.src} not drawn: {got.get('error')}")
    print(f"{a.out}: {got.get('bytes')} bytes of SVG")
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="laib-app", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new")
    n.add_argument("name")
    n.add_argument("--repo", default=DEFAULT_REPO)
    n.add_argument("--owner")
    n.add_argument("--port", type=int)
    n.add_argument("--group", default="family", choices=["family", "admins"])
    n.add_argument("--exposure", default="internal", choices=["internal", "public"])
    n.add_argument("--site", action="store_true", help="a page of plain files Caddy serves under the sites host (#1333)")
    n.add_argument("--path", action="store_true", help="the app under <sites.host>.<domain>/<name>/ instead of its own name (#1330)")
    n.add_argument("--auth", default="one_factor", choices=["one_factor", "none"], help="--site: none = anyone with the link (the owner decides)")
    r = sub.add_parser("register")
    r.add_argument("url")
    r.add_argument("reason", nargs="?")
    r.add_argument("--ref", default="main")
    c = sub.add_parser("check")
    c.add_argument("fqdn")
    c.add_argument("--box", default=BOX, help="where Caddy answers, host[:port] (default: the box, port 443)")
    c.add_argument("--cafile", default=os.environ.get("LAIB_APP_CAFILE"))
    c.add_argument("--target", help="the name the house's public IP has (default: the last two labels)")
    c.add_argument("--open", action="store_true", help="a route with auth: none, when the box cannot say (default: `laib net`)")
    c.add_argument("--login-probe", default="", help="auth: none: a path the app refuses without a session (default: the route's loginProbe)")
    sh = sub.add_parser("ship")
    sh.add_argument("name")
    sh.add_argument("reason", nargs="?", default="")
    sh.add_argument("--repo", default=DEFAULT_REPO)
    sh.add_argument("--public", action="store_true", help="meant for the internet: after the check at home, the second card (#1336)")
    sh.add_argument("--wait", type=float, default=0, help="minutes to wait for the owner's tap (default: file the card and return)")
    sh.add_argument("--out", help="the preview's PNG (default: vorschau-<name>.png here)")
    lk = sub.add_parser("look")
    lk.add_argument("url")
    vp = lk.add_mutually_exclusive_group()
    vp.add_argument("--phone", action="store_true", help="a phone, 412x915 (default: a desktop, 1280x800)")
    vp.add_argument("--fold", action="store_true", help="the phone unfolded, 884x1104")
    vp.add_argument("--size", help="WIDTHxHEIGHT")
    lk.add_argument("--full", action="store_true", help="the whole page, not only the first screen")
    lk.add_argument("--out", help="the PNG (default: look-<host>-<size>.png here)")
    lk.add_argument("--timeout", type=float, default=30, help="seconds for the page to load")
    lk.add_argument("--box", default=BOX, help="where the box's Caddy answers (default: the box)")
    lk.add_argument("--direct", action="store_true", help="the box's names as DNS answers them, not through its Caddy")
    lk.add_argument("--login", action="store_true", help="signed in as the Werkstatt's test account pruefer (family pages only, laib#1577)")
    lk.add_argument("--spieltest", help="a play test (spieltest.json) played after the load")
    lk.add_argument("--rahmen", help="the CSS selector of the frame the game runs in (the Spielhalle: #spiel)")
    st = sub.add_parser("spieltest")
    st.add_argument("ordner")
    st.add_argument("--html", help="the page in the folder (default index.html)")
    st.add_argument("--out", help="the PNG after the play (default spieltest-<folder>.png here)")
    lv = sub.add_parser("live")
    lv.add_argument("pr", help="<owner/repo>#<pr>")
    lv.add_argument("--dienst", required=True, help="the box's service that runs the repo's image (laib status)")
    lv.add_argument("--warten", type=float, default=0, help="minutes to wait until it is live (default: look once)")
    lv.add_argument("--json", action="store_true")
    mm = sub.add_parser("mermaid")
    mm.add_argument("src")
    mm.add_argument("out")
    a = ap.parse_args(argv)
    return {"new": cmd_new, "register": cmd_register, "check": cmd_check, "ship": cmd_ship, "look": cmd_look, "mermaid": cmd_mermaid,
            "spieltest": cmd_spieltest, "live": cmd_live}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

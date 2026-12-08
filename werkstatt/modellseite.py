#!/usr/bin/env python3
"""werkstatt-modellseite: the model tests' page (werkstatt modelltest, modelltest/seite.py) at modelle.<domain>,
behind Caddy and Authelia (admins; from outside two factors). Read-only and narrow: it serves the three files of
the page's folder by name (index.html, ergebnisse.json, laufend.json), nothing else in it, no listing, no symlink,
GET and HEAD only, and answers only to modelle.<domain> and loopback. The entrypoint runs it as nobody, so it
cannot write a byte, and keeps it running; the port is published on the host's loopback only (werkstatt.container).

  werkstatt-modellseite [--ordner DIR] [--port N] [--domain D]
"""
import argparse, os, stat, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DATEIEN = {"/": ("index.html", "text/html; charset=utf-8"), "/index.html": ("index.html", "text/html; charset=utf-8"),
           "/ergebnisse.json": ("ergebnisse.json", "application/json"), "/laufend.json": ("laufend.json", "application/json")}
# the page's own inline script and style; it fetches laufend.json from itself, nothing from elsewhere
CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src data:; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
LEER = ("<!DOCTYPE html><html lang=de><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
        "<title>Modelltest</title><p>Noch keine Ergebnisse: die Seite entsteht beim ersten Modelltest "
        "(werkstatt modelltest run oder vergleich).</p></html>\n").encode()


def lesen(ordner: Path, name: str) -> bytes | None:
    """the file's bytes, or None: missing, not a plain file, or a symlink (nothing outside the folder)"""
    try:
        fd = os.open(ordner / name, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None
        with os.fdopen(fd, "rb", closefd=False) as f:
            return f.read()
    finally:
        os.close(fd)


def handler(ordner: Path, hosts: set[str]):
    class H(BaseHTTPRequestHandler):
        server_version, sys_version = "werkstatt-modellseite", ""

        def antwort(self, code: int, body: bytes, typ: str = "text/plain; charset=utf-8", kopf: bool = True):
            self.send_response(code)
            self.send_header("Content-Type", typ)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            if kopf:
                self.wfile.write(body)

        def do_GET(self, body: bool = True):
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0].lower()
            if host not in hosts:
                return self.antwort(421, b"falscher Host\n", kopf=body)
            weg = self.path.split("?", 1)[0]
            if weg not in DATEIEN:
                return self.antwort(404, b"nicht gefunden\n", kopf=body)
            name, typ = DATEIEN[weg]
            daten = lesen(ordner, name)
            if daten is None:
                if name == "index.html":
                    return self.antwort(200, LEER, "text/html; charset=utf-8", kopf=body)
                return self.antwort(404, b"nicht gefunden\n", kopf=body)
            return self.antwort(200, daten, typ, kopf=body)

        def do_HEAD(self):
            self.do_GET(body=False)

        def log_message(self, *_):   # no log of who looked when
            pass

    for m in ("POST", "PUT", "DELETE", "PATCH", "OPTIONS"):
        setattr(H, f"do_{m}", lambda self: self.antwort(405, b"nur lesen\n"))
    return H


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="werkstatt-modellseite")
    ap.add_argument("--ordner", default=str(Path(os.environ.get("WERKSTATT_MODELLTEST_DIR") or "/workspace/modelltest") / "seite"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("WERKSTATT_MODELLSEITE_PORT") or 8793))
    ap.add_argument("--domain", default=os.environ.get("WERKSTATT_DOMAIN", ""))
    a = ap.parse_args(argv)
    if not a.domain:
        print("werkstatt-modellseite: WERKSTATT_DOMAIN is not set", file=sys.stderr)
        return 2
    hosts = {f"modelle.{a.domain}", "127.0.0.1", "localhost"}
    # podman forwards the host's loopback port to the container's address, not its loopback
    ThreadingHTTPServer(("0.0.0.0", a.port), handler(Path(a.ordner), hosts)).serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

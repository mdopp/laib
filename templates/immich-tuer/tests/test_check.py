"""immich-tuer-check against a local TLS server that answers as Caddy would."""
import http.server, json, os, ssl, subprocess, sys, tempfile, threading, unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "immich-tuer-check.py"
NAME = "immich.example.org"


class Door:
    def __init__(self, code):
        seen = self.seen = []

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append((self.headers["Host"], self.path))
                self.send_response(code)
                self.end_headers()

            def log_message(self, *a):
                pass
        d = tempfile.mkdtemp()
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=" + NAME, "-keyout", d + "/k", "-out", d + "/c"], check=True, capture_output=True)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(d + "/c", d + "/k")
        s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        s.socket = ctx.wrap_socket(s.socket, server_side=True)
        self.port = s.server_address[1]
        threading.Thread(target=s.serve_forever, daemon=True).start()


def run(port):
    d = tempfile.mkdtemp()
    env = {"PATH": os.environ["PATH"], "NAME": NAME, "TLS_HOST": "127.0.0.1", "TLS_PORT": str(port), "STATUS_DIR": d}
    subprocess.run([sys.executable, "-"], input=SCRIPT.read_text(), text=True, check=True, env=env, timeout=60)
    return json.loads(Path(d, "laib-status.json").read_text())


class Check(unittest.TestCase):
    def test_shut_for_a_stranger_is_quiet(self):
        d = Door(403)
        st = run(d.port)
        self.assertEqual((st["detail"], st["findings"]), ("zu für Geräte ohne Zertifikat", []))
        self.assertEqual(d.seen, [(NAME, "/api/server/ping")])

    def test_an_answer_from_immich_is_red(self):
        st = run(Door(200).port)
        self.assertEqual(st["findings"][0]["severity"], "rot")

    def test_shut_for_everybody_and_not_there_are_yellow(self):
        for port in (Door(502).port, 9):
            self.assertEqual(run(port)["findings"][0]["severity"], "gelb")


if __name__ == "__main__":
    unittest.main()

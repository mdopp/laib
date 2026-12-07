"""laib ADR 0039 §6, „Probe“: a trial's session (Homes' „Ausprobieren“)
runs with LAIB_PROBE set; then `laib --headers` (Claude Code's
headersHelper) and every call of `laib` carry X-Laib-Probe, and Laib files
whatever the session proposes as a Probe that it never approves. The
kernel side is cmd/laib/probe0039_test.go."""
import importlib.util, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent          # werkstatt/


def laibctl():
    spec = importlib.util.spec_from_file_location("laibctl", HERE / "laibctl.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class ProbeHeader(unittest.TestCase):
    def test_only_a_probe_session_carries_the_header(self):
        m = laibctl()
        os.environ.pop("LAIB_PROBE", None)
        self.assertEqual(m.headers("t"), {"Authorization": "Bearer t"})
        os.environ["LAIB_PROBE"] = "1"
        try:
            self.assertEqual(m.headers("t"), {"Authorization": "Bearer t", "X-Laib-Probe": "1"})
        finally:
            del os.environ["LAIB_PROBE"]

    def test_headers_helper_says_it(self):
        with tempfile.TemporaryDirectory() as d:
            tok = Path(d) / "token"
            tok.write_text("laib_pi_x\n")
            tok.chmod(0o600)
            env = {"PATH": os.environ["PATH"], "LAIB_TOKEN_FILE": str(tok), "LAIB_RUN_DIR": d, "HOME": d}
            out = subprocess.run([sys.executable, str(HERE / "laibctl.py"), "--headers"], env=env, capture_output=True, text=True)
            self.assertNotIn("X-Laib-Probe", json.loads(out.stdout), out.stderr)
            out = subprocess.run([sys.executable, str(HERE / "laibctl.py"), "--headers"], env={**env, "LAIB_PROBE": "1"}, capture_output=True, text=True)
            self.assertEqual(json.loads(out.stdout).get("X-Laib-Probe"), "1", out.stderr)


if __name__ == "__main__":
    unittest.main()

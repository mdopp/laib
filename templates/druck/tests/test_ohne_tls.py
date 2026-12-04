"""Plain IPP on the LAN, no TLS (field bug 2026-12-04): Android's print service took CUPS' _ipps
announcement (TXT TLS=1.2, adminurl https), did not trust CUPS' self-signed certificate, and every
job hung at „Auf Senden wird gewartet“. CUPS 2.4 announces that whenever it is built with TLS, so
CUPS announces nothing and the search announces each shared queue as _ipp only. Also: print jobs
reach the access log, and the status counts the jobs of the last 24 hours."""
import importlib.util
import os
import re
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("finden", HERE / "druck-finden.py")
finden = importlib.util.module_from_spec(spec)
spec.loader.exec_module(finden)


def cupsd_conf():
    s = (HERE / "druck-start.sh").read_text()
    return re.search(r"""cat > "\$D/cups/cupsd.conf" <<'EOF'\n(.*?)\nEOF\n""", s, re.S).group(1).splitlines()


def attr(tag, name, value):
    v = value.to_bytes(4, "big") if isinstance(value, int) else value.encode()
    return bytes([tag]) + len(name).to_bytes(2, "big") + name.encode() + len(v).to_bytes(2, "big") + v


def response(status=0):
    """what cupsd answers to Get-Printer-Attributes for the Epson's shared queue"""
    body = b"\x02\x00" + status.to_bytes(2, "big") + b"\x00\x00\x00\x01\x01"
    body += attr(0x47, "attributes-charset", "utf-8") + b"\x04"
    body += attr(0x41, "printer-make-and-model", "Epson WF-3540 Series, Epson Inkjet Printer Driver (ESC/P-R)")
    body += attr(0x45, "printer-uuid", "urn:uuid:4ac5b0a8-1c2e-3b8f-6d3e-0e1a2b3c4d5e")
    body += attr(0x23, "printer-type", 0x80D01C)   # color, duplex, copies, collate …
    for i, f in enumerate(("application/octet-stream", "application/pdf", "application/postscript", "image/jpeg",
                           "image/pwg-raster", "image/urf", "text/plain")):
        body += attr(0x49, "" if i else "document-format-supported", f)
    for i, u in enumerate(("CP1", "IS1-5-7", "MT1-2-3-4-5-8-10-11-12", "RS360", "SRGB24", "V1.4", "W8", "DM1")):
        body += attr(0x44, "" if i else "urf-supported", u)
    return body + b"\x03"


QUEUES = [{"queue": "Epson_WF-3540", "info": "Epson WF-3540 (über die Box)", "shared": True},
          {"queue": "HP_OfficeJet_Pro_9010", "info": "HP OfficeJet Pro 9010", "shared": False}]


class Config(unittest.TestCase):
    def test_cups_announces_nothing_and_asks_for_no_tls(self):
        conf = cupsd_conf()
        self.assertIn("Browsing No", conf)
        self.assertIn("DefaultEncryption Never", conf)
        self.assertFalse([l for l in conf if l.startswith("BrowseLocalProtocols") or l == "Browsing Yes"])

    def test_print_jobs_reach_the_access_log(self):
        self.assertIn("AccessLogLevel actions", cupsd_conf())

    def test_lan_only_access_is_unchanged(self):
        s = "\n".join(cupsd_conf())
        self.assertIn("<Location />\n  Order allow,deny\n  Allow localhost\n  Allow @LOCAL\n</Location>", s)


class Announcement(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        Path(self.dir.name, "hostname").write_text("atHome-Server\n")
        os.environ["DRUCK_HOSTNAME_FILE"] = str(Path(self.dir.name, "hostname"))
        self.services = Path(self.dir.name, "services")
        finden.SERVICES = str(self.services)

    def tearDown(self):
        self.dir.cleanup()

    def test_the_txt_is_cups_own_without_tls(self):
        txt = dict(finden.txt_record("Epson_WF-3540", finden.parse_ipp(response()), "(WF-3540 Series)", "atHome-Server"))
        self.assertNotIn("TLS", txt)
        self.assertEqual(txt["adminurl"], "http://atHome-Server.local.:631/printers/Epson_WF-3540")
        self.assertEqual(txt["rp"], "printers/Epson_WF-3540")
        self.assertEqual(txt["pdl"], "application/pdf,application/postscript,image/jpeg,image/pwg-raster,image/urf")
        self.assertEqual(txt["URF"], "CP1,IS1-5-7,MT1-2-3-4-5-8-10-11-12,RS360,SRGB24,V1.4,W8,DM1")
        self.assertEqual(txt["UUID"], "4ac5b0a8-1c2e-3b8f-6d3e-0e1a2b3c4d5e")
        self.assertEqual((txt["Color"], txt["Duplex"], txt["product"]), ("T", "T", "(WF-3540 Series)"))
        self.assertEqual(txt["printer-type"], "0x80D01E")

    def test_a_shared_queue_is_announced_as_ipp_only(self):
        self.assertEqual(finden.announce(QUEUES, attrs=lambda q: finden.parse_ipp(response())), [])
        self.assertEqual(sorted(os.listdir(self.services)), ["laib-Epson_WF-3540.service"])
        xml = (self.services / "laib-Epson_WF-3540.service").read_text()
        self.assertIn("<name replace-wildcards=\"yes\">Epson WF-3540 (über die Box) @ %h</name>", xml)
        self.assertEqual(re.findall(r"<type>(.*)</type>", xml), ["_ipp._tcp"])
        self.assertIn("<subtype>_universal._sub._ipp._tcp</subtype>", xml)
        self.assertNotIn("ipps", xml)
        self.assertNotIn("TLS=", xml)
        self.assertNotIn("https", xml)

    def test_a_queue_no_longer_shared_or_gone_is_no_longer_announced(self):
        finden.announce(QUEUES, attrs=lambda q: finden.parse_ipp(response()))
        finden.announce([QUEUES[0] | {"shared": False}], attrs=lambda q: finden.parse_ipp(response()))
        self.assertEqual(os.listdir(self.services), [])

    def test_a_queue_cupsd_cannot_describe_keeps_its_announcement_and_says_so(self):
        finden.announce(QUEUES, attrs=lambda q: finden.parse_ipp(response()))
        findings = finden.announce(QUEUES, attrs=lambda q: finden.parse_ipp(response(0x406)))
        self.assertEqual(len(findings), 1)
        self.assertIn("nicht angekündigt", findings[0]["detail"])
        self.assertTrue((self.services / "laib-Epson_WF-3540.service").exists())

    def test_our_own_announcement_is_not_found_again_as_a_printer(self):
        devices = [{"uri": "dnssd://Epson%20WF-3540%20(%C3%BCber%20die%20Box)%20%40%20atHome-Server._ipp._tcp.local/"}]
        self.assertEqual(finden.chosen(devices), {})

    def test_the_request_names_the_queue(self):
        self.assertIn(b"ipp://localhost/printers/Epson_WF-3540", finden.ipp_request("Epson_WF-3540"))


LPSTAT_O = """Epson_WF-3540-12        anonymous       1024   Fr 04 Dez 2026 09:12:03 CET
Epson_WF-3540-13        anonymous     204800   Fr 04 Dez 2026 09:40:51 CET
"""


class Auftraege(unittest.TestCase):
    def test_each_job_counts_once_for_24_hours_and_no_name_is_kept(self):
        seen = finden.auftraege(LPSTAT_O, {}, 1000)
        seen = finden.auftraege(LPSTAT_O.splitlines()[1], seen, 1120)   # the next round: one job forgotten by CUPS
        self.assertEqual(len(seen), 2)
        self.assertNotIn("anonymous", repr(seen))
        self.assertEqual(len(finden.auftraege("", seen, 1000 + 86400)), 0)

    def test_no_job_is_zero(self):
        self.assertEqual(finden.auftraege("", {}, 1000), {})


if __name__ == "__main__":
    unittest.main()

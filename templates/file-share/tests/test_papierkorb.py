"""The network drive's bins: file-share-papierkorb.py on a temporary share; the clock and the disk are faked, the
files are real. That deleted files get there is test_samba_real.py's."""
import contextlib, importlib.util, io, json, os, tempfile, types, unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parent.parent / "file-share-papierkorb.py"
DAY = 86400


class Bins(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.share, self.seen = Path(tmp.name, "share"), Path(tmp.name, "seen.json")
        for f in ("Papierkorb/music/a.mp3", "Papierkorb/b.txt", "personen/anna/Papierkorb/Fotos/c.jpg", "personen/anna/d.txt", "music/e.mp3"):
            self.file(f)
        spec = importlib.util.spec_from_file_location("papierkorb", SCRIPT)
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)
        self.m.SHARE, self.m.SEEN = str(self.share), str(self.seen)
        self.now = os.stat(self.share / "Papierkorb/b.txt").st_ctime + 1

    def file(self, name, size=1000):
        p = self.share / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x" * size)
        os.utime(p, (0, 0))   # an old photo keeps its date in the bin: it says nothing about when it was deleted

    def run_after(self, days, free=500_000):
        disk = types.SimpleNamespace(f_blocks=1_000_000, f_frsize=1, f_bavail=free)
        out = io.StringIO()
        with mock.patch.object(self.m.time, "time", lambda: self.now + days * DAY), mock.patch.object(self.m.os, "statvfs", lambda p: disk), contextlib.redirect_stdout(out):
            self.m.main()
        return out.getvalue()

    def left(self):
        return sorted(str(p.relative_to(self.share)) for p in self.share.rglob("*") if not p.is_dir() or p.is_symlink())

    # Ablauf L-214
    def test_thirty_days_and_only_the_bins(self):
        every = self.left()
        self.run_after(0)
        self.run_after(29)
        self.assertEqual(self.left(), every)
        out = self.run_after(31)
        self.assertEqual(self.left(), ["music/e.mp3", "personen/anna/d.txt"])
        self.assertTrue((self.share / "Papierkorb").is_dir())
        self.assertFalse((self.share / "Papierkorb/music").exists(), "an emptied folder goes")
        self.assertNotRegex(out, "mp3|anna|txt")
        self.assertNotRegex(self.seen.read_text(), "[a-z]")

    def test_a_folder_moved_in_by_hand_has_its_thirty_days(self):
        # its files keep their old ctime: only the ledger knows they are new here
        self.run_after(100)
        (self.share / "music").rename(self.share / "Papierkorb/music2")
        self.run_after(200)
        self.assertIn("Papierkorb/music2/e.mp3", self.left())
        self.run_after(231)
        self.assertNotIn("Papierkorb/music2/e.mp3", self.left())

    def test_a_lost_ledger_deletes_nothing_early(self):
        self.run_after(0)
        self.seen.write_text("{broken")
        self.run_after(31)
        self.assertIn("Papierkorb/b.txt", self.left())

    def test_little_room_takes_the_longest_waiting_first_and_no_more_than_needed(self):
        self.run_after(0)
        self.file("Papierkorb/neu.txt")
        st = {str(os.stat(self.share / f).st_ino): self.now + d for f, d in (("Papierkorb/b.txt", 1), ("Papierkorb/music/a.mp3", 2), ("personen/anna/Papierkorb/Fotos/c.jpg", 3))}
        self.seen.write_text(json.dumps(st))
        self.run_after(5, free=48_500)   # 1.500 bytes short of 5 %
        self.assertEqual(self.left(), ["Papierkorb/neu.txt", "music/e.mp3", "personen/anna/Papierkorb/Fotos/c.jpg", "personen/anna/d.txt"])

    def test_no_link_is_followed(self):
        (self.share / "personen/ben").mkdir()
        (self.share / "personen/ben/Papierkorb").symlink_to(self.share / "music")
        (self.share / "personen/carl").symlink_to(self.share / "personen/anna")
        (self.share / "Papierkorb/link").symlink_to(self.share / "music")
        self.run_after(0)
        self.run_after(31)
        self.assertIn("music/e.mp3", self.left())
        self.assertIn("personen/anna/d.txt", self.left())


if __name__ == "__main__":
    unittest.main()

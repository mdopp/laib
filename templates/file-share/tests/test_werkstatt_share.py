"""The Werkstatt share (#666): the Werkstatt's workspace in the LAN share for
the LLDAP admins only, read-write, and what Samba writes there stays the
Werkstatt's dev user's. What the units say; who gets in is test_samba_real.py's
and the VM's (vm-install, the file-share/logins step)."""
import re, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
WORKSPACE = "${DATA_DIR}/werkstatt/workspace"


class WerkstattShare(unittest.TestCase):
    def setUp(self):
        self.samba = (HERE / "file-share-samba.container").read_text()

    def test_mounted_beside_the_family_share_not_inside(self):
        self.assertIn(f"Volume={WORKSPACE}:/werkstatt\n", self.samba)
        for unit in ("file-share-filebrowser.container", "file-share-syncthing.container"):
            self.assertNotIn("werkstatt", (HERE / unit).read_text(), unit)   # #666: File Browser writes as core, Syncthing syncs to every device

    def test_declared_as_someone_elses_folder(self):
        # a declared data path, so podman finds it and the lint takes it; backed up by the Werkstatt
        laib = (HERE / "laib.yml").read_text()
        self.assertRegex(laib, r"- path: " + re.escape(WORKSPACE) + r"\b.*\n\s+backup: false")


if __name__ == "__main__":
    unittest.main()

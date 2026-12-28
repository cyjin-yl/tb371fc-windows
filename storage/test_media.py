import os
from pathlib import Path
import tempfile
import unittest

from media import create, devices, boot_files, FAT_MAX, PE_FILES, install_files


class MediaTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.out = self.root / "new"

    def test_isolation_and_backup(self):
        create(self.out)
        devices(self.out)
        with self.assertRaises(FileExistsError):
            create(self.out)
        boot = self.out / "lun0.raw"
        alias = self.root / "alias"
        alias.hardlink_to(boot)
        with self.assertRaisesRegex(ValueError, "isolated"):
            devices(self.out)
        alias.unlink()
        with boot.open("r+b") as f:
            f.seek(-4096, os.SEEK_END)
            f.write(b"BAD")
        with self.assertRaisesRegex(ValueError, "GPT header"):
            devices(self.out)

    def test_no_split_boot_wim_or_device_input(self):
        with self.assertRaisesRegex(ValueError, "missing"):
            boot_files(self.root)
        boot = self.root / PE_FILES[-1]
        boot.parent.mkdir()
        with boot.open("xb") as f:
            f.truncate(FAT_MAX + 1)
        with self.assertRaisesRegex(ValueError, "oversize"):
            boot_files(self.root)
        boot.unlink()
        boot.symlink_to(self.root)
        with self.assertRaisesRegex(ValueError, "symlink"):
            boot_files(self.root)

    @unittest.skipUnless(os.environ.get("LARGE_TEST_WIM"), "requires private synthetic >4 GiB WIM")
    def test_large_wim(self):
        wim = Path(os.environ["LARGE_TEST_WIM"])
        self.assertGreater(wim.stat().st_size, FAT_MAX)
        pieces = install_files(wim, self.root)
        self.assertIn("sources/install.swm", pieces)
        self.assertIn("sources/install2.swm", pieces)
        self.assertTrue(all(f.stat().st_size <= FAT_MAX for f in pieces.values()))


if __name__ == "__main__":
    unittest.main()

import hashlib
import tempfile
import unittest
import zipfile
from pathlib import Path

from scripts.release import ReleaseError, build_release, next_version, stamp_installer


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


class NextVersionTests(unittest.TestCase):
    def test_first_release_is_one_zero_zero(self):
        self.assertEqual(next_version([]), "1.0.0")
        self.assertEqual(next_version(["not-a-version", "v1.0"], ["release:major"]), "1.0.0")

    def test_patch_is_the_default_bump(self):
        self.assertEqual(next_version(["v1.2.3"]), "1.2.4")
        self.assertEqual(next_version(["v1.2.3"], ["documentation"]), "1.2.4")

    def test_minor_resets_patch(self):
        self.assertEqual(next_version(["v1.2.3"], ["release:minor"]), "1.3.0")

    def test_major_resets_minor_and_patch(self):
        self.assertEqual(next_version(["v1.2.3"], ["release:major"]), "2.0.0")

    def test_highest_label_wins(self):
        self.assertEqual(next_version(["v1.2.3"], ["release:patch", "release:minor"]), "1.3.0")

    def test_latest_tag_is_compared_numerically(self):
        self.assertEqual(next_version(["v1.9.0", "v1.10.0", "v1.2.0"]), "1.10.1")


class StampTests(unittest.TestCase):
    def test_stamps_version_and_checksum(self):
        stamped = stamp_installer("VERSION = None  # x\nARCHIVE_SHA256 = None\n", "1.2.3", "abc")
        self.assertEqual(stamped, 'VERSION = "1.2.3"\nARCHIVE_SHA256 = "abc"\n')

    def test_rejects_template_without_placeholders(self):
        with self.assertRaises(ReleaseError):
            stamp_installer('VERSION = "1.0.0"\nARCHIVE_SHA256 = None\n', "1.2.3", "abc")


class BuildReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name)

    def tearDown(self):
        self.temporary_directory.cleanup()

    def build(self, name):
        return build_release(REPOSITORY_ROOT, "1.2.3", self.root / name)

    def test_assets_are_consistent(self):
        archive, installer, sums = self.build("dist")
        archive_sha256 = hashlib.sha256(archive.read_bytes()).hexdigest()
        installer_text = installer.read_text(encoding="utf-8")
        self.assertIn('VERSION = "1.2.3"', installer_text)
        self.assertIn(f'ARCHIVE_SHA256 = "{archive_sha256}"', installer_text)
        expected_sums = (
            f"{archive_sha256}  {archive.name}\n"
            f"{hashlib.sha256(installer.read_bytes()).hexdigest()}  install.py\n"
        )
        self.assertEqual(sums.read_text(encoding="utf-8"), expected_sums)

    def test_archive_holds_the_pack_under_one_folder(self):
        archive, _, _ = self.build("dist")
        with zipfile.ZipFile(archive) as opened:
            names = opened.namelist()
        self.assertTrue(all(name.startswith("ai-quality-knowledge-1.2.3/") for name in names))
        for required in ("AGENTS.md", "ACKNOWLEDGEMENTS.md", "LICENSE", "hooks/delivery_gate.py", "knowledge/intake.md", "scripts/knowledge_adapters.py", "skills/gcs/SKILL.md"):
            self.assertIn(f"ai-quality-knowledge-1.2.3/{required}", names)
        self.assertFalse(any("__pycache__" in name or name.endswith(".pyc") for name in names))
        self.assertFalse(any("/tests/" in name or name.endswith("/install.py") for name in names))

    def test_rebuild_produces_identical_bytes(self):
        first = self.build("first")
        second = self.build("second")
        for left, right in zip(first, second):
            self.assertEqual(left.read_bytes(), right.read_bytes(), left.name)

    def test_rejects_invalid_version(self):
        with self.assertRaises(ReleaseError):
            build_release(REPOSITORY_ROOT, "v1.2", self.root / "dist")


if __name__ == "__main__":
    unittest.main()

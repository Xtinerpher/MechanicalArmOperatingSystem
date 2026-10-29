"""Keep package schema validation active when the runtime has no network."""

from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


@unittest.skipUnless(shutil.which("ament_xmllint"), "XML schema checks run in Humble")
class PackageSchemaTests(unittest.TestCase):
    def test_valid_manifests_pass_and_invalid_version_fails(self):
        from ament_index_python.packages import get_package_share_directory

        for package in ("dofbot_info", "dofbot_sorting"):
            path = Path(get_package_share_directory(package)) / "package.xml"
            valid = subprocess.run(["ament_xmllint", str(path)], capture_output=True, text=True)
            self.assertEqual(valid.returncode, 0, valid.stdout + valid.stderr)
            with tempfile.TemporaryDirectory() as folder:
                invalid = Path(folder) / "package.xml"
                text = path.read_text()
                version_start = text.index("<version>") + len("<version>")
                version_end = text.index("</version>")
                invalid.write_text(text[:version_start] + "invalid" + text[version_end:])
                result = subprocess.run(["ament_xmllint", str(invalid)],
                                        capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("not accepted by the pattern", result.stderr)

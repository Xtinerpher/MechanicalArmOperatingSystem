"""Keep package schema validation active when the runtime has no network."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


@unittest.skipUnless(shutil.which("ament_xmllint"), "XML schema checks run in Humble")
class PackageSchemaTests(unittest.TestCase):
    def test_valid_manifests_pass_and_invalid_version_fails(self):
        from ament_index_python.packages import get_package_share_directory

        environment = os.environ.copy()
        search_roots = (
            tuple(Path(__file__).resolve().parents)
            + (Path.cwd(),)
            + tuple(Path.cwd().parents)
        )
        catalog_candidates = [
            parent / "ci" / "ros-schema" / "catalog.xml"
            for parent in search_roots
        ]
        catalog_candidates.extend(
            Path(value)
            for value in environment.get("XML_CATALOG_FILES", "").split(os.pathsep)
            if value
        )
        catalog = next(
            (
                candidate for candidate in catalog_candidates if candidate.is_file()
            ),
            None,
        )
        self.assertIsNotNone(
            catalog,
            "offline ROS schema catalog is required for package validation",
        )
        existing_catalogs = environment.get("XML_CATALOG_FILES")
        catalog_path = str(catalog)
        existing_paths = (existing_catalogs or "").split(os.pathsep)
        if catalog_path not in existing_paths:
            existing_paths.insert(0, catalog_path)
        environment["XML_CATALOG_FILES"] = os.pathsep.join(
            value for value in existing_paths if value
        )

        for package in ("dofbot_info", "dofbot_sorting"):
            path = Path(get_package_share_directory(package)) / "package.xml"
            valid = subprocess.run(
                ["ament_xmllint", str(path)],
                capture_output=True,
                text=True,
                env=environment,
            )
            self.assertEqual(valid.returncode, 0, valid.stdout + valid.stderr)
            with tempfile.TemporaryDirectory() as folder:
                invalid = Path(folder) / "package.xml"
                text = path.read_text()
                version_start = text.index("<version>") + len("<version>")
                version_end = text.index("</version>")
                invalid.write_text(text[:version_start] + "invalid" + text[version_end:])
                result = subprocess.run(
                    ["ament_xmllint", str(invalid)],
                    capture_output=True,
                    text=True,
                    env=environment,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("not accepted by the pattern", result.stderr)

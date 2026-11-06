"""Keep backend discovery compatible with sibling repository test modules."""

from pathlib import Path
import tempfile
import unittest


class BackendDiscoveryTests(unittest.TestCase):
    def test_nested_backend_discovery_keeps_sibling_tests(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "test_probe_backend.py").write_text(
                "from test_backend import load_tests\n", encoding="utf-8")
            (root / "test_probe_sibling.py").write_text(
                "import unittest\n"
                "class DiscoverySentinel(unittest.TestCase):\n"
                "    def test_found(self):\n"
                "        pass\n", encoding="utf-8")
            discovered = unittest.TestLoader().discover(str(root))

        def test_ids(suite):
            for item in suite:
                if isinstance(item, unittest.TestSuite):
                    yield from test_ids(item)
                else:
                    yield item.id()

        names = list(test_ids(discovered))
        self.assertTrue(any("test_backend_storage" in name for name in names))
        self.assertIn("test_probe_sibling.DiscoverySentinel.test_found", names)
        self.assertFalse(any("_FailedTest" in name for name in names), names)

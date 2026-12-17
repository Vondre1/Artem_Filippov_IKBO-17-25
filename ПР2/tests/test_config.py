"""Validate the configuration contract and the CLI error path."""

import subprocess
import tempfile
import unittest
from pathlib import Path

from cargo_depgraph.config import DEFAULT_URL, ROOT, load_config
from cargo_depgraph.errors import ConfigError

BASE = "[dependency_graph]\npackage_name = quote\npackage_version = 1.0.40\n"


class ConfigTests(unittest.TestCase):
    """Cover both operating modes and invalid INI input."""

    def setUp(self):
        """Allocate one temporary INI file per test."""
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "config.ini"

    def read(self, contents):
        """Write and load an INI sample."""
        self.path.write_text(contents, encoding="utf-8")
        return load_config(self.path)

    def rejected(self, contents, field):
        """Check that the error identifies the invalid setting."""
        with self.assertRaisesRegex(ConfigError, field):
            self.read(contents)

    def test_defaults(self):
        """Provide defaults for absent options."""
        config = self.read(BASE)
        self.assertEqual(config.repository_url, DEFAULT_URL)
        self.assertEqual(config.output_file, "graph.png")
        self.assertFalse(config.test_mode)
        self.assertFalse(config.ascii_tree)

    def test_test_fixture(self):
        """Interpret paths from the project directory."""
        config = load_config(Path("configs/linear.ini"))
        self.assertEqual(config.package_name, "A")
        self.assertTrue(config.test_mode)

    def test_explicit_values(self):
        """Accept mixed-case booleans and sparse URLs."""
        config = self.read(
            BASE + "repository_url=sparse+https://example.test/index\n"
            "test_mode=FaLsE\nascii_tree=TrUE\noutput_file=diagram.png\n"
        )
        self.assertTrue(config.ascii_tree)
        self.assertEqual(config.repository_url, "https://example.test/index")
        self.assertEqual(config.output_file, "diagram.png")

    def test_package_name(self):
        """Reject absent, empty, and invalid names."""
        for name in ("", "quote/extra", "пакет"):
            with self.subTest(name=name):
                self.rejected(BASE.replace("quote", name), "package_name")
        self.rejected(
            BASE.replace("package_name = quote\n", ""), "package_name",
        )

    def test_package_version(self):
        """Require complete versions with valid SemVer identifiers."""
        for version in ("", "1.0", "01.0.0", "1.0.0-01"):
            with self.subTest(version=version):
                self.rejected(
                    BASE.replace("1.0.40", version), "package_version",
                )

    def test_full_semver(self):
        """Accept prerelease and build metadata."""
        self.assertEqual(
            self.read(
                BASE.replace("1.0.40", "1.2.3-beta.1+02")
            ).package_version,
            "1.2.3-beta.1+02",
        )

    def test_mode_specific_values(self):
        """Validate test names and versions independently."""
        test_ini = BASE + "test_mode=true\n"
        self.rejected(test_ini, "package_name")
        self.rejected(test_ini.replace("quote", "A"), "package_version")

    def test_repository_url(self):
        """Reject unsupported schemes, absent hosts, and malformed URLs."""
        for url in ("", "ftp://example.test", "https://", "https://[broken"):
            with self.subTest(url=url):
                self.rejected(
                    BASE + f"repository_url={url}\n", "repository_url",
                )

    def test_repository_path(self):
        """Require an existing test fixture."""
        test_ini = BASE.replace("quote", "A").replace("1.0.40", "1.0.0")
        test_ini += "test_mode=true\n"
        for option in ("", "repository_url=missing.json\n"):
            with self.subTest(option=option):
                self.rejected(test_ini + option, "repository_url")

    def test_test_mode(self):
        """Accept only explicit true and false values."""
        for value in ("", "yes", "1"):
            with self.subTest(value=value):
                self.rejected(BASE + f"test_mode={value}\n", "test_mode")

    def test_output_file(self):
        """Require one safe PNG filename."""
        for name in ("", ".png", "foo.jpg", "../x.png", "a\\b.png", "a..b.png"):
            with self.subTest(name=name):
                self.rejected(BASE + f"output_file={name}\n", "output_file")

    def test_ascii_tree(self):
        """Reject empty and unsupported ASCII switches."""
        for value in ("", "off"):
            with self.subTest(value=value):
                self.rejected(BASE + f"ascii_tree={value}\n", "ascii_tree")

    def test_missing_file(self):
        """Report a missing configuration file."""
        with self.assertRaises(ConfigError):
            load_config(self.path)

    def test_invalid_ini(self):
        """Reject syntax, unknown keys, duplicate keys and extra sections."""
        for contents in (
            "package_name=quote\n",
            BASE + "test_mode\n",
            BASE + "package_name=syn\n",
            BASE + "unrecognized=true\n",
            BASE.replace("dependency_graph", "other"),
            BASE + "[DEFAULT]\n",
            BASE + "[dependency_graph]\n",
        ):
            with self.subTest(contents=contents):
                with self.assertRaises(ConfigError):
                    self.read(contents)

    def test_cli_error(self):
        """Report a configuration error via stderr and exit status."""
        result = subprocess.run(
            [ROOT / "run.sh", "--config", self.path],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertTrue(result.stderr.startswith("Ошибка конфигурации: "))
        self.assertNotIn("Traceback", result.stderr)

"""Verify JSON fixture syntax, validation, and exact resolution."""

import tempfile
import unittest
from pathlib import Path

from cargo_depgraph.config import TEST_VERSION
from cargo_depgraph.errors import RepositoryError
from cargo_depgraph.models import Dependency
from cargo_depgraph.test_repository import TestRepository


class TestRepositoryTests(unittest.TestCase):
    """Cover both valid graph data and failures to load it."""

    def repository(self, text):
        """Load a repository backed by a temporary file."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "adjacency.json"
            path.write_text(text, encoding="utf-8")
            return TestRepository(path)

    def test_exact_lookup(self):
        """Read declared dependencies from the selected root."""
        repo = self.repository('{"A":["B"],"B":[]}')
        root = repo.get_package("A", TEST_VERSION)
        self.assertEqual(root.identity.label(), "A@1.0.0")
        self.assertEqual(root.dependencies, (Dependency("B", "=1.0.0"),))

    def test_resolve_dependency(self):
        """Resolve a dependency through the shared repository API."""
        repo = self.repository('{"A":["B"],"B":[]}')
        self.assertEqual(
            repo.resolve_dependency(Dependency("B", "=1.0.0")).dependencies, ()
        )

    def test_missing_root(self):
        """Report an undefined selected package."""
        repo = self.repository('{"B":[]}')
        with self.assertRaisesRegex(RepositoryError, "A@1.0.0"):
            repo.get_package("A", TEST_VERSION)

    def test_wrong_version(self):
        """Reject a lookup at a version outside the test graph."""
        repo = self.repository('{"A":[]}')
        with self.assertRaisesRegex(RepositoryError, "A@2.0.0"):
            repo.get_package("A", "2.0.0")

    def test_duplicate_keys(self):
        """Detect duplicates before the JSON parser overwrites a key."""
        with self.assertRaisesRegex(RepositoryError, "Повтор ключа"):
            self.repository('{"A":[],"A":[]}')

    def test_unknown_neighbor(self):
        """Reject any reference to an undeclared package."""
        with self.assertRaisesRegex(RepositoryError, "отсутствует зависимость"):
            self.repository('{"A":[],"B":["C"]}')

    def test_invalid_key(self):
        """Require one uppercase Latin letter per key."""
        with self.assertRaisesRegex(RepositoryError, "имя пакета"):
            self.repository('{"ab":[]}')

    def test_invalid_neighbor(self):
        """Reject dependency entries of the wrong type or spelling."""
        for content in ('{"A":[5]}', '{"A":["a"]}'):
            with self.subTest(content=content):
                with self.assertRaisesRegex(RepositoryError, "зависимость"):
                    self.repository(content)

    def test_invalid_adjacency_shape(self):
        """Require an object containing lists of neighbors."""
        for content in ("[]", '{"A":"B"}', '{"A":null}'):
            with self.subTest(content=content):
                with self.assertRaisesRegex(RepositoryError, "ожидается"):
                    self.repository(content)

    def test_invalid_json(self):
        """Report malformed JSON without a raw decoder exception."""
        with self.assertRaises(RepositoryError):
            self.repository('{"A":')

    def test_cycle_is_valid_data(self):
        """Accept self-dependencies and cycles while loading metadata."""
        repo = self.repository('{"A":["A","B"],"B":["A"]}')
        self.assertIn(
            Dependency("A", "=1.0.0"), repo.packages["A"].dependencies
        )

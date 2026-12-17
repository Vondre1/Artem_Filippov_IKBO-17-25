"""Verify persistence and handling of unusable cache entries."""

import io
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

from cargo_depgraph.cache import CacheEntry, FileCache

URL = "https://example.test/qu/ot/quote"
ENTRY = CacheEntry(
    '{"vers":"1.0.40"}\n', '"abc"', "Thu, 01 Jan 1970 GMT",
    "2026-12-17T00:00:00+00:00",
)


class FileCacheTests(unittest.TestCase):
    """Use a new temporary directory for each cache test."""

    def setUp(self):
        """Create a file cache object with an isolated location."""
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cache = FileCache(Path(directory.name) / "cache")

    def test_cache_miss(self):
        """Return no record when the cache directory does not exist."""
        self.assertIsNone(self.cache.read(URL))

    def test_round_trip(self):
        """Keep the body, validators, and timestamp on disk."""
        self.cache.write(URL, ENTRY)
        reopened = FileCache(self.cache.directory)
        self.assertEqual(reopened.read(URL), ENTRY)

    def test_cache_keys(self):
        """Separate records from different registries and crate names."""
        self.assertNotEqual(self.cache.path(URL), self.cache.path(URL + "x"))
        self.assertNotEqual(
            self.cache.path(URL), self.cache.path(URL.replace(".test", ".org"))
        )

    def test_bad_record(self):
        """Warn and ignore invalid serialized cache metadata."""
        self.cache.write(URL, ENTRY)
        self.cache.path(URL).write_text('{"body": false}', encoding="utf-8")
        with redirect_stderr(io.StringIO()) as stderr:
            self.assertIsNone(self.cache.read(URL))
        self.assertIn("прочитать кэш", stderr.getvalue())

    def test_write_failure(self):
        """Leave the program usable if the cache cannot be created."""
        self.cache.directory.touch()
        with redirect_stderr(io.StringIO()) as stderr:
            self.cache.write(URL, ENTRY)
        self.assertIn("сохранить кэш", stderr.getvalue())

    def test_no_validators(self):
        """Send no conditional headers when the server omitted validators."""
        entry = CacheEntry(ENTRY.body, None, None, ENTRY.fetched_at)
        self.assertEqual(entry.headers(), {})

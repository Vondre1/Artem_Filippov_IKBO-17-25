"""Test Cargo Sparse Index parsing and lookup without a network."""

import io
import tempfile
import unittest
from contextlib import redirect_stderr
from http import HTTPStatus
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError

from cargo_depgraph.cache import HTTP_TIMEOUT, CacheEntry
from cargo_depgraph.cargo_repository import CargoRepository, sparse_path
from cargo_depgraph.cli import description
from cargo_depgraph.errors import RepositoryError
from cargo_depgraph.models import Dependency

BASE = "https://example.test/sparse"
FIXTURES = Path(__file__).parent / "fixtures" / "sparse_index"
QUOTE_PATH = f"{BASE}/qu/ot/quote"
ONE_REQUEST = 1
TWO_REQUESTS = 2


def fixture_response(name):
    """Return a context-managed HTTP response populated by a fixture."""
    response = MagicMock()
    opened = response.__enter__.return_value
    opened.read.return_value = (FIXTURES / f"{name}.ndjson").read_bytes()
    opened.headers = {"ETag": '"abc"', "Last-Modified": "Thu, 01 Jan 1970 GMT"}
    return response


def http_error(status):
    """Return the exception shape produced by urllib for an HTTP error."""
    return HTTPError(QUOTE_PATH, status, status.phrase, {}, None)


class SparsePathTests(unittest.TestCase):
    """Verify all sparse index path rules."""

    def test_one_letter(self):
        """Use the first tier for a single-character name."""
        self.assertEqual(sparse_path("A"), "1/a")

    def test_two_letters(self):
        """Use the second tier for two characters."""
        self.assertEqual(sparse_path("AB"), "2/ab")

    def test_three_letters(self):
        """Use the third tier and the first letter."""
        self.assertEqual(sparse_path("Syn"), "3/s/syn")

    def test_long_name(self):
        """Use the first two pairs for longer package names."""
        self.assertEqual(sparse_path("SERDE"), "se/rd/serde")

    def test_bad_name(self):
        """Keep invalid package names out of index URLs."""
        with self.assertRaises(RepositoryError):
            sparse_path("../crate")


class CargoTests(unittest.TestCase):
    """Test sparse repository requests and release selection."""

    def setUp(self):
        """Initialize a repository with isolated cache and mocked HTTP."""
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cache_dir = Path(directory.name)
        self.repo = CargoRepository(BASE, self.cache_dir)
        server = patch("cargo_depgraph.cache.urlopen")
        self.urlopen = server.start()
        self.addCleanup(server.stop)
        self.urlopen.return_value = fixture_response("quote")

    def test_exact_root(self):
        """Fetch the declared version and parse its dependencies."""
        package = self.repo.get_package("quote", "1.0.40")
        self.assertEqual(package.identity.label(), "quote@1.0.40")
        args, kwargs = self.urlopen.call_args
        self.assertEqual(args[0].full_url, QUOTE_PATH)
        self.assertEqual(kwargs["timeout"], HTTP_TIMEOUT)

    def test_missing_version(self):
        """Require the requested root version to exist exactly."""
        with self.assertRaisesRegex(RepositoryError, "quote@1.0.39"):
            self.repo.get_package("quote", "1.0.39")

    def test_yanked_root(self):
        """Allow a yanked version as an explicit root and warn."""
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            self.assertTrue(self.repo.get_package("quote", "1.0.41").yanked)
        self.assertIn("yanked", stderr.getvalue())

    def test_resolve_rename(self):
        """Resolve the actual crate rather than its alias."""
        self.urlopen.side_effect = [
            fixture_response("quote"), fixture_response("proc-macro2")
        ]
        package = self.repo.get_package("quote", "1.0.40")
        chosen = self.repo.resolve_dependency(package.dependencies[0])
        self.assertEqual(chosen.identity.label(), "proc-macro2@1.0.100")
        self.assertEqual(
            self.urlopen.call_args.args[0].full_url, f"{BASE}/pr/oc/proc-macro2"
        )

    def test_all_yanked_matches(self):
        """Reject a requirement met only by yanked releases."""
        self.urlopen.return_value = fixture_response("proc-macro2")
        with self.assertRaisesRegex(RepositoryError, "нет подходящей версии"):
            self.repo.resolve_dependency(Dependency("proc-macro2", "=1.0.108"))

    def test_invalid_requirement(self):
        """Report a malformed included requirement without making a request."""
        with self.assertRaises(RepositoryError):
            self.repo.resolve_dependency(Dependency("quote", "1 || 2"))
        self.urlopen.assert_not_called()

    def test_filters(self):
        """Include normal and build dependencies and explain exclusions."""
        package = self.repo.get_package("quote", "1.0.40")
        self.assertEqual(
            [description(dep) for dep in package.dependencies],
            [
                "pm (proc-macro2) ^1.0.80 kind=normal included",
                "helper ~0.2 kind=build included",
                "trybuild ^1 kind=dev excluded (dev)",
                "extra * kind=normal excluded (optional)",
                "platform 1.* kind=normal excluded (target=cfg(windows))",
            ],
        )

    def test_foreign_registry(self):
        """Reject an included dependency from an alternative registry."""
        dep = Dependency("quote", "*", registry="https://other.example/")
        with self.assertRaisesRegex(RepositoryError, "сторонний registry"):
            description(dep)
        with self.assertRaisesRegex(RepositoryError, "сторонний registry"):
            self.repo.resolve_dependency(dep)
        self.urlopen.assert_not_called()

    def test_broken_ndjson(self):
        """Identify the malformed record and preserve a clean cache."""
        self.urlopen.return_value = fixture_response("broken")
        with self.assertRaisesRegex(RepositoryError, "NDJSON, строка 2"):
            self.repo.get_package("broken", "1.0.0")
        self.assertEqual(list(self.cache_dir.iterdir()), [])

    def test_invalid_utf8(self):
        """Reject an undecodable response."""
        response = self.urlopen.return_value.__enter__.return_value
        response.read.return_value = b"\xff"
        with self.assertRaisesRegex(RepositoryError, "UTF-8"):
            self.repo.get_package("quote", "1.0.40")

    def test_http_not_found(self):
        """Treat HTTP 404 as a missing crate without retrying."""
        self.urlopen.side_effect = http_error(HTTPStatus.NOT_FOUND)
        with self.assertRaisesRegex(RepositoryError, "Пакет не найден"):
            self.repo.get_package("quote", "1.0.40")
        self.assertEqual(self.urlopen.call_count, ONE_REQUEST)

    def test_http_rate_limit(self):
        """Report HTTP 429 when there is no fallback."""
        self.urlopen.side_effect = http_error(HTTPStatus.TOO_MANY_REQUESTS)
        with self.assertRaisesRegex(RepositoryError, "HTTP 429"):
            self.repo.get_package("quote", "1.0.40")

    def test_http_server_error(self):
        """Report server failures without an available cache entry."""
        self.urlopen.side_effect = http_error(HTTPStatus.BAD_GATEWAY)
        with self.assertRaisesRegex(RepositoryError, "HTTP 502"):
            self.repo.get_package("quote", "1.0.40")

    def test_retry(self):
        """Retry one connection break and accept a subsequent response."""
        self.urlopen.side_effect = [
            URLError("reset"), fixture_response("quote")
        ]
        self.repo.get_package("quote", "1.0.40")
        self.assertEqual(self.urlopen.call_count, TWO_REQUESTS)

    def test_offline_without_cache(self):
        """Stop after the second failed connection."""
        self.urlopen.side_effect = URLError("offline")
        with self.assertRaisesRegex(RepositoryError, "offline"):
            self.repo.get_package("quote", "1.0.40")
        self.assertEqual(self.urlopen.call_count, TWO_REQUESTS)

    def test_memory_cache(self):
        """Reuse parsed index data across exact lookups."""
        for _ in range(TWO_REQUESTS):
            self.repo.get_package("quote", "1.0.40")
        self.assertEqual(self.urlopen.call_count, ONE_REQUEST)

    def cache_quote(self):
        """Seed a response for a separate repository instance."""
        self.repo.get_package("quote", "1.0.40")
        self.repo = CargoRepository(BASE, self.cache_dir)
        self.urlopen.reset_mock()

    def test_conditional_cache(self):
        """Send HTTP validators and reuse the stored body on 304."""
        self.cache_quote()
        self.urlopen.side_effect = http_error(HTTPStatus.NOT_MODIFIED)
        self.repo.get_package("quote", "1.0.40")
        headers = self.urlopen.call_args.args[0].headers
        self.assertEqual(headers["If-none-match"], '"abc"')
        self.assertIn("If-modified-since", headers)

    def test_offline_cache(self):
        """Reuse cached data after two connection failures and warn."""
        self.cache_quote()
        self.urlopen.side_effect = URLError("offline")
        stderr = io.StringIO()
        with redirect_stderr(stderr):
            self.repo.get_package("quote", "1.0.40")
        self.assertIn("используется кэш", stderr.getvalue())
        self.assertEqual(self.urlopen.call_count, TWO_REQUESTS)

    def test_server_error_cache(self):
        """Fall back to verified cached content on a server error."""
        self.cache_quote()
        self.urlopen.side_effect = http_error(HTTPStatus.BAD_GATEWAY)
        with redirect_stderr(io.StringIO()) as stderr:
            self.repo.get_package("quote", "1.0.40")
        self.assertIn("HTTP 502", stderr.getvalue())

    def test_cache_update(self):
        """Refresh HTTP metadata when the index returns a new response."""
        self.cache_quote()
        entry = self.repo.cache.read(QUOTE_PATH)
        self.repo.cache.write(
            QUOTE_PATH,
            CacheEntry(entry.body, '"old"', None, entry.fetched_at),
        )
        self.repo.get_package("quote", "1.0.40")
        self.assertEqual(self.repo.cache.read(QUOTE_PATH).etag, '"abc"')

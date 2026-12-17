"""Persist sparse-index responses and perform conditional HTTP requests."""

import hashlib
import json
from contextlib import suppress
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from http import HTTPStatus
from http.client import HTTPException
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .repository import warn

HTTP_TIMEOUT = 15
TRANSPORT_ERRORS = (URLError, OSError, HTTPException)


@dataclass(frozen=True)
class CacheEntry:
    """Store an NDJSON response and its HTTP metadata."""

    body: str
    etag: str | None
    last_modified: str | None
    fetched_at: str

    def headers(self) -> dict[str, str]:
        """Return the available HTTP cache validators."""
        headers = {}
        if self.etag:
            headers["If-None-Match"] = self.etag
        if self.last_modified:
            headers["If-Modified-Since"] = self.last_modified
        return headers


class FileCache:
    """Store one independently replaceable cache record per sparse URL."""

    def __init__(self, directory: Path):
        """Use a cache directory, creating it only on a write."""
        self.directory = directory

    def path(self, url: str) -> Path:
        """Hash the base URL and crate path into a stable filename."""
        key = hashlib.sha256(url.encode("utf-8")).hexdigest()
        return self.directory / f"{key}.json"

    def read(self, url: str) -> CacheEntry | None:
        """Load a valid cache record or treat it as a cache miss."""
        try:
            values = json.loads(self.path(url).read_text(encoding="utf-8"))
            entry = CacheEntry(**values)
            if not isinstance(entry.body, str):
                raise ValueError("body")
            if not isinstance(entry.fetched_at, str):
                raise ValueError("fetched_at")
            for value in (entry.etag, entry.last_modified):
                if value is not None and not isinstance(value, str):
                    raise ValueError("HTTP validator")
            return entry
        except FileNotFoundError:
            return None
        except (OSError, ValueError, TypeError) as error:
            warn(f"не удалось прочитать кэш {url}: {error}")
            return None

    def write(self, url: str, entry: CacheEntry) -> None:
        """Replace an entry atomically and tolerate storage failures."""
        temporary = None
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self.directory, delete=False
            ) as output:
                temporary = Path(output.name)
                json.dump(asdict(entry), output, ensure_ascii=False)
            temporary.replace(self.path(url))
        except OSError as error:
            warn(f"не удалось сохранить кэш {url}: {error}")
        finally:
            if temporary is not None:
                with suppress(OSError):
                    temporary.unlink(missing_ok=True)


def fetch_once(url: str, cached: CacheEntry | None) -> CacheEntry:
    """Fetch one response or reuse a cache entry on HTTP 304."""
    headers = cached.headers() if cached else {}
    request = Request(url, headers=headers)
    try:
        with urlopen(request, timeout=HTTP_TIMEOUT) as response:
            return CacheEntry(
                response.read().decode("utf-8"),
                response.headers.get("ETag"),
                response.headers.get("Last-Modified"),
                datetime.now(timezone.utc).isoformat(),
            )
    except HTTPError as error:
        if error.code == HTTPStatus.NOT_MODIFIED and cached is not None:
            error.close()
            return cached
        raise


def fetch(url: str, cached: CacheEntry | None) -> CacheEntry:
    """Try once more after a connection or response transport error."""
    try:
        return fetch_once(url, cached)
    except HTTPError:
        raise
    except TRANSPORT_ERRORS:
        return fetch_once(url, cached)

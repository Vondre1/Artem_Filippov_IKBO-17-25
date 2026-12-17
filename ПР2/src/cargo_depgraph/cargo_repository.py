"""Resolve packages using the Cargo Sparse Index protocol."""

import json
import re
from dataclasses import dataclass
from http import HTTPStatus
from pathlib import Path
from urllib.error import HTTPError

from .cache import TRANSPORT_ERRORS, CacheEntry, FileCache, fetch
from .errors import RepositoryError
from .models import BUILD, DEV, NORMAL, Dependency, Package, PackageId
from .repository import Repository, warn
from .semver import Requirement, Version

CRATE_NAME = re.compile(r"[A-Za-z0-9_-]+")
SHORT_PREFIXES = {1: "1", 2: "2"}
THREE_LETTERS = 3


def sparse_path(name: str) -> str:
    """Compute a lowercase sparse-index path from a validated crate name."""
    if not CRATE_NAME.fullmatch(name):
        raise RepositoryError(f"Недопустимое имя пакета: {name!r}")
    lower = name.lower()
    length = len(lower)
    if length in SHORT_PREFIXES:
        return f"{SHORT_PREFIXES[length]}/{lower}"
    if length == THREE_LETTERS:
        return f"3/{lower[0]}/{lower}"
    return f"{lower[:2]}/{lower[2:4]}/{lower}"


def crate_name(value: object) -> str:
    """Validate a crate name read from index metadata."""
    if not isinstance(value, str) or not CRATE_NAME.fullmatch(value):
        raise ValueError(f"недопустимое имя: {value!r}")
    return value


def parse_dependency(data: dict) -> Dependency:
    """Validate fields used for filtering, display, and resolution."""
    name = crate_name(data["name"])
    requirement = data["req"]
    kind = data.get("kind")
    optional = data.get("optional", False)
    target = data.get("target")
    package = data.get("package")
    registry = data.get("registry")
    if kind not in (None, NORMAL, BUILD, DEV):
        raise ValueError(f"{name}: неизвестный kind {kind!r}")
    if not isinstance(optional, bool) or not isinstance(requirement, str):
        raise ValueError(f"{name}: недопустимый optional или req")
    for value in (target, registry):
        if value is not None and not isinstance(value, str):
            raise ValueError(f"{name}: недопустимый target или registry")
    if package is not None:
        package = crate_name(package)
    return Dependency(
        name, requirement, kind or NORMAL, optional, target, package, registry
    )


@dataclass(frozen=True)
class Release:
    """Pair a package with its parsed version for precedence comparisons."""

    package: Package
    version: Version


def parse_release(line: str, name: str) -> Release:
    """Parse one release and verify that it belongs to the requested crate."""
    record = json.loads(line)
    identity = PackageId(crate_name(record["name"]), record["vers"])
    if identity.name.lower() != name.lower():
        raise ValueError(f"ожидался пакет {name}, получен {identity.name}")
    version = Version.parse(identity.version)
    yanked = record.get("yanked", False)
    dependencies = record["deps"]
    if not isinstance(yanked, bool) or not isinstance(dependencies, list):
        raise ValueError("недопустимый yanked или deps")
    parsed = tuple(map(parse_dependency, dependencies))
    package = Package(identity, parsed, yanked)
    return Release(package, version)


def parse_index(body: str, name: str) -> dict[str, Release]:
    """Parse NDJSON, identifying malformed and duplicate records."""
    releases = {}
    for number, line in enumerate(body.splitlines(), start=1):
        try:
            release = parse_release(line, name)
            text = release.version.text
            if text in releases:
                raise ValueError(f"повтор версии {text}")
            releases[text] = release
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            raise RepositoryError(
                f"{name}: повреждённый NDJSON, строка {number}: {error}"
            ) from error
    if not releases:
        raise RepositoryError(f"{name}: пустой NDJSON")
    return releases


class CargoRepository(Repository):
    """Read index releases over HTTP and cache them per crate."""

    def __init__(self, base_url: str, cache_dir: Path):
        """Use a sparse index URL and a local cache directory."""
        self.base_url = base_url.rstrip("/")
        self.cache = FileCache(cache_dir)
        self.releases: dict[str, dict[str, Release]] = {}

    def fetch_entry(self, url: str, cached: CacheEntry | None) -> CacheEntry:
        """Report HTTP failures or fall back on previously cached data."""
        try:
            return fetch(url, cached)
        except HTTPError as error:
            code = error.code
            error.close()
            if code == HTTPStatus.NOT_FOUND:
                message = f"Пакет не найден: {url} (HTTP 404)"
                raise RepositoryError(message) from error
            transient = code >= HTTPStatus.INTERNAL_SERVER_ERROR
            if code != HTTPStatus.TOO_MANY_REQUESTS and not transient:
                raise RepositoryError(f"{url}: HTTP {code}") from error
            message = f"HTTP {code}"
        except TRANSPORT_ERRORS as error:
            message = str(error)
        except UnicodeError as error:
            message = f"{url}: NDJSON должен быть UTF-8"
            raise RepositoryError(message) from error
        if cached is None:
            raise RepositoryError(f"{url}: ошибка получения индекса: {message}")
        warn(f"{url}: {message}, используется кэш")
        return cached

    def versions(self, name: str) -> dict[str, Release]:
        """Load a crate's release records at most once per process."""
        key = name.lower()
        if key not in self.releases:
            url = f"{self.base_url}/{sparse_path(name)}"
            cached = self.cache.read(url)
            entry = self.fetch_entry(url, cached)
            releases = parse_index(entry.body, name)
            if entry is not cached:
                self.cache.write(url, entry)
            self.releases[key] = releases
        return self.releases[key]

    def get_package(self, name: str, version: str) -> Package:
        """Get the exact root release, warning when it has been yanked."""
        release = self.versions(name).get(version)
        if release is None:
            raise RepositoryError(f"Версия не найдена: {name}@{version}")
        package = release.package
        if package.yanked:
            warn(f"{package.identity.label()}: версия отозвана (yanked)")
        return package

    def resolve_dependency(self, dep: Dependency) -> Package:
        """Resolve the greatest compatible release that is not yanked."""
        dep.check_registry()
        requirement = Requirement.parse(dep.requirement)
        versions = self.versions(dep.crate_name).values()
        matches = (
            item for item in versions
            if not item.package.yanked and requirement.matches(item.version)
        )
        best = max(matches, key=precedence, default=None)
        if best is None:
            raise RepositoryError(
                f"{dep.crate_name}: нет подходящей версии для {dep.requirement}"
            )
        return best.package


def precedence(release: Release) -> tuple:
    """Return a release's SemVer ordering key."""
    return release.version.precedence

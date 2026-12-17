"""Load a small JSON adjacency map for offline graph experiments."""

import json
import re
from pathlib import Path

from .config import TEST_VERSION
from .errors import RepositoryError
from .models import Dependency, Package, PackageId
from .repository import Repository

TEST_NAME = re.compile(r"[A-Z]")


def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """Reject duplicate keys before a JSON object becomes a dictionary."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise RepositoryError(f"Повтор ключа в тестовом репозитории: {key}")
        result[key] = value
    return result


def read_adjacency(path: Path) -> dict[str, list[str]]:
    """Read and validate a JSON adjacency map."""
    try:
        text = path.read_text(encoding="utf-8")
        data = json.loads(text, object_pairs_hook=unique_object)
    except (OSError, ValueError, RecursionError) as error:
        raise RepositoryError(f"{path}: {error}") from error
    if not isinstance(data, dict):
        raise RepositoryError(f"{path}: ожидается JSON-объект")
    for name, neighbors in data.items():
        if TEST_NAME.fullmatch(name) is None:
            raise RepositoryError(f"{path}: недопустимое имя пакета: {name!r}")
        if not isinstance(neighbors, list):
            raise RepositoryError(f"{path}: {name}: ожидается список соседей")
        for neighbor in neighbors:
            validate_neighbor(path, data, neighbor)
    return data


def validate_neighbor(path: Path, data: dict, neighbor: object) -> None:
    """Check that the reference names a package defined in the map."""
    if not isinstance(neighbor, str) or TEST_NAME.fullmatch(neighbor) is None:
        raise RepositoryError(f"{path}: недопустимая зависимость: {neighbor!r}")
    if neighbor not in data:
        raise RepositoryError(f"{path}: отсутствует зависимость {neighbor}")


class TestRepository(Repository):
    """Expose the JSON graph through the regular repository interface."""

    def __init__(self, path: Path):
        """Read the entire map once and build its versioned packages."""
        adjacency = read_adjacency(path)
        self.packages = {}
        for name, neighbors in adjacency.items():
            identity = PackageId(name, TEST_VERSION)
            deps = tuple(
                Dependency(item, f"={TEST_VERSION}") for item in neighbors
            )
            self.packages[name] = Package(identity, deps)

    def get_package(self, name: str, version: str) -> Package:
        """Return the requested test package at its only version."""
        if name not in self.packages or version != TEST_VERSION:
            raise RepositoryError(f"Тестовый пакет не найден: {name}@{version}")
        return self.packages[name]

    def resolve_dependency(self, dep: Dependency) -> Package:
        """Look up a dependency at the shared test version."""
        return self.get_package(dep.crate_name, TEST_VERSION)

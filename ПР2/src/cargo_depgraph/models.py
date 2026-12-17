"""Represent versioned packages and declared dependencies."""

from dataclasses import dataclass

from .errors import RepositoryError

NORMAL = "normal"
BUILD = "build"
DEV = "dev"


@dataclass(frozen=True)
class PackageId:
    """Identify a vertex by crate name and exact version."""

    name: str
    version: str

    def label(self, test_mode: bool = False) -> str:
        """Format the identity for the selected repository mode."""
        return self.name if test_mode else f"{self.name}@{self.version}"


@dataclass(frozen=True)
class Dependency:
    """Track a declared dependency and its metadata for filtering."""

    name: str
    requirement: str
    kind: str = NORMAL
    optional: bool = False
    target: str | None = None
    package: str | None = None
    registry: str | None = None

    @property
    def crate_name(self) -> str:
        """Return the index name, accounting for an alias."""
        return self.package if self.package is not None else self.name

    def exclusion(self) -> str | None:
        """Give the first applicable reason to omit the dependency."""
        if self.kind == DEV:
            return "dev"
        if self.optional:
            return "optional"
        if self.target is not None:
            return f"target={self.target}"
        return None

    def check_registry(self) -> None:
        """Reject an included dependency from an external registry."""
        if self.registry is not None:
            raise RepositoryError(
                f"{self.crate_name}: сторонний registry {self.registry!r}"
            )


@dataclass(frozen=True)
class Package:
    """Represent a release and all of its declared dependencies."""

    identity: PackageId
    dependencies: tuple[Dependency, ...]
    yanked: bool = False

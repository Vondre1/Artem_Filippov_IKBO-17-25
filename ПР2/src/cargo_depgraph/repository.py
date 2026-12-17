"""Define the repository API used by graph traversal."""

import sys
from abc import ABC, abstractmethod

from .models import Dependency, Package


def warn(message: str) -> None:
    """Report recoverable conditions to the caller's stderr."""
    print(f"Предупреждение: {message}", file=sys.stderr)


class Repository(ABC):
    """Expose exact lookups and dependency resolution."""

    @abstractmethod
    def get_package(self, name: str, version: str) -> Package:
        """Get the specified release by its exact version."""

    @abstractmethod
    def resolve_dependency(self, dep: Dependency) -> Package:
        """Choose the release for an included dependency."""

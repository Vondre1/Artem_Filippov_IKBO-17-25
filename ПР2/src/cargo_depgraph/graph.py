"""Build the reachable dependency graph using recursive DFS."""

from dataclasses import dataclass
from enum import Enum, auto

from .errors import GraphError
from .models import Dependency, Package, PackageId
from .repository import Repository

Edge = tuple[PackageId, PackageId]
Cycle = tuple[PackageId, ...]


class Color(Enum):
    """Describe the progress of a DFS visit."""

    WHITE = auto()
    GRAY = auto()
    BLACK = auto()


@dataclass(frozen=True)
class Graph:
    """Store the root, ordered adjacency, DFS cycles, and postorder."""

    root: PackageId
    adjacency: dict[PackageId, tuple[PackageId, ...]]
    cycles: tuple[Cycle, ...]
    postorder: tuple[PackageId, ...]

    def edges(self) -> tuple[Edge, ...]:
        """Enumerate directed edges in DFS discovery order by source."""
        return tuple(
            (source, target)
            for source, neighbors in self.adjacency.items()
            for target in neighbors
        )


def dependency_key(dep: Dependency) -> tuple[str, ...]:
    """Order dependency declarations deterministically before traversal."""
    return dep.crate_name, dep.name, dep.kind, dep.requirement


class Traversal:
    """Accumulate graph data and track the active depth-first path."""

    def __init__(self, repository: Repository):
        """Set up per-traversal state."""
        self.repository = repository
        self.stack: list[PackageId] = []
        self.colors: dict[PackageId, Color] = {}
        self.adjacency: dict[PackageId, tuple[PackageId, ...]] = {}
        self.cycles: list[Cycle] = []
        self.postorder: list[PackageId] = []

    def children(self, package: Package) -> dict[PackageId, Package]:
        """Resolve sorted, included dependencies and coalesce repeated edges."""
        children = {}
        for dep in sorted(package.dependencies, key=dependency_key):
            if dep.exclusion() is None:
                child = self.repository.resolve_dependency(dep)
                children[child.identity] = child
        return children

    def visit(self, package: Package) -> None:
        """Visit white neighbors and record back edges to gray neighbors."""
        vertex = package.identity
        self.colors[vertex] = Color.GRAY
        self.stack.append(vertex)
        children = self.children(package)
        self.adjacency[vertex] = tuple(children)
        for neighbor, child in children.items():
            color = self.colors.get(neighbor, Color.WHITE)
            if color == Color.GRAY:
                start = self.stack.index(neighbor)
                self.cycles.append((*self.stack[start:], neighbor))
            elif color == Color.WHITE:
                self.visit(child)
        self.stack.pop()
        self.colors[vertex] = Color.BLACK
        self.postorder.append(vertex)


def build_graph(repository: Repository, name: str, version: str) -> Graph:
    """Build the reachable subgraph from the requested exact root."""
    traversal = Traversal(repository)
    try:
        root = repository.get_package(name, version)
        traversal.visit(root)
    except RecursionError as error:
        raise GraphError("Глубина графа превышает предел рекурсии.") from error
    return Graph(
        root.identity,
        traversal.adjacency,
        tuple(traversal.cycles),
        tuple(traversal.postorder),
    )


def format_cycles(cycles: tuple[Cycle, ...], test_mode: bool) -> str:
    """Format the paths of the back edges found during traversal."""
    return "\n".join(
        " -> ".join(vertex.label(test_mode) for vertex in cycle)
        for cycle in cycles
    )

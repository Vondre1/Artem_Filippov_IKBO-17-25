"""Obtain a dependency-first loading order from DFS postorder."""

from .graph import Graph
from .models import PackageId


def loading_order(graph: Graph) -> tuple[PackageId, ...] | None:
    """Return postorder directly for a DAG, or None when cycles exist."""
    return None if graph.cycles else graph.postorder

"""Format the reachable graph as an ASCII dependency tree."""

from .errors import GraphError
from .graph import Graph
from .models import PackageId


class TreeFormatter:
    """Track active paths and expanded nodes while printing the graph."""

    def __init__(self, graph: Graph, test_mode: bool):
        """Initialize tree traversal at the root."""
        self.graph = graph
        self.test_mode = test_mode
        self.lines: list[str] = []
        self.active_path: set[PackageId] = set()
        self.expanded: set[PackageId] = set()

    def visit(
        self, vertex: PackageId, prefix: str = "", branch: str = ""
    ) -> None:
        """Print one node and recurse only on its first appearance."""
        line = prefix + branch + vertex.label(self.test_mode)
        if vertex in self.active_path:
            self.lines.append(f"{line} [cycle]")
            return
        if vertex in self.expanded:
            self.lines.append(f"{line} [already shown]")
            return
        self.lines.append(line)
        self.active_path.add(vertex)
        self.expanded.add(vertex)
        match branch:
            case "|-- ":
                prefix += "|   "
            case "`-- ":
                prefix += "    "
        children = self.graph.adjacency[vertex]
        for index, child in enumerate(children, start=1):
            connector = "`-- " if index == len(children) else "|-- "
            self.visit(child, prefix, connector)
        self.active_path.remove(vertex)


def ascii_tree(graph: Graph, test_mode: bool = False) -> str:
    """Return a tree with cycle and shared dependency annotations."""
    formatter = TreeFormatter(graph, test_mode)
    try:
        formatter.visit(graph.root)
    except RecursionError as error:
        message = "Глубина ASCII-дерева превышает предел рекурсии."
        raise GraphError(message) from error
    return "\n".join(formatter.lines)

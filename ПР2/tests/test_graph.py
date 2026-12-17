"""Exercise DFS traversal and versioned graph identities."""

import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from cargo_depgraph.errors import GraphError
from cargo_depgraph.graph import Traversal, build_graph, format_cycles
from cargo_depgraph.models import Dependency, Package, PackageId
from cargo_depgraph.repository import Repository
from cargo_depgraph.test_repository import TestRepository

FIXTURES = Path(__file__).parent / "fixtures" / "repositories"
TEST_VERSION = "1.0.0"


def load_fixture(name):
    """Build a graph from a named JSON fixture."""
    repo = TestRepository(FIXTURES / f"{name}.json")
    return build_graph(repo, "A", TEST_VERSION)


def edge_names(graph):
    """Convert test graph edges to their package-name pairs."""
    return [(source.name, target.name) for source, target in graph.edges()]


class GraphTests(unittest.TestCase):
    """Cover reachability, deterministic ordering, and cycle detection."""

    def test_linear(self):
        """Preserve the linear dependency chain."""
        graph = load_fixture("linear")
        self.assertEqual(edge_names(graph), [("A", "B"), ("B", "C")])
        self.assertEqual(graph.cycles, ())

    def test_diamond(self):
        """Store both incoming edges of a shared vertex without a cycle."""
        graph = load_fixture("diamond")
        self.assertEqual(
            edge_names(graph), [("A", "B"), ("A", "C"), ("B", "D"), ("C", "D")]
        )
        self.assertEqual(graph.cycles, ())
        self.assertEqual([item.name for item in graph.adjacency], list("ABDC"))

    def test_cycle(self):
        """Preserve the back edge and store the complete cycle path."""
        graph = load_fixture("cycle")
        self.assertIn(("C", "A"), edge_names(graph))
        self.assertEqual(format_cycles(graph.cycles, True), "A -> B -> C -> A")

    def test_self_cycle(self):
        """Preserve a self-loop as both an edge and a cycle."""
        graph = load_fixture("self_cycle")
        self.assertEqual(edge_names(graph), [("A", "A")])
        self.assertEqual(format_cycles(graph.cycles, True), "A -> A")

    def test_disconnected(self):
        """Visit only the component reachable from the selected package."""
        graph = load_fixture("disconnected")
        self.assertEqual(edge_names(graph), [("A", "B")])
        self.assertEqual([item.name for item in graph.adjacency], ["A", "B"])

    def test_multiple_versions(self):
        """Keep two resolved versions of the same crate as separate nodes."""
        repo = Mock(spec=Repository)
        first = Package(PackageId("shared", "1.0.0"), ())
        second = Package(PackageId("shared", "2.0.0"), ())
        root = Package(
            PackageId("root", "1.0.0"),
            (Dependency("shared", "=2.0.0"), Dependency("shared", "=1.0.0")),
        )
        repo.get_package.return_value = root
        repo.resolve_dependency.side_effect = [first, second]
        graph = build_graph(repo, "root", "1.0.0")
        self.assertEqual(
            graph.adjacency[root.identity], (first.identity, second.identity)
        )
        self.assertEqual(
            repo.resolve_dependency.call_args_list[0].args[0].requirement,
            "=1.0.0",
        )

    def test_duplicate_edges(self):
        """Store one edge when multiple declarations resolve to one release."""
        repo = Mock(spec=Repository)
        root = Package(
            PackageId("A", TEST_VERSION),
            (Dependency("B", "*"), Dependency("B", "^1", kind="build")),
        )
        child = Package(PackageId("B", TEST_VERSION), ())
        repo.get_package.return_value = root
        repo.resolve_dependency.return_value = child
        self.assertEqual(
            edge_names(build_graph(repo, "A", TEST_VERSION)), [("A", "B")]
        )

    def test_filter_before_lookup(self):
        """Skip optional, dev, and platform-specific dependencies."""
        repo = Mock(spec=Repository)
        repo.get_package.return_value = Package(
            PackageId("A", TEST_VERSION),
            (
                Dependency("B", "*", kind="dev"),
                Dependency("C", "*", optional=True),
                Dependency("D", "*", target="cfg(windows)"),
            ),
        )
        graph = build_graph(repo, "A", TEST_VERSION)
        self.assertEqual(graph.edges(), ())
        repo.resolve_dependency.assert_not_called()

    def test_recursion_error(self):
        """Turn an exhausted recursion depth into a user-readable error."""
        with patch.object(Traversal, "visit", side_effect=RecursionError):
            with self.assertRaisesRegex(GraphError, "предел рекурсии"):
                load_fixture("linear")

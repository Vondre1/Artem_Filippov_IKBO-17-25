"""Check loading order on reachable acyclic and cyclic subgraphs."""

import unittest

from cargo_depgraph.order import loading_order

from test_graph import load_fixture


class LoadingOrderTests(unittest.TestCase):
    """Cover dependency-first ordering and cycle behavior."""

    def test_linear_postorder(self):
        """Keep the original postorder with the root last."""
        order = loading_order(load_fixture("linear"))
        self.assertEqual([item.name for item in order], list("CBA"))

    def test_diamond_postorder(self):
        """List a shared dependency once in deterministic order."""
        order = loading_order(load_fixture("diamond"))
        self.assertEqual([item.name for item in order], list("DBCA"))

    def test_every_edge(self):
        """Require target before source for every edge of each DAG."""
        for case in ("linear", "diamond", "disconnected"):
            with self.subTest(case=case):
                graph = load_fixture(case)
                order = loading_order(graph)
                self.assertEqual(len(order), len(graph.adjacency))
                positions = {item: index for index, item in enumerate(order)}
                for source, target in graph.edges():
                    self.assertLess(positions[target], positions[source])

    def test_disconnected_postorder(self):
        """Exclude all unreachable components from the loading order."""
        order = loading_order(load_fixture("disconnected"))
        self.assertEqual([item.name for item in order], list("BA"))

    def test_cycle(self):
        """Do not return an order for a graph with a cycle."""
        self.assertIsNone(loading_order(load_fixture("cycle")))

    def test_self_cycle(self):
        """Treat a self-loop as an obstruction to topological order."""
        self.assertIsNone(loading_order(load_fixture("self_cycle")))

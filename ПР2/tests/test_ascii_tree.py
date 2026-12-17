"""Verify ASCII branches and shared or cyclic dependency markers."""

import unittest
from unittest.mock import patch

from cargo_depgraph.ascii_tree import TreeFormatter, ascii_tree
from cargo_depgraph.errors import GraphError

from test_graph import load_fixture


class AsciiTreeTests(unittest.TestCase):
    """Cover normal indentation and graph-to-tree edge cases."""

    def test_linear(self):
        """Indent children reached through consecutive last branches."""
        text = ascii_tree(load_fixture("linear"), test_mode=True)
        self.assertEqual(text, "A\n`-- B\n    `-- C")
        self.assertTrue(text.isascii())

    def test_diamond(self):
        """Show branch continuations and mark a previously expanded vertex."""
        text = ascii_tree(load_fixture("diamond"), test_mode=True)
        self.assertEqual(
            text, "A\n|-- B\n|   `-- D\n`-- C\n    `-- D [already shown]"
        )

    def test_cycle(self):
        """Prefer the active-path marker when a node is also expanded."""
        text = ascii_tree(load_fixture("cycle"), test_mode=True)
        self.assertTrue(text.endswith("`-- A [cycle]"))
        self.assertNotIn("[already shown]", text)

    def test_self_cycle(self):
        """Stop after displaying the root's back edge to itself."""
        text = ascii_tree(load_fixture("self_cycle"), test_mode=True)
        self.assertEqual(text, "A\n`-- A [cycle]")

    def test_version_labels(self):
        """Show real package labels with their full versions."""
        text = ascii_tree(load_fixture("disconnected"))
        self.assertEqual(text, "A@1.0.0\n`-- B@1.0.0")

    def test_recursion_error(self):
        """Report recursion overflow without exposing a traceback."""
        with patch.object(TreeFormatter, "visit", side_effect=RecursionError):
            with self.assertRaisesRegex(GraphError, "предел рекурсии"):
                ascii_tree(load_fixture("linear"))

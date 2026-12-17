"""Check D2 markup, PNG rendering failures, and final CLI behavior."""

import io
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from cargo_depgraph.cli import main
from cargo_depgraph.d2_export import d2_text, render_png, write_d2
from cargo_depgraph.errors import GraphError
from cargo_depgraph.graph import Graph
from cargo_depgraph.models import PackageId

from test_graph import FIXTURES, load_fixture

FAILURE = 1
CYCLE_STYLE = 'style.stroke: "#DC2626"; style.stroke-dash: 5'


class D2SourceTests(unittest.TestCase):
    """Cover exported node declarations, labels, and back-edge styles."""

    def test_isolated_root(self):
        """Declare the root even when it has no edges."""
        root = PackageId("A", "1.0.0")
        graph = Graph(root, {root: ()}, (), (root,))
        text = d2_text(graph, test_mode=True)
        self.assertIn('n0: "A"\n', text)
        self.assertNotIn("->", text)

    def test_direction_and_root_style(self):
        """Set left-to-right layout and highlight only the root."""
        text = d2_text(load_fixture("linear"), test_mode=True)
        self.assertTrue(text.startswith("direction: right\n"))
        self.assertIn('n0.style.fill: "#DBEAFE"', text)
        self.assertIn('n0.style.stroke: "#2563EB"', text)
        self.assertNotIn("n1.style", text)

    def test_full_labels(self):
        """Include versions when rendering in real index mode."""
        text = d2_text(load_fixture("linear"))
        self.assertIn('n0: "A@1.0.0"\n', text)
        self.assertIn('n2: "C@1.0.0"\n', text)

    def test_back_edge(self):
        """Style the closing edge without changing forward edges."""
        text = d2_text(load_fixture("cycle"), test_mode=True)
        self.assertIn(f"n2 -> n0: {{{CYCLE_STYLE}}}", text)
        self.assertIn("n0 -> n1\n", text)

    def test_self_loop_style(self):
        """Draw a self-cycle with the same red dashed stroke."""
        text = d2_text(load_fixture("self_cycle"), test_mode=True)
        self.assertIn(f"n0 -> n0: {{{CYCLE_STYLE}}}", text)


class RenderingTests(unittest.TestCase):
    """Verify renderer integration without invoking d2."""

    def setUp(self):
        """Save real D2 source below a temporary output directory."""
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "output" / "graph.d2"
        self.png = self.path.with_suffix(".png")
        write_d2(load_fixture("linear"), self.path, test_mode=True)

    def test_source_on_disk(self):
        """Write the generated source to the requested UTF-8 file."""
        self.assertEqual(
            self.path.read_text(encoding="utf-8"),
            d2_text(load_fixture("linear"), test_mode=True),
        )

    def test_successful_render(self):
        """Use an argument list and move the image to the final filename."""
        def write_image(command, **_kwargs):
            """Model a renderer writing its output to the last argument."""
            Path(command[-1]).write_bytes(b"mocked png")

        with patch("subprocess.run", side_effect=write_image) as command:
            render_png(self.path, self.png)
        args, kwargs = command.call_args
        self.assertEqual(args[0][:2], ["d2", str(self.path)])
        self.assertEqual(Path(args[0][-1]).name, self.png.name)
        self.assertFalse(kwargs.get("shell", False))
        self.assertEqual(self.png.read_bytes(), b"mocked png")

    def test_missing_d2(self):
        """Report a missing executable while retaining the D2 source."""
        with patch("subprocess.run", side_effect=FileNotFoundError):
            with self.assertRaisesRegex(GraphError, "d2 не найдена"):
                render_png(self.path, self.png)
        self.assertTrue(self.path.is_file())
        self.assertFalse(self.png.exists())

    def test_nonzero_exit(self):
        """Include d2 diagnostics and keep the previous successful image."""
        self.png.write_bytes(b"previous image")
        error = subprocess.CalledProcessError(
            FAILURE, ["d2"], stderr="parse error"
        )
        with patch("subprocess.run", side_effect=error):
            with self.assertRaisesRegex(GraphError, "parse error"):
                render_png(self.path, self.png)
        self.assertTrue(self.path.is_file())
        self.assertEqual(self.png.read_bytes(), b"previous image")


class FinalCliTests(unittest.TestCase):
    """Exercise the CLI with temporary output and a renderer stub."""

    def invoke(self, enabled, render_error=None):
        """Run the CLI and capture its output, diagnostics, and artifacts."""
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        config = root / "example.ini"
        config.write_text(
            "[dependency_graph]\n"
            "package_name=A\npackage_version=1.0.0\n"
            f"test_mode=true\nrepository_url={FIXTURES / 'linear.json'}\n"
            f"ascii_tree={enabled}\n",
            encoding="utf-8",
        )
        stdout, stderr = io.StringIO(), io.StringIO()
        with (
            patch("sys.argv", ["cargo_depgraph", "--config", str(config)]),
            patch("cargo_depgraph.cli.ROOT", root),
            patch("cargo_depgraph.cli.render_png", side_effect=render_error),
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            status = main()
        self.assertTrue((root / "output" / "graph.d2").is_file())
        return status, stdout.getvalue(), stderr.getvalue()

    def test_tree_disabled(self):
        """Print the saved paths with no tree when ASCII output is disabled."""
        status, stdout, stderr = self.invoke("false")
        self.assertEqual(status, 0)
        self.assertEqual(stderr, "")
        self.assertNotIn("`-- ", stdout)
        self.assertIn("output/graph.png", stdout)

    def test_tree_on_render_error(self):
        """Print the tree and retain the source even when d2 fails."""
        status, stdout, stderr = self.invoke("true", GraphError("d2 error"))
        self.assertEqual(status, FAILURE)
        self.assertIn("`-- B", stdout)
        self.assertIn("output/graph.d2", stdout)
        self.assertNotIn("output/graph.png", stdout)
        self.assertEqual(stderr, "Ошибка: d2 error\n")

"""Serialize a dependency graph as D2 and render it to PNG."""

import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from .errors import GraphError
from .graph import Graph

ROOT_FILL = "#DBEAFE"
ROOT_STROKE = "#2563EB"
CYCLE_STROKE = "#DC2626"
CYCLE_DASH = 5


def d2_text(graph: Graph, test_mode: bool = False) -> str:
    """Declare every vertex and apply styles to the root and back edges."""
    nodes = {
        vertex: f"n{index}" for index, vertex in enumerate(graph.adjacency)
    }
    lines = ["direction: right", ""]
    for vertex, node in nodes.items():
        label = json.dumps(vertex.label(test_mode), ensure_ascii=False)
        lines.append(f"{node}: {label}")
    root = nodes[graph.root]
    lines.extend((
        "",
        f'{root}.style.fill: "{ROOT_FILL}"',
        f'{root}.style.stroke: "{ROOT_STROKE}"',
        "",
    ))
    back_edges = {(cycle[-2], cycle[-1]) for cycle in graph.cycles}
    for source, target in graph.edges():
        edge = f"{nodes[source]} -> {nodes[target]}"
        if (source, target) in back_edges:
            edge += (
                f': {{style.stroke: "{CYCLE_STROKE}"; '
                f"style.stroke-dash: {CYCLE_DASH}" + "}"
            )
        lines.append(edge)
    return "\n".join(lines).rstrip() + "\n"


def write_d2(graph: Graph, path: Path, test_mode: bool = False) -> None:
    """Create the output directory and save the graph as UTF-8 D2 source."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(d2_text(graph, test_mode), encoding="utf-8")
    except OSError as error:
        raise GraphError(f"Не удалось сохранить {path}: {error}") from error


def render_png(source: Path, destination: Path) -> None:
    """Run d2 and publish its PNG once rendering succeeds."""
    try:
        with TemporaryDirectory(dir=destination.parent) as directory:
            png = Path(directory) / destination.name
            render(source, png)
            png.replace(destination)
    except OSError as error:
        message = f"Не удалось сохранить PNG {destination}: {error}"
        raise GraphError(message) from error


def render(source: Path, destination: Path) -> None:
    """Invoke the D2 executable without a shell and report its diagnostics."""
    try:
        subprocess.run(
            ["d2", str(source), str(destination)],
            capture_output=True,
            text=True,
            errors="replace",
            check=True,
        )
    except FileNotFoundError as error:
        raise GraphError("Команда d2 не найдена в PATH.") from error
    except subprocess.CalledProcessError as error:
        detail = (error.stderr or error.stdout or "").strip()
        message = f"d2 завершился с кодом {error.returncode}"
        if detail:
            message = f"{message}: {detail}"
        raise GraphError(message) from error
    except OSError as error:
        raise GraphError(f"Не удалось запустить d2: {error}") from error

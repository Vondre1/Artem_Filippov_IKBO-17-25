"""Export and render the dependency graph on the command line."""

import argparse
import sys
from pathlib import Path

from .ascii_tree import ascii_tree
from .cargo_repository import CargoRepository
from .config import ROOT, Config, load_config
from .d2_export import render_png, write_d2
from .errors import ConfigError, GraphError
from .graph import Graph, build_graph
from .test_repository import TestRepository


def load_graph(config: Config) -> Graph:
    """Select the configured repository and build the reachable graph."""
    if config.test_mode:
        repo = TestRepository(ROOT / config.repository_url)
    else:
        repo = CargoRepository(config.repository_url, ROOT / ".cache")
    return build_graph(repo, config.package_name, config.package_version)


def run(config: Config) -> None:
    """Save D2, optionally print the tree, and render the PNG."""
    graph = load_graph(config)
    png = Path("output") / config.output_file
    source = png.with_suffix(".d2")
    write_d2(graph, ROOT / source, config.test_mode)
    print(f"Сохранён D2: {source}")
    if config.ascii_tree:
        print(ascii_tree(graph, config.test_mode), flush=True)
    render_png(ROOT / source, ROOT / png)
    print(f"Сохранён PNG: {png}")


def main() -> int:
    """Load configuration and report user-readable errors."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default="configs/default.ini")
    args = parser.parse_args()
    try:
        config = load_config(args.config)
        run(config)
    except ConfigError as error:
        print(f"Ошибка конфигурации: {error}", file=sys.stderr)
        return 1
    except GraphError as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        return 1
    return 0

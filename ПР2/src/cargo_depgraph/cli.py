"""Build and display the reachable dependency graph."""

import argparse
import sys
from pathlib import Path

from .cargo_repository import CargoRepository
from .config import ROOT, Config, load_config
from .errors import ConfigError, GraphError
from .graph import Graph, build_graph, format_cycles
from .test_repository import TestRepository


def load_graph(config: Config) -> Graph:
    """Select the configured repository and build the reachable graph."""
    if config.test_mode:
        repo = TestRepository(ROOT / config.repository_url)
    else:
        repo = CargoRepository(config.repository_url, ROOT / ".cache")
    return build_graph(repo, config.package_name, config.package_version)


def run(config: Config) -> None:
    """Show the root, graph size, directed edges, and observed cycles."""
    graph = load_graph(config)
    mode = config.test_mode
    edges = graph.edges()
    print(f"Корень: {graph.root.label(mode)}")
    print(f"Вершины: {len(graph.adjacency)}, рёбра: {len(edges)}")
    print("Рёбра:")
    for source, target in edges:
        print(f"{source.label(mode)} -> {target.label(mode)}")
    print("Циклы:")
    print(format_cycles(graph.cycles, mode) if graph.cycles else "(нет)")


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

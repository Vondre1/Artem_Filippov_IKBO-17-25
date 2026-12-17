"""Expose direct dependency metadata on the command line."""

import argparse
import sys
from pathlib import Path

from .cargo_repository import CargoRepository
from .config import ROOT, Config, load_config
from .errors import ConfigError, GraphError
from .models import Dependency


def description(dep: Dependency) -> str:
    """Format the alias, constraint, kind, and inclusion decision."""
    reason = dep.exclusion()
    if reason is None:
        dep.check_registry()
    status = "included" if reason is None else f"excluded ({reason})"
    name = dep.name if dep.package is None else f"{dep.name} ({dep.package})"
    return f"{name} {dep.requirement} kind={dep.kind} {status}"


def run(config: Config) -> None:
    """Show direct declarations from an exact Cargo release."""
    if config.test_mode:
        print("Конфигурация тестового режима проверена.")
        return
    repo = CargoRepository(config.repository_url, ROOT / ".cache")
    package = repo.get_package(config.package_name, config.package_version)
    print(package.identity.label())
    print("Прямые зависимости:")
    if not package.dependencies:
        print("(нет)")
    for dep in package.dependencies:
        print(description(dep))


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

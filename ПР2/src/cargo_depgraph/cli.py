"""Expose the INI configuration prototype."""

import argparse
import sys
from dataclasses import asdict
from pathlib import Path

from .config import load_config
from .errors import ConfigError


def main() -> int:
    """Print validated configuration and report user-readable errors."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default="configs/default.ini")
    args = parser.parse_args()
    try:
        config = load_config(args.config)
    except ConfigError as error:
        print(f"Ошибка конфигурации: {error}", file=sys.stderr)
        return 1
    for key, value in asdict(config).items():
        formatted = str(value).lower() if isinstance(value, bool) else value
        print(f"{key}={formatted}")
    return 0

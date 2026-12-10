"""Точка входа эмулятора."""

from .shell import Shell


def main():
    """Запустить интерактивный режим."""
    return Shell().repl()

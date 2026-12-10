"""Проверки исполнения стартовых скриптов."""

import tempfile
import unittest
from pathlib import Path

from test_cli import run_cli

VALID_COMMAND = 'ls "My  Documents"'
VALID_OUTPUT = "ls ['My  Documents']"


def run_startup(lines, stdin=""):
    """Создать временный сценарий и запустить его."""
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "startup.txt"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return run_cli("--script", path, stdin=stdin)


class ScriptTests(unittest.TestCase):
    """Проверки диалога, перехода в REPL и досрочного выхода."""

    def test_echo_then_repl(self):
        """Эхо предшествует выводу, после скрипта читается stdin."""
        result = run_startup(["   ", VALID_COMMAND], "exit\n")
        self.assertEqual(result.returncode, 0)
        lines = result.stdout.splitlines()
        self.assertEqual(len(lines), 5)
        self.assertTrue(lines[2].endswith("$ " + VALID_COMMAND))
        self.assertEqual(lines[3], VALID_OUTPUT)
        self.assertTrue(lines[4].endswith("$ "))

    def test_first_error_stops_script(self):
        """Любая ошибка прекращает сценарий после успешной команды."""
        for invalid in ("unknown", "ls a b", 'ls "broken'):
            with self.subTest(invalid=invalid):
                result = run_startup([VALID_COMMAND, invalid, "never-run"])
                self.assertEqual(result.returncode, 1)
                lines = result.stdout.splitlines()
                self.assertEqual(lines[3], VALID_OUTPUT)
                self.assertTrue(lines[4].endswith("$ " + invalid))
                self.assertTrue(lines[5].startswith("Ошибка:"))
                self.assertEqual(len(lines), 6)

    def test_exit_stops_script(self):
        """Команда exit завершает процесс до следующей строки и REPL."""
        result = run_startup(["exit", "never-run"], "also-never-run\n")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(len(result.stdout.splitlines()), 3)
        self.assertTrue(result.stdout.endswith("$ exit\n"))

"""Проверки разбора команд и интерактивного сеанса."""

import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from shell_emulator.errors import ShellError
from shell_emulator.shell import Shell, parse_line


class ShellTests(unittest.TestCase):
    """Проверки поведения оболочки."""

    def test_parser(self):
        """Кавычки сохраняют пробелы, пустой ввод пропускается."""
        self.assertEqual(parse_line('ls "My  Documents"'),
                         ["ls", "My  Documents"])
        for line in ("", "   "):
            self.assertEqual(parse_line(line), [])
        with self.assertRaisesRegex(ShellError, "кавычки"):
            parse_line('ls "broken')

    def test_prompt(self):
        """Приглашение сокращает путь относительно домашнего каталога."""
        with (
            patch("getpass.getuser", return_value="user"),
            patch("socket.gethostname", return_value="host"),
            patch("pathlib.Path.cwd", return_value=Path("/example/home/repo")),
            patch("pathlib.Path.home", return_value=Path("/example/home")),
        ):
            self.assertEqual(Shell().prompt(), "user@host:~/repo$ ")

    def test_repl_continues_after_errors(self):
        """Ошибки, Ctrl+C и пустой ввод не прерывают сеанс."""
        lines = [
            KeyboardInterrupt, "unknown", "ls a b", "cd a b", "exit a",
            'ls "broken', "   ", 'ls "My  Documents"', "exit",
        ]
        output = io.StringIO()
        with (
            patch("builtins.input", side_effect=lines),
            redirect_stdout(output),
        ):
            self.assertEqual(Shell().repl(), 0)
        self.assertEqual(output.getvalue().count("Ошибка:"), 5)
        self.assertIn("ls ['My  Documents']", output.getvalue())

    def test_eof(self):
        """Конец ввода завершает сеанс с кодом ноль."""
        with (
            patch("builtins.input", side_effect=EOFError),
            redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(Shell().repl(), 0)

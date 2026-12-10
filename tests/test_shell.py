"""Проверки разбора команд и интерактивного сеанса."""

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from shell_emulator.errors import ShellError
from shell_emulator.shell import Shell, parse_line
from shell_emulator.vfs import VFS

DEEP_VFS = Path(__file__).resolve().parents[1] / "vfs" / "deep"


class ShellTests(unittest.TestCase):
    """Проверки поведения оболочки."""

    def setUp(self):
        """Создать сеанс с известными именами пользователя и хоста."""
        with (
            patch("getpass.getuser", return_value="user"),
            patch("socket.gethostname", return_value="host"),
        ):
            self.shell = Shell()

    def test_parser(self):
        """Кавычки сохраняют пробелы, пустой ввод пропускается."""
        self.assertEqual(parse_line('ls "My  Documents"'),
                         ["ls", "My  Documents"])
        for line in ("", "   "):
            self.assertEqual(parse_line(line), [])
        with self.assertRaisesRegex(ShellError, "кавычки"):
            parse_line('ls "broken')

    def test_prompt_without_disk_vfs(self):
        """Без VFS с диска приглашение показывает реальный каталог."""
        with patch("pathlib.Path.home", return_value=Path("/example/home")):
            cases = [("/example/home/repo", "~/repo"), ("/other", "/other")]
            for cwd, displayed in cases:
                with patch("pathlib.Path.cwd", return_value=Path(cwd)):
                    self.assertEqual(
                        self.shell.prompt(), f"user@host:{displayed}$ "
                    )

    def test_prompt_follows_virtual_cwd(self):
        """После загрузки deep видны корень и результат команды cd."""
        self.shell.vfs = VFS.load(DEEP_VFS)
        self.assertEqual(self.shell.prompt(), "user@host:~$ ")
        self.shell.execute("cd /a/b/c")
        self.assertEqual(self.shell.prompt(), "user@host:~/a/b/c$ ")

    def test_prompt_returns_to_root_after_reload(self):
        """Загрузка другого каталога возвращает приглашение в корень."""
        self.shell.vfs = VFS.load(DEEP_VFS)
        self.shell.execute("cd /a/b/c")
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "empty"
            source.mkdir()
            self.shell.execute(f'vfs-load "{source}"')
            self.assertEqual(self.shell.prompt(), "user@host:~$ ")

    def test_prompt_remains_after_failed_reload(self):
        """Ошибка загрузки оставляет прежний виртуальный путь."""
        self.shell.vfs = VFS.load(DEEP_VFS)
        self.shell.execute("cd /a/b/c")
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "missing"
            with self.assertRaisesRegex(ShellError, "не найден"):
                self.shell.execute(f'vfs-load "{missing}"')
        self.assertEqual(self.shell.prompt(), "user@host:~/a/b/c$ ")

    def test_repl_continues_after_errors(self):
        """Ошибки, Ctrl+C и пустой ввод не прерывают сеанс."""
        lines = [
            KeyboardInterrupt, "unknown", "ls a b", "cd a b", "exit a",
            'ls "broken', "   ", 'ls', "exit",
        ]
        output = io.StringIO()
        with (
            patch("builtins.input", side_effect=lines),
            redirect_stdout(output),
        ):
            self.assertEqual(self.shell.repl(), 0)
        self.assertEqual(output.getvalue().count("Ошибка:"), 5)
        self.assertNotIn("Traceback", output.getvalue())

    def test_eof(self):
        """Конец ввода завершает сеанс с кодом ноль."""
        with (
            patch("builtins.input", side_effect=EOFError),
            redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(self.shell.repl(), 0)

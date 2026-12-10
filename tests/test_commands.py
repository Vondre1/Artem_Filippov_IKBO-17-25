"""Проверки команд виртуальной оболочки."""

import getpass
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from shell_emulator.errors import ShellError
from shell_emulator.shell import Shell
from shell_emulator.vfs import VFS


class CommandTests(unittest.TestCase):
    """Проверки команд на временном виртуальном дереве."""

    def setUp(self):
        """Подготовить источник с каталогами и разными файлами."""
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.source = Path(temporary.name) / "tree"
        (self.source / "a" / "b").mkdir(parents=True)
        (self.source / "empty").mkdir()
        (self.source / "z.txt").write_bytes(b"first\nsecond\nthird")
        (self.source / "a" / "b" / "raw").write_bytes(b"bad\xff\nlast\xfe\n")
        (self.source / "a" / "two").write_bytes(b"first\nsecond\n")
        (self.source / "a" / "short").write_bytes(b"\n\n")
        (self.source / "a" / "empty").touch()
        (self.source / "long").write_bytes(b"row\n" * 11 + b"last\n")
        self.shell = Shell()
        self.shell.vfs = VFS.load(self.source)

    def invoke(self, command):
        """Выполнить команду и вернуть её вывод."""
        output = io.StringIO()
        with redirect_stdout(output):
            self.shell.execute(command)
        return output.getvalue()

    def test_ls(self):
        """ls сортирует имена и поддерживает пути к каталогу и файлу."""
        self.assertEqual(self.invoke("ls"), "a\nempty\nlong\nz.txt\n")
        self.assertEqual(self.invoke("ls /a"), "b\nempty\nshort\ntwo\n")
        self.assertEqual(self.invoke("ls /z.txt"), "z.txt\n")
        self.assertEqual(self.invoke("ls /empty"), "")
        self.invoke("cd a")
        self.assertEqual(self.invoke("ls b/raw"), "raw\n")
        self.assertEqual(self.invoke("ls ../z.txt"), "z.txt\n")
        for command, message in (
            ("ls missing", "путь не найден"),
            ("ls ../z.txt/../a", "не является каталогом"),
            ("ls a b", "неверное число аргументов"),
        ):
            with self.subTest(command=command):
                with self.assertRaisesRegex(ShellError, message):
                    self.invoke(command)

    def test_cd(self):
        """cd разрешает относительные, абсолютные и специальные пути."""
        real_cwd = Path.cwd()
        for command, expected in (
            ("cd ..", ()), ("cd a", ("a",)), ("cd ./b", ("a", "b")),
            ("cd .", ("a", "b")), ("cd ..", ("a",)), ("cd ~", ()),
            ("cd /a/b", ("a", "b")), ("cd", ()),
            ("cd a/b/.././b", ("a", "b")), ("cd /", ()),
            ("cd //a//b/", ("a", "b")),
        ):
            with self.subTest(command=command):
                self.assertEqual(self.invoke(command), "")
                self.assertEqual(self.shell.cwd, expected)
                self.assertEqual(Path.cwd(), real_cwd)

    def test_cd_errors_keep_cwd(self):
        """Ошибки cd сохраняют текущий каталог."""
        self.invoke("cd a")
        for command, message in (
            ("cd ../z.txt", "не является каталогом"),
            ("cd /z.txt/..", "не является каталогом"),
            ("cd missing", "путь не найден"),
            ("cd missing/../b", "путь не найден"),
            ("cd a b", "неверное число аргументов"),
        ):
            with self.subTest(command=command):
                with self.assertRaisesRegex(ShellError, message):
                    self.invoke(command)
                self.assertEqual(self.shell.cwd, ("a",))

    def test_tail_output(self):
        """tail работает с байтами и сохраняет выбранные переводы строк."""
        for command, expected in (
            ("tail z.txt", "first\nsecond\nthird"),
            ("tail -n 0 z.txt", ""),
            ("tail -n 1 z.txt", "third"),
            ("tail -n 25 z.txt", "first\nsecond\nthird"),
            ("tail -n 1 /a/two", "second\n"),
            ("tail -n 1 /a/short", "\n"),
            ("tail -n 2 /a/short", "\n\n"),
            ("tail -n 2 /a/empty", ""),
            ("tail /long", "row\n" * 9 + "last\n"),
            ("tail -n 1 /a/b/raw", "last�\n"),
        ):
            with self.subTest(command=command):
                self.assertEqual(self.invoke(command), expected)

    def test_tail_errors(self):
        """tail сообщает об ошибках аргументов, флагов и типов узлов."""
        for command, message in (
            ("tail", "укажите файл"),
            ("tail -n 1", "укажите число строк и файл"),
            ("tail -n -1 z.txt", "неотрицательным"),
            ("tail -n one z.txt", "целым числом"),
            ("tail -n 1 -f", "неизвестный флаг"),
            ("tail -f z.txt", "неизвестный флаг"),
            ("tail z.txt extra", "неверное число аргументов"),
            ("tail empty", "является каталогом"),
            ("tail missing", "файл не найден"),
        ):
            with self.subTest(command=command):
                with self.assertRaisesRegex(ShellError, message):
                    self.invoke(command)

    def test_identity_and_uptime(self):
        """Имя совпадает с приглашением, а часы могут превышать сутки."""
        self.assertEqual(self.invoke("whoami"), getpass.getuser() + "\n")
        self.assertTrue(self.shell.prompt().startswith(self.shell.user + "@"))
        with patch("time.monotonic", return_value=self.shell.started_at):
            self.assertEqual(self.invoke("uptime"), "up 0:00:00\n")
        self.shell.started_at = 100
        with patch("time.monotonic", return_value=90_162.9):
            self.assertEqual(self.invoke("uptime"), "up 25:01:02\n")
        for name in ("whoami", "uptime", "vfs-info"):
            with self.subTest(name=name):
                with self.assertRaisesRegex(ShellError, "число аргументов"):
                    self.invoke(f"{name} extra")

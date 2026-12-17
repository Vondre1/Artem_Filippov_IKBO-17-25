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

    def test_move_file_to_new_name_and_replace_file(self):
        """Файл можно переименовать и записать поверх другого файла."""
        original = self.shell.vfs.sha256()
        self.invoke("mv z.txt renamed")
        self.assertNotEqual(self.shell.vfs.sha256(), original)
        self.assertEqual(self.invoke("tail renamed"), "first\nsecond\nthird")
        self.invoke("mv renamed long")
        self.assertEqual(self.invoke("tail long"), "first\nsecond\nthird")
        self.assertEqual(self.invoke("ls /"), "a\nempty\nlong\n")
        self.assertEqual((self.source / "z.txt").read_bytes(),
                         b"first\nsecond\nthird")
        self.assertEqual((self.source / "long").read_bytes(),
                         b"row\n" * 11 + b"last\n")
        self.assertFalse((self.source / "renamed").exists())

    def test_move_into_directory(self):
        """Существующий каталог принимает файл и целый подкаталог."""
        self.invoke("mv /z.txt /empty")
        self.invoke("mv /a/b /empty")
        self.assertEqual(self.invoke("ls /empty"), "b\nz.txt\n")
        self.assertEqual(self.invoke("ls /empty/b"), "raw\n")
        self.assertEqual(
            self.invoke("tail /empty/z.txt"), "first\nsecond\nthird"
        )

    def test_move_replaces_empty_directory(self):
        """Пустой одноимённый каталог заменяется целым деревом."""
        (self.source / "empty" / "a").mkdir()
        self.shell.vfs = VFS.load(self.source)
        self.invoke("mv /a /empty")
        self.assertEqual(self.invoke("ls /empty/a"), "b\nempty\nshort\ntwo\n")
        with self.assertRaisesRegex(ShellError, "путь не найден"):
            self.invoke("ls /a")

    def test_move_updates_cwd(self):
        """Cwd обновляется после переименования его предка и его самого."""
        self.invoke("cd /a/b")
        self.invoke("mv /a /archive")
        self.assertEqual(self.shell.cwd, ("archive", "b"))
        self.assertEqual(self.invoke("ls"), "raw\n")
        self.invoke("mv . /empty")
        self.assertEqual(self.shell.cwd, ("empty", "b"))
        self.assertEqual(self.invoke("tail ./raw"), "bad�\nlast�\n")

    def test_move_errors_keep_tree(self):
        """Ошибки перемещения не меняют хеш и cwd."""
        (self.source / "empty" / "a").mkdir()
        (self.source / "empty" / "a" / "data").touch()
        (self.source / "empty" / "z.txt").mkdir()
        self.shell.vfs = VFS.load(self.source)
        self.invoke("cd /a/b")
        digest = self.shell.vfs.sha256()
        for command, message in (
            ("mv /a /z.txt", "заменить"),
            ("mv /z.txt /empty", "заменить"),
            ("mv /a /a/b", "свой подкаталог"),
            ("mv /a /a/b/new", "свой подкаталог"),
            ("mv /a /empty", "не пуст"),
            ("mv /a /a/.", "совпадают"),
            ("mv /z.txt /", "совпадают"),
            ("mv /a/b /a", "совпадают"),
            ("mv /z.txt /a/../z.txt", "совпадают"),
            ("mv / /x", "корень"),
            ("mv /absent /x", "путь не найден"),
            ("mv /z.txt /absent/x", "путь не найден"),
            ("mv /z.txt /long/x", "не является каталогом"),
            ("mv /z.txt", "укажите источник"),
            ("mv /z.txt /x /y", "укажите источник"),
        ):
            with self.subTest(command=command):
                with self.assertRaisesRegex(ShellError, message):
                    self.invoke(command)
                self.assertEqual(self.shell.vfs.sha256(), digest)
                self.assertEqual(self.shell.cwd, ("a", "b"))

    def test_commands_work_after_source_directory_is_deleted(self):
        """ls, cd, tail и mv работают после удаления временного источника."""
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory)
            (source / "docs").mkdir()
            (source / "docs" / "text").write_bytes(b"content\n")
            self.shell.vfs = VFS.load(source)
        self.invoke("cd docs")
        self.assertEqual(self.invoke("ls"), "text\n")
        self.assertEqual(self.invoke("tail text"), "content\n")
        self.invoke("mv text renamed")
        self.assertEqual(self.invoke("ls"), "renamed\n")
        self.assertFalse(source.exists())

    def test_reload_success_resets_cwd_and_keeps_clock(self):
        """Успешная загрузка по физическому пути заменяет дерево и имя."""
        self.invoke("cd /a/b")
        initial = self.shell.vfs.sha256()
        start = self.shell.started_at
        path = self.source.parent / "new tree"
        path.mkdir()
        (path / "new.txt").write_text("new", encoding="utf-8")
        self.invoke(f'vfs-load "{path}"')
        self.assertEqual(self.shell.cwd, ())
        self.assertEqual(self.invoke("ls"), "new.txt\n")
        self.assertEqual(self.shell.vfs.name, "new tree")
        self.assertNotEqual(self.shell.vfs.sha256(), initial)
        self.assertIn("VFS: new tree\n", self.invoke("vfs-info"))
        self.assertEqual(self.shell.started_at, start)

    def test_reload_failure_keeps_vfs_and_cwd(self):
        """Ошибки загрузки сохраняют прежнее дерево и текущий каталог."""
        self.invoke("cd /a/b")
        vfs = self.shell.vfs
        invalid = self.source.parent / "invalid"
        invalid.mkdir()
        (invalid / "file").touch()
        (invalid / "link").symlink_to("missing")
        for command in (
            "vfs-load",
            "vfs-load a b",
            'vfs-load ""',
            'vfs-load "invalid\x00path"',
            f'vfs-load "{invalid}"',
            f'vfs-load "{self.source / "missing"}"',
            f'vfs-load "{self.source / "z.txt"}"',
        ):
            with self.subTest(command=command):
                with self.assertRaises(ShellError):
                    self.invoke(command)
                self.assertIs(self.shell.vfs, vfs)
                self.assertEqual(self.shell.cwd, ("a", "b"))
        self.assertEqual(self.invoke("ls"), "raw\n")

    def test_move_over_file_in_directory(self):
        """В каталоге назначения заменяется одноимённый обычный файл."""
        (self.source / "empty" / "z.txt").write_bytes(b"old")
        self.shell.vfs = VFS.load(self.source)
        self.invoke("mv /z.txt /empty")
        self.assertEqual(
            self.invoke("tail /empty/z.txt"), "first\nsecond\nthird"
        )
        self.assertEqual((self.source / "empty" / "z.txt").read_bytes(), b"old")

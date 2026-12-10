"""Проверки загрузки и хеширования VFS."""

import hashlib
import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from shell_emulator.errors import ShellError
from shell_emulator.shell import Shell
from shell_emulator.vfs import VFS
from test_cli import run_cli


class VfsTests(unittest.TestCase):
    """Проверки структуры, ошибок чтения и независимости от диска."""

    def test_load_nested_tree_and_empty_file(self):
        """Загрузка сохраняет глубину и байты, включая пустой файл."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            nested = path / "a" / "b" / "c"
            nested.mkdir(parents=True)
            (nested / "empty").touch()
            (nested / "data").write_bytes(b"\x00\xff")
            vfs = VFS.load(path)
        node = vfs.root
        for name in ("a", "b", "c"):
            node = node.children[name]
        self.assertEqual(node.children["empty"].content, b"")
        self.assertEqual(node.children["data"].content, b"\x00\xff")
        self.assertEqual(vfs.name, path.name)

    def test_hash_exact_record_encoding(self):
        """Хеш использует компактный JSON, UTF-8 и сортировку по пути."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "я").write_bytes(b"data")
            (path / "a").mkdir()
            digest = VFS.load(path).sha256()
        content = hashlib.sha256(b"data").hexdigest()
        records = f'[["D","/"],["D","/a"],["F","/я","{content}"]]'
        self.assertEqual(digest, hashlib.sha256(records.encode()).hexdigest())

    def test_hash_ignores_source_and_creation_order(self):
        """Хеш меняется с данными и структурой дерева."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first, second = root / "one", root / "two"
            first.mkdir()
            second.mkdir()
            (first / "x").write_bytes(b"data")
            (first / "a").mkdir()
            (second / "a").mkdir()
            (second / "x").write_bytes(b"data")
            initial = VFS.load(first).sha256()
            self.assertEqual(initial, VFS.load(second).sha256())
            (second / "x").write_bytes(b"changed")
            changed = VFS.load(second).sha256()
            self.assertNotEqual(initial, changed)
            (second / "x").rename(second / "y")
            self.assertNotEqual(changed, VFS.load(second).sha256())

    def test_vfs_info_empty_and_after_source_removal(self):
        """Имя и хеш доступны даже после удаления исходных файлов."""
        shell = Shell()
        output = io.StringIO()
        with redirect_stdout(output):
            shell.execute("vfs-info")
        empty_hash = hashlib.sha256(b'[["D","/"]]').hexdigest()
        self.assertEqual(
            output.getvalue(), f"VFS: empty\nSHA-256: {empty_hash}\n"
        )
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory)
            (source / "x").touch()
            shell.vfs = VFS.load(source)
        output = io.StringIO()
        with redirect_stdout(output):
            shell.execute("vfs-info")
        self.assertIn(f"VFS: {source.name}\n", output.getvalue())
        self.assertNotIn(empty_hash, output.getvalue())

    def test_missing_and_non_directory_sources(self):
        """Ошибки пути видны в CLI и завершают его с кодом один."""
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory)
            (source / "file").touch()
            cases = [("missing", "не найден"),
                     ("file", "не является каталогом")]
            for name, message in cases:
                with self.subTest(name=name):
                    result = run_cli("--vfs", source / name)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn("Ошибка: VFS:", result.stdout)
                    self.assertIn(message, result.stdout)
                    self.assertEqual(result.stderr, "")

    def test_links_and_special_entries_are_not_loaded(self):
        """Загрузчик отклоняет ссылки в корне и дереве, а также FIFO."""
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory)
            root = source / "tree"
            root.mkdir()
            link = source / "link"
            link.symlink_to(root)
            with self.assertRaisesRegex(ShellError, "символическая ссылка"):
                VFS.load(link)
            nested = root / "broken"
            nested.symlink_to("missing")
            with self.assertRaisesRegex(ShellError, "символическая ссылка"):
                VFS.load(root)
            nested.unlink()
            os.mkfifo(root / "fifo")
            with self.assertRaisesRegex(ShellError, "специальный файл"):
                VFS.load(root)

    def test_read_errors(self):
        """Запрет доступа и сбой чтения превращаются в сообщения VFS."""
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory)
            (source / "data").touch()
            cases = [(PermissionError(), "нет прав"),
                     (OSError(), "ошибка чтения")]
            for error, message in cases:
                with (
                    self.subTest(error=error),
                    patch.object(Path, "read_bytes", side_effect=error),
                    self.assertRaisesRegex(ShellError, message),
                ):
                    VFS.load(source)

"""Проверки параметров запуска через отдельный процесс."""

import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run_cli(*args, stdin="", cwd=ROOT):
    """Запустить эмулятор с указанными аргументами и вводом."""
    return subprocess.run(
        [str(ROOT / "run.sh"), *map(str, args)], cwd=cwd, input=stdin,
        capture_output=True, text=True, timeout=5, check=False,
    )


class CliTests(unittest.TestCase):
    """Проверки аргументов запуска и кодов возврата."""

    def test_combinations(self):
        """Все сочетания параметров печатаются до приглашения."""
        with tempfile.TemporaryDirectory() as directory:
            vfs = Path(directory)
            script = vfs / "startup.txt"
            script.write_text("\n", encoding="utf-8")
            self.check_combinations(vfs, script)

    def check_combinations(self, vfs, script):
        """Перебрать наличие каждого параметра."""
        for vfs_arg in ([], ["--vfs", vfs]):
            for script_arg in ([], ["--script", script]):
                args = vfs_arg + script_arg
                with self.subTest(args=args):
                    result = run_cli(*args, stdin="exit\n")
                    self.assertEqual(result.returncode, 0, result.stderr)
                    lines = result.stdout.splitlines()
                    expected_vfs = vfs if vfs_arg else "не задан"
                    expected_script = script if script_arg else "не задан"
                    self.assertEqual(lines[:2], [
                        f"[debug] vfs = {expected_vfs}",
                        f"[debug] script = {expected_script}",
                    ])
                    self.assertTrue(lines[2].endswith("$ "))

    def test_help(self):
        """Справка перечисляет оба аргумента и завершается успешно."""
        result = run_cli("--help")
        self.assertEqual(result.returncode, 0)
        self.assertIn("--vfs", result.stdout)
        self.assertIn("--script", result.stdout)

    def test_missing_script(self):
        """Отсутствующий скрипт даёт код один и сообщение без traceback."""
        with tempfile.TemporaryDirectory() as directory:
            result = run_cli("--script", Path(directory) / "missing.txt")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Ошибка: не удалось прочитать скрипт", result.stdout)
        self.assertEqual(result.stderr, "")

    def test_bad_arguments(self):
        """Синтаксические ошибки CLI имеют русский текст и код два."""
        for args in (("--unknown",), ("--script",)):
            with self.subTest(args=args):
                result = run_cli(*args)
                self.assertEqual(result.returncode, 2)
                self.assertTrue(result.stderr.startswith("Ошибка:"))

    def test_reload_relative_to_process(self):
        """Относительный физический путь берётся из cwd процесса."""
        with tempfile.TemporaryDirectory() as directory:
            cwd = Path(directory)
            (cwd / "first" / "inside").mkdir(parents=True)
            (cwd / "second").mkdir()
            (cwd / "second" / "file").touch()
            result = run_cli(
                "--vfs", "first", cwd=cwd,
                stdin="cd inside\nvfs-load second\nls\nvfs-info\nexit\n",
            )
        self.assertEqual(result.returncode, 0)
        self.assertIn("$ file\n", result.stdout)
        self.assertIn("$ VFS: second\n", result.stdout)

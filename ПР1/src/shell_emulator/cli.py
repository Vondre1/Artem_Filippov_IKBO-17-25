"""Аргументы запуска, стартовый сценарий и интерактивный режим."""

import argparse
from pathlib import Path

from .errors import ShellError, report_error
from .shell import Shell
from .vfs import VFS

SUCCESS = 0
FAILURE = 1
BAD_ARGUMENTS = 2


class ArgumentParser(argparse.ArgumentParser):
    """Парсер параметров с сообщением об ошибке на русском."""

    def error(self, message):
        """Завершить запуск при ошибке в аргументах CLI."""
        self.exit(BAD_ARGUMENTS,
                  "Ошибка: неверные параметры запуска (см. --help)\n")


def parse_args(argv):
    """Прочитать параметры запуска."""
    parser = ArgumentParser(description="Эмулятор оболочки ОС")
    parser.add_argument("--vfs", type=Path, metavar="ПУТЬ",
                        help="каталог виртуальной файловой системы")
    parser.add_argument("--script", type=Path, metavar="ПУТЬ",
                        help="стартовый скрипт команд")
    return parser.parse_args(argv)


def print_parameters(options):
    """Показать значения обоих параметров до запуска оболочки."""
    for name, path in vars(options).items():
        value = path.absolute() if path is not None else "не задан"
        print(f"[debug] {name} = {value}")


def run_script(shell, path):
    """Выполнить строки сценария до конца, exit или первой ошибки."""
    try:
        with path.open(encoding="utf-8") as script:
            for raw_line in script:
                if not raw_line.strip():
                    continue
                line = raw_line.rstrip("\r\n")
                print(f"{shell.prompt()}{line}")
                if shell.execute(line):
                    return True
    except (OSError, UnicodeError) as error:
        raise ShellError(f"не удалось прочитать скрипт «{path}»") from error
    return False


def main(argv=None):
    """Запустить оболочку и вернуть код завершения."""
    shell = Shell()
    options = parse_args(argv)
    print_parameters(options)
    try:
        if options.vfs is not None:
            shell.vfs = VFS.load(options.vfs)
        if options.script is not None and run_script(shell, options.script):
            return SUCCESS
    except ShellError as error:
        report_error(error)
        return FAILURE
    return shell.repl()

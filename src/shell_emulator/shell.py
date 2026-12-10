"""Состояние и интерактивный цикл оболочки."""

import getpass
import shlex
import socket
import time
from pathlib import Path

from .commands import COMMANDS
from .errors import ShellError, report_error
from .vfs import VFS


def parse_line(line):
    """Разобрать строку по правилам кавычек UNIX."""
    try:
        return shlex.split(line, posix=True)
    except ValueError as error:
        raise ShellError("ошибка разбора строки (проверьте кавычки)") from error


class Shell:
    """Состояние одного сеанса оболочки."""

    def __init__(self):
        """Создать сеанс с пустой VFS и запустить отсчёт времени."""
        self.user = getpass.getuser()
        self.host = socket.gethostname()
        self.started_at = time.monotonic()
        self.cwd = ()
        self.vfs = VFS()

    def prompt(self):
        """Показать виртуальный каталог после загрузки VFS."""
        if self.vfs.source_path is not None:
            path = Path("~").joinpath(*self.cwd)
        else:
            path = Path.cwd()
            try:
                path = Path("~") / path.relative_to(Path.home())
            except ValueError:
                pass
        return f"{self.user}@{self.host}:{path}$ "

    def execute(self, line):
        """Выполнить команду и вернуть признак завершения сеанса."""
        tokens = parse_line(line)
        if not tokens:
            return False
        name, *args = tokens
        command = COMMANDS.get(name)
        if command is None:
            raise ShellError(f"неизвестная команда «{name}»")
        return command(self, args)

    def repl(self):
        """Читать команды до exit или конца ввода."""
        while True:
            try:
                if self.execute(input(self.prompt())):
                    return 0
            except EOFError:
                print()
                return 0
            except KeyboardInterrupt:
                print()
            except ShellError as error:
                report_error(error)

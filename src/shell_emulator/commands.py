"""Обработчики команд оболочки."""

import time
from pathlib import Path

from .errors import PathNotFound, ShellError
from .vfs import VFS, DirectoryNode

NO_ARGUMENTS = 0
ONE_ARGUMENT = 1
TWO_ARGUMENTS = 2
TAIL_OPTION_ARGUMENTS = 3
DEFAULT_TAIL_LINES = 10
MIN_TAIL_LINES = 0
SECONDS_PER_MINUTE = 60
MINUTES_PER_HOUR = 60


def check_max_args(args, limit, name):
    """Проверить верхнюю границу числа аргументов."""
    if len(args) > limit:
        raise ShellError(f"неверное число аргументов команды {name}")


def ls(shell, args):
    """Вывести имя файла или отсортированные имена детей каталога."""
    check_max_args(args, ONE_ARGUMENT, "ls")
    path = args[0] if args else "."
    parts, node = shell.vfs.resolve(path, shell.cwd)
    if isinstance(node, DirectoryNode):
        for name in sorted(node.children):
            print(name)
    else:
        print(parts[-1])


def cd(shell, args):
    """Установить текущий виртуальный каталог."""
    check_max_args(args, ONE_ARGUMENT, "cd")
    path = args[0] if args else "/"
    if path == "~":
        path = "/"
    shell.cwd, _ = shell.vfs.resolve_directory(path, shell.cwd)


def exit_shell(shell, args):
    """Попросить оболочку завершить сеанс."""
    check_max_args(args, NO_ARGUMENTS, "exit")
    return True


def vfs_info(shell, args):
    """Показать имя загруженной VFS и хеш её текущего дерева."""
    check_max_args(args, NO_ARGUMENTS, "vfs-info")
    print(f"VFS: {shell.vfs.name}")
    print(f"SHA-256: {shell.vfs.sha256()}")


def whoami(shell, args):
    """Вывести имя пользователя текущего сеанса."""
    check_max_args(args, NO_ARGUMENTS, "whoami")
    print(shell.user)


def uptime(shell, args):
    """Вывести время с запуска в формате H:MM:SS."""
    check_max_args(args, NO_ARGUMENTS, "uptime")
    elapsed = int(time.monotonic() - shell.started_at)
    minutes, seconds = divmod(elapsed, SECONDS_PER_MINUTE)
    hours, minutes = divmod(minutes, MINUTES_PER_HOUR)
    print(f"up {hours}:{minutes:02d}:{seconds:02d}")


def parse_tail_args(args):
    """Разобрать путь к файлу и необязательный ключ -n."""
    if not args:
        raise ShellError("tail: укажите файл")
    if args[0].startswith("-") and args[0] != "-n":
        raise ShellError(f"tail: неизвестный флаг «{args[0]}»")
    if args[0] == "-n":
        if len(args) != TAIL_OPTION_ARGUMENTS:
            raise ShellError("tail: после -n укажите число строк и файл")
        _, number, path = args
        try:
            count = int(number)
        except ValueError as error:
            raise ShellError("tail: N должно быть целым числом") from error
        if count < MIN_TAIL_LINES:
            raise ShellError("tail: N должно быть неотрицательным")
    else:
        check_max_args(args, ONE_ARGUMENT, "tail")
        count, path = DEFAULT_TAIL_LINES, args[0]
    if path.startswith("-"):
        raise ShellError(f"tail: неизвестный флаг «{path}»")
    return count, path


def tail_bytes(content, count):
    """Выбрать последние строки с учётом завершающего перевода строки."""
    if not count or not content:
        return b""
    newline = b"\n" if content.endswith(b"\n") else b""
    body = content.removesuffix(b"\n")
    if count > len(body):
        return content
    return b"\n".join(body.rsplit(b"\n", count)[-count:]) + newline


def tail(shell, args):
    """Вывести выбранные строки файла, заменив неверные байты UTF-8."""
    count, path = parse_tail_args(args)
    try:
        _, node = shell.vfs.resolve(path, shell.cwd)
    except PathNotFound as error:
        raise ShellError(f"файл не найден «{path}»") from error
    if isinstance(node, DirectoryNode):
        raise ShellError(f"«{path}» является каталогом")
    print(tail_bytes(node.content, count).decode(errors="replace"), end="")


def mv(shell, args):
    """Переместить узел VFS и при необходимости перенести cwd."""
    if len(args) != TWO_ARGUMENTS:
        raise ShellError("mv: укажите источник и назначение")
    source, destination = args
    shell.cwd = shell.vfs.move(source, destination, shell.cwd)


def vfs_load(shell, args):
    """Заменить VFS и сбросить cwd после успешной загрузки."""
    if len(args) != ONE_ARGUMENT or not args[0]:
        raise ShellError("vfs-load: укажите один физический путь")
    loaded = VFS.load(Path(args[0]))
    shell.vfs = loaded
    shell.cwd = ()


COMMANDS = {
    "ls": ls,
    "cd": cd,
    "exit": exit_shell,
    "vfs-info": vfs_info,
    "whoami": whoami,
    "uptime": uptime,
    "tail": tail,
    "mv": mv,
    "vfs-load": vfs_load,
}

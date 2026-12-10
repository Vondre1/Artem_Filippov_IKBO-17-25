"""Обработчики команд оболочки."""

from .errors import ShellError

NO_ARGUMENTS = 0
ONE_ARGUMENT = 1


def check_max_args(args, limit, name):
    """Проверить верхнюю границу числа аргументов."""
    if len(args) > limit:
        raise ShellError(f"неверное число аргументов команды {name}")


def ls(shell, args):
    """Показать разобранные аргументы команды ls."""
    check_max_args(args, ONE_ARGUMENT, "ls")
    print(f"ls {args}")


def cd(shell, args):
    """Показать разобранные аргументы команды cd."""
    check_max_args(args, ONE_ARGUMENT, "cd")
    print(f"cd {args}")


def exit_shell(shell, args):
    """Попросить оболочку завершить сеанс."""
    check_max_args(args, NO_ARGUMENTS, "exit")
    return True


def vfs_info(shell, args):
    """Показать имя загруженной VFS и хеш её текущего дерева."""
    check_max_args(args, NO_ARGUMENTS, "vfs-info")
    print(f"VFS: {shell.vfs.name}")
    print(f"SHA-256: {shell.vfs.sha256()}")


COMMANDS = {
    "ls": ls,
    "cd": cd,
    "exit": exit_shell,
    "vfs-info": vfs_info,
}

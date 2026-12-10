"""Ошибки командной оболочки."""


class ShellError(Exception):
    """Ошибка, которую можно показать пользователю."""


def report_error(error):
    """Вывести сообщение в общем формате."""
    print(f"Ошибка: {error}")


class PathNotFound(ShellError):
    """В виртуальном дереве отсутствует компонент пути."""

"""Дерево виртуальной файловой системы и его контрольная сумма."""

from __future__ import annotations

import hashlib
import json
import stat
from dataclasses import dataclass, field

from .errors import PathNotFound, ShellError


@dataclass
class FileNode:
    """Содержимое обычного файла."""

    content: bytes


@dataclass
class DirectoryNode:
    """Имена и узлы в одном виртуальном каталоге."""

    children: dict[str, DirectoryNode | FileNode] = field(default_factory=dict)


def read_node(path):
    """Проверить вид узла и загрузить содержимое обычного файла."""
    mode = path.lstat().st_mode
    if stat.S_ISDIR(mode):
        return DirectoryNode()
    if stat.S_ISREG(mode):
        return FileNode(path.read_bytes())
    if stat.S_ISLNK(mode):
        raise ShellError(f"VFS: символическая ссылка «{path}»")
    raise ShellError(f"VFS: специальный файл «{path}»")


def read_tree(path, root):
    """Заполнить каталоги и файлы без рекурсивных вызовов."""
    pending = [(path, root)]
    while pending:
        source, directory = pending.pop()
        for child in source.iterdir():
            node = read_node(child)
            directory.children[child.name] = node
            if isinstance(node, DirectoryNode):
                pending.append((child, node))


def tree_records(root):
    """Собрать записи каталогов и файлов для вычисления хеша."""
    records = []
    pending = [("/", root)]
    while pending:
        path, node = pending.pop()
        if isinstance(node, DirectoryNode):
            records.append(["D", path])
            pending.extend(
                (f"{path.rstrip('/')}/{name}", child)
                for name, child in node.children.items()
            )
        else:
            digest = hashlib.sha256(node.content).hexdigest()
            records.append(["F", path, digest])
    return records


def path_key(record):
    """Вернуть виртуальный путь из записи для сортировки."""
    _, path, *_ = record
    return path


@dataclass
class VFS:
    """Загруженное дерево и имя его исходного каталога."""

    name: str = "empty"
    root: DirectoryNode = field(default_factory=DirectoryNode)

    @classmethod
    def load(cls, path):
        """Прочитать каталог целиком или сообщить об ошибке загрузки."""
        try:
            mode = path.lstat().st_mode
            if stat.S_ISLNK(mode):
                raise ShellError(f"VFS: символическая ссылка «{path}»")
            if not stat.S_ISDIR(mode):
                raise ShellError(f"VFS: «{path}» не является каталогом")
            name = path.resolve().name or "/"
            root = DirectoryNode()
            read_tree(path, root)
        except FileNotFoundError as error:
            raise ShellError(f"VFS: каталог «{path}» не найден") from error
        except NotADirectoryError as error:
            raise ShellError(f"VFS: «{path}» не является каталогом") from error
        except PermissionError as error:
            raise ShellError(f"VFS: нет прав на чтение «{path}»") from error
        except OSError as error:
            detail = error.filename or path
            raise ShellError(f"VFS: ошибка чтения «{detail}»") from error
        return cls(name, root)

    def sha256(self):
        """Посчитать SHA-256 по отсортированным записям дерева."""
        records = sorted(tree_records(self.root), key=path_key)
        encoded = json.dumps(records, ensure_ascii=False, separators=(",", ":"))
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()

    def resolve(self, path, cwd):
        """Пройти виртуальный путь и вернуть его компоненты и узел."""
        if not path:
            raise PathNotFound("путь не найден")
        parts = path.split("/")
        if not path.startswith("/"):
            parts = [*cwd, *parts]
        resolved = []
        nodes = [self.root]
        for part in parts:
            node = nodes[-1]
            if not isinstance(node, DirectoryNode):
                raise ShellError(f"«{path}» не является каталогом")
            if part == "..":
                if resolved:
                    resolved.pop()
                    nodes.pop()
            elif part not in ("", "."):
                child = node.children.get(part)
                if child is None:
                    raise PathNotFound(f"путь не найден «{path}»")
                resolved.append(part)
                nodes.append(child)
        return tuple(resolved), nodes[-1]

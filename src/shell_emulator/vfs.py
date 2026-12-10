"""Дерево виртуальной файловой системы и его контрольная сумма."""

from __future__ import annotations

import hashlib
import json
import stat
from dataclasses import dataclass, field
from pathlib import Path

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
    """Дерево, имя и физический путь исходного каталога."""

    name: str = "empty"
    root: DirectoryNode = field(default_factory=DirectoryNode)
    source_path: Path | None = None

    @classmethod
    def load(cls, path):
        """Прочитать каталог целиком или сообщить об ошибке загрузки."""
        try:
            mode = path.lstat().st_mode
            if stat.S_ISLNK(mode):
                raise ShellError(f"VFS: символическая ссылка «{path}»")
            if not stat.S_ISDIR(mode):
                raise ShellError(f"VFS: «{path}» не является каталогом")
            source_path = path.resolve()
            root = DirectoryNode()
            read_tree(path, root)
        except FileNotFoundError as error:
            raise ShellError(f"VFS: каталог «{path}» не найден") from error
        except NotADirectoryError as error:
            raise ShellError(f"VFS: «{path}» не является каталогом") from error
        except PermissionError as error:
            raise ShellError(f"VFS: нет прав на чтение «{path}»") from error
        except ValueError as error:
            raise ShellError("VFS: недопустимый путь к каталогу") from error
        except OSError as error:
            detail = error.filename or path
            raise ShellError(f"VFS: ошибка чтения «{detail}»") from error
        return cls(source_path.name or "/", root, source_path)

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

    def resolve_directory(self, path, cwd):
        """Разрешить путь и потребовать, чтобы его узел был каталогом."""
        parts, node = self.resolve(path, cwd)
        if not isinstance(node, DirectoryNode):
            raise ShellError(f"«{path}» не является каталогом")
        return parts, node

    def parent_directory(self, parts):
        """Найти родителя по непустому каноническому пути."""
        _, directory = self.resolve_directory("/" + "/".join(parts[:-1]), ())
        return directory

    def move_target(self, destination, cwd, source_parts):
        """Найти конечный путь, учитывая существующий каталог назначения."""
        try:
            parts, node = self.resolve(destination, cwd)
        except PathNotFound as error:
            parent, separator, name = destination.rpartition("/")
            if name in ("", ".", ".."):
                message = f"назначение «{destination}» не найдено"
                raise ShellError(message) from error
            parent_path = parent or ("/" if separator else ".")
            parent_parts, _ = self.resolve_directory(parent_path, cwd)
            return (*parent_parts, name)
        if parts == source_parts:
            raise ShellError("источник и назначение совпадают")
        if isinstance(node, DirectoryNode):
            return (*parts, source_parts[-1])
        return parts

    def move(self, source, destination, cwd):
        """Переместить узел после всех проверок и вернуть новый cwd."""
        source_parts, node = self.resolve(source, cwd)
        if not source_parts:
            raise ShellError("корень VFS перемещать нельзя")
        target_parts = self.move_target(destination, cwd, source_parts)
        if source_parts == target_parts:
            raise ShellError("источник и назначение совпадают")
        depth = len(source_parts)
        if target_parts[:depth] == source_parts:
            raise ShellError("каталог нельзя переместить в свой подкаталог")
        source_parent = self.parent_directory(source_parts)
        target_parent = self.parent_directory(target_parts)
        target_name = target_parts[-1]
        check_replacement(node, target_parent.children.get(target_name))
        target_parent.children[target_name] = node
        del source_parent.children[source_parts[-1]]
        if cwd[:depth] == source_parts:
            return (*target_parts, *cwd[depth:])
        return cwd


def check_replacement(source, target):
    """Проверить совместимость типов и пустоту заменяемого каталога."""
    if target is None:
        return
    if isinstance(source, DirectoryNode) != isinstance(target, DirectoryNode):
        raise ShellError("нельзя заменить файл каталогом или каталог файлом")
    if isinstance(target, DirectoryNode) and target.children:
        raise ShellError("каталог назначения не пуст")

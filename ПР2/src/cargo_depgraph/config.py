"""Read and validate the dependency graph INI file."""

import configparser
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from .errors import ConfigError

ROOT = Path(__file__).resolve().parents[2]
SECTION = "dependency_graph"
DEFAULT_URL = "https://index.crates.io/"
TEST_VERSION = "1.0.0"
DEFAULTS = {
    "test_mode": "false",
    "output_file": "graph.png",
    "ascii_tree": "false",
}
KEYS = {*DEFAULTS, "package_name", "package_version", "repository_url"}
NUMBER = r"(?:0|[1-9][0-9]*)"
PRERELEASE = rf"(?:{NUMBER}|[0-9]*[A-Za-z-][0-9A-Za-z-]*)"
VERSION = re.compile(
    rf"{NUMBER}\.{NUMBER}\.{NUMBER}"
    rf"(?:-{PRERELEASE}(?:\.{PRERELEASE})*)?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
)


@dataclass(frozen=True)
class Config:
    """Hold validated settings for a run."""

    package_name: str
    repository_url: str
    test_mode: bool
    package_version: str
    output_file: str
    ascii_tree: bool


def read_ini(path: Path) -> dict[str, str]:
    """Read the single supported INI section without interpolation."""
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str
    parser.default_section = ""
    try:
        with (ROOT / path).open(encoding="utf-8") as source:
            parser.read_file(source)
    except (OSError, UnicodeError, configparser.Error) as error:
        raise ConfigError(f"{path}: {error}") from error
    if parser.sections() != [SECTION] or parser.defaults():
        raise ConfigError(f"ожидается одна секция [{SECTION}]")
    values = dict(parser[SECTION])
    unknown = values.keys() - KEYS
    if unknown:
        raise ConfigError(f"неизвестный ключ: {min(unknown)}")
    for key, value in values.items():
        if not value:
            raise ConfigError(f"{key}: пустое значение")
    return DEFAULTS | values


def read_bool(value: str, key: str) -> bool:
    """Parse a case-insensitive true or false literal."""
    normalized = value.lower()
    if normalized not in {"true", "false"}:
        raise ConfigError(f"{key}: ожидается true или false")
    return normalized == "true"


def validate_url(value: str) -> str:
    """Normalize and validate a Cargo index URL."""
    url = value.removeprefix("sparse+")
    try:
        parsed = urlsplit(url)
        parsed.port
        valid = parsed.scheme in {"http", "https"} and parsed.hostname
    except ValueError:
        valid = False
    if not valid or any(char.isspace() for char in url):
        raise ConfigError("repository_url: ожидается HTTP/HTTPS URL с хостом")
    if parsed.query or parsed.fragment:
        raise ConfigError("repository_url: запросы и фрагменты недопустимы")
    return url


def validate_repository(value: str | None, test_mode: bool) -> str:
    """Check that the configured index or fixture is accessible."""
    if not test_mode:
        return validate_url(value if value is not None else DEFAULT_URL)
    if value is None:
        raise ConfigError("repository_url: укажите путь к JSON-файлу")
    path = ROOT / value
    if path.suffix.lower() != ".json" or not path.is_file():
        raise ConfigError(f"repository_url: JSON-файл недоступен: {value}")
    try:
        with path.open("rb"):
            pass
    except (OSError, ValueError) as error:
        raise ConfigError(f"repository_url: {error}") from error
    return value


def validate_output(value: str) -> str:
    """Require a PNG filename confined to the output directory."""
    if (
        not value.endswith(".png")
        or value == ".png"
        or any(part in value for part in ("/", "\\", "..", "\0"))
    ):
        raise ConfigError("output_file: ожидается имя PNG без пути")
    return value


def load_config(path: Path) -> Config:
    """Read the six settings and apply mode-specific validation."""
    values = read_ini(path)
    test_mode = read_bool(values["test_mode"], "test_mode")
    name = values.get("package_name", "")
    pattern = r"[A-Z]" if test_mode else r"[A-Za-z0-9_-]+"
    if re.fullmatch(pattern, name) is None:
        raise ConfigError(f"package_name: ожидается имя формата {pattern}")
    version = values.get("package_version", "")
    if VERSION.fullmatch(version) is None:
        raise ConfigError("package_version: ожидается полная версия SemVer")
    if test_mode and version != TEST_VERSION:
        raise ConfigError(f"package_version: в тестовом режиме {TEST_VERSION}")
    return Config(
        name,
        validate_repository(values.get("repository_url"), test_mode),
        test_mode,
        version,
        validate_output(values["output_file"]),
        read_bool(values["ascii_tree"], "ascii_tree"),
    )

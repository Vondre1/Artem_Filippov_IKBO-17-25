"""Parse SemVer versions and match Cargo dependency requirements."""

import re
from dataclasses import dataclass

from .errors import SemVerError

ZERO = 0
MAX_CORE_COMPONENT = (1 << 64) - 1
MINOR_PARTS = 2
FULL_PARTS = 3
NUMBER = r"(?:0|[1-9][0-9]*)"
PRERELEASE = rf"(?:{NUMBER}|[0-9]*[A-Za-z-][0-9A-Za-z-]*)"
SUFFIX = (
    rf"(?:-(?P<pre>{PRERELEASE}(?:\.{PRERELEASE})*))?"
    r"(?:\+(?P<build>[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
)
VERSION = re.compile(rf"(?P<core>{NUMBER}\.{NUMBER}\.{NUMBER}){SUFFIX}")
COMPARATOR = re.compile(
    rf"(?P<op>>=|<=|[=<>~^])? *(?P<core>{NUMBER}(?:\.{NUMBER}){{0,2}})"
    rf"(?:(?P<wildcard>\.[*xX])|{SUFFIX})"
)
WILDCARDS = {"*", "x", "X"}


def parse_core(text: str) -> tuple[int, ...]:
    """Parse Cargo's unsigned 64-bit version components."""
    try:
        parts = tuple(map(int, text.split(".")))
    except ValueError as error:
        raise SemVerError(f"Недопустимый номер версии: {text!r}") from error
    if max(parts) > MAX_CORE_COMPONENT:
        raise SemVerError(f"Слишком большой номер версии: {text!r}")
    return parts


def prerelease_key(pre: str | None) -> tuple:
    """Rank numeric identifiers before text and releases after prereleases."""
    if pre is None:
        return (True, ())
    identifiers = tuple(
        (False, len(part), part) if part.isdecimal() else (True, part)
        for part in pre.split(".")
    )
    return (False, identifiers)


@dataclass(frozen=True)
class Version:
    """Hold an exact version and its SemVer precedence."""

    text: str
    core: tuple[int, ...]
    prerelease: str | None

    @classmethod
    def parse(cls, text: str) -> "Version":
        """Parse a complete version with optional prerelease and build data."""
        match = VERSION.fullmatch(text)
        if match is None:
            raise SemVerError(f"Недопустимая версия SemVer: {text!r}")
        return cls(text, parse_core(match["core"]), match["pre"])

    @property
    def precedence(self) -> tuple:
        """Return a sortable key that ignores the build metadata."""
        return (self.core, prerelease_key(self.prerelease))


@dataclass(frozen=True)
class Comparator:
    """Hold one restriction within a comma-separated requirement."""

    operator: str
    core: tuple[int, ...]
    prerelease: str | None

    def matches(self, version: Version) -> bool:
        """Match a version before checking prerelease eligibility."""
        prefix = version.core[:len(self.core)]
        pre = prerelease_key(version.prerelease)
        bound = prerelease_key(self.prerelease)
        exact = prefix == self.core and pre == bound
        if self.operator in {"^", "~"}:
            return self.compatible(version)
        if self.operator in {"=", "*"}:
            return exact
        if exact:
            return self.operator in {">=", "<="}
        return self.ordered_match(prefix, pre, bound)

    def ordered_match(self, prefix: tuple, pre: tuple, bound: tuple) -> bool:
        """Handle strict inequalities between unequal comparator operands."""
        if self.operator in {">", ">="}:
            return prefix > self.core or self.same_core(prefix) and pre > bound
        return prefix < self.core or self.same_core(prefix) and pre < bound

    def same_core(self, prefix: tuple[int, ...]) -> bool:
        """Check equality at full precision for prerelease comparisons."""
        return len(self.core) == FULL_PARTS and prefix == self.core

    def compatible(self, version: Version) -> bool:
        """Constrain the compatible range and apply its lower bound."""
        size = min(len(self.core), MINOR_PARTS)
        if self.operator == "^":
            for size, component in enumerate(self.core, start=1):
                if component != ZERO:
                    break
        if version.core[:size] != self.core[:size]:
            return False
        prefix = version.core[:len(self.core)]
        if self.operator == "^" and len(self.core) < FULL_PARTS:
            return prefix >= self.core
        return (prefix, prerelease_key(version.prerelease)) >= (
            self.core, prerelease_key(self.prerelease)
        )


def parse_comparator(text: str) -> Comparator:
    """Parse a single numeric comparator with Cargo shorthand."""
    match = COMPARATOR.fullmatch(text.strip())
    if match is None:
        raise SemVerError(f"Недопустимое требование Cargo: {text!r}")
    core = parse_core(match["core"])
    operator = match["op"]
    if match["wildcard"]:
        if operator or len(core) == FULL_PARTS:
            raise SemVerError(f"Недопустимое требование Cargo: {text!r}")
        operator = "*"
    if (match["pre"] or match["build"]) and len(core) != FULL_PARTS:
        raise SemVerError(f"Недопустимое требование Cargo: {text!r}")
    return Comparator(operator or "^", core, match["pre"])


@dataclass(frozen=True)
class Requirement:
    """Represent the intersection of Cargo version constraints."""

    comparators: tuple[Comparator, ...]

    @classmethod
    def parse(cls, text: str) -> "Requirement":
        """Parse a wildcard or comma-separated conjunction."""
        if text.strip() in WILDCARDS:
            return cls(())
        return cls(tuple(map(parse_comparator, text.split(","))))

    def matches(self, version: Version) -> bool:
        """Require all comparators and an explicit prerelease opt-in."""
        if not all(item.matches(version) for item in self.comparators):
            return False
        return version.prerelease is None or any(
            item.prerelease is not None and item.core == version.core
            for item in self.comparators
        )

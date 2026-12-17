"""Check precedence and Cargo version requirement semantics."""

import unittest

from cargo_depgraph.errors import SemVerError
from cargo_depgraph.semver import Requirement, Version


class VersionTests(unittest.TestCase):
    """Cover syntax and precedence of exact versions."""

    def test_numeric_precedence(self):
        """Order core numbers numerically."""
        self.assertLess(
            Version.parse("1.2.9").precedence,
            Version.parse("1.2.10").precedence,
        )

    def test_prerelease_precedence(self):
        """Apply SemVer identifier ordering and release precedence."""
        ordered = (
            "1.0.0-alpha", "1.0.0-alpha.1", "1.0.0-alpha.beta",
            "1.0.0-beta", "1.0.0-beta.2", "1.0.0-beta.11",
            "1.0.0-rc.1", "1.0.0",
        )
        keys = [Version.parse(text).precedence for text in ordered]
        self.assertEqual(keys, sorted(keys))

    def test_build_metadata(self):
        """Accept metadata without using it to compare precedence."""
        first = Version.parse("1.2.3+05")
        second = Version.parse("1.2.3+other")
        self.assertNotEqual(first, second)
        self.assertEqual(first.precedence, second.precedence)

    def test_bad_versions(self):
        """Reject malformed core numbers and suffixes."""
        for text in ("v1.0.0", "1.2", "1.01.0", "1.2.3-00", "1.2.3+", "1.2.3-"):
            with self.subTest(text=text), self.assertRaises(SemVerError):
                Version.parse(text)

    def test_u64_limit(self):
        """Reject a component outside Cargo's integer range."""
        with self.assertRaises(SemVerError):
            Version.parse("18446744073709551616.0.0")


class RequirementTests(unittest.TestCase):
    """Cover each supported comparator and prerelease eligibility."""

    def check_range(self, requirement, accepted, rejected):
        """Check release candidates on both sides of a range."""
        parsed = Requirement.parse(requirement)
        for text in accepted:
            with self.subTest(requirement=requirement, accepted=text):
                self.assertTrue(parsed.matches(Version.parse(text)))
        for text in rejected:
            with self.subTest(requirement=requirement, rejected=text):
                self.assertFalse(parsed.matches(Version.parse(text)))

    def test_exact(self):
        """Match one release while ignoring build metadata."""
        self.check_range(
            "=1.2.3+local", ["1.2.3", "1.2.3+other"], ["1.2.4", "1.2.3-rc"]
        )

    def test_default_caret(self):
        """Treat a bare version as a caret requirement."""
        self.check_range("1.2.3", ["1.2.3", "1.9.0"], ["1.2.2", "2.0.0"])

    def test_caret_major(self):
        """Allow updates under a nonzero major number."""
        self.check_range("^2.1", ["2.1.0", "2.9.0"], ["2.0.9", "3.0.0"])

    def test_caret_zero_minor(self):
        """Keep the minor fixed under a zero major number."""
        self.check_range("^0.2.3", ["0.2.3", "0.2.9"], ["0.2.2", "0.3.0"])

    def test_caret_zero_patch(self):
        """Keep the patch fixed when both leading numbers are zero."""
        self.check_range("^0.0.3", ["0.0.3"], ["0.0.2", "0.0.4"])

    def test_caret_partial_zero(self):
        """Respect the stated precision for abbreviated zero versions."""
        self.check_range("^0", ["0.0.1", "0.8.1"], ["1.0.0"])
        self.check_range("^0.0", ["0.0.1", "0.0.9"], ["0.1.0"])

    def test_tilde(self):
        """Allow patch increments and honor the lower bound."""
        self.check_range("~1.2.3", ["1.2.3", "1.2.9"], ["1.2.2", "1.3.0"])

    def test_tilde_partial(self):
        """Limit an abbreviated tilde to the supplied prefix."""
        self.check_range("~1", ["1.0.0", "1.9.0"], ["2.0.0"])
        self.check_range("~1.2", ["1.2.0"], ["1.3.0"])

    def test_minor_wildcard(self):
        """Match any patch under a fixed minor."""
        self.check_range("1.2.*", ["1.2.0", "1.2.9"], ["1.3.0"])

    def test_major_wildcard(self):
        """Match any minor and patch under a fixed major."""
        self.check_range("1.*", ["1.0.0", "1.8.9"], ["2.0.0"])

    def test_star(self):
        """Match releases and skip prereleases by default."""
        self.check_range("*", ["0.0.0", "9.0.0"], ["9.0.1-alpha"])

    def test_conjunction(self):
        """Apply comma-separated constraints together."""
        self.check_range(">= 1.2, <2", ["1.2.0", "1.9.0"], ["1.1.9", "2.0.0"])

    def test_inequalities(self):
        """Apply strict and inclusive version bounds."""
        self.check_range(
            ">1.2.3, <=1.2.5", ["1.2.4", "1.2.5"], ["1.2.3", "1.2.6"]
        )

    def test_partial_inequalities(self):
        """Compare partial inequalities at their stated precision."""
        self.check_range(
            ">1.2, <=1.4", ["1.3.0", "1.4.99"], ["1.2.99", "1.5.0"]
        )

    def test_prerelease(self):
        """Require a prerelease on the same core to opt into prereleases."""
        self.check_range(
            ">=1.2.3-beta.2, <2",
            ["1.2.3-beta.11", "1.2.3", "1.3.0"],
            ["1.2.3-beta.1", "1.3.0-beta"],
        )

    def test_partial_caret_with_prerelease(self):
        """Let the full comparator enable compatible prereleases."""
        self.check_range(
            "^1.2, >=1.2.3-beta", ["1.2.3-rc", "1.2.3"], ["1.3.0-beta"]
        )

    def test_malformed_requirement(self):
        """Reject unsupported and malformed comparator syntax."""
        for text in ("", "1 || 2", "1.0,", "=>1", "~*", "1.2.3.*", "1.2-rc"):
            with self.subTest(text=text), self.assertRaises(SemVerError):
                Requirement.parse(text)

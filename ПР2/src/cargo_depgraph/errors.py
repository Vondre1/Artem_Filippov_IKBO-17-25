"""Errors that can be presented without a traceback."""


class ConfigError(ValueError):
    """Report invalid configuration."""


class GraphError(ValueError):
    """Report a failure while obtaining or presenting the graph."""


class RepositoryError(GraphError):
    """Report invalid metadata or a failed package lookup."""


class SemVerError(RepositoryError):
    """Report an invalid version or dependency requirement."""

"""mc-log-doctor: turn a Minecraft server log into a short, actionable report."""

__version__ = "0.1.0"

from .analyzer import Finding, Report, analyze  # noqa: E402,F401
from .parser import Entry, parse_lines  # noqa: E402,F401

__all__ = ["Entry", "Finding", "Report", "analyze", "parse_lines", "__version__"]

"""Parse Minecraft server logs into entries.

Supported header styles:

* Paper / Spigot:      ``[12:00:01 INFO]: message``
* Vanilla / Forge:     ``[12:00:01] [Server thread/INFO]: message``
* Newer Paper / Log4j: ``[07Dec2026 12:00:01.123] [Server thread/INFO] [pkg.Class/]: message``

Any line that is not a header (stack-trace lines, thread dumps, ...) is attached
to the entry above it as a continuation line.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable, Iterator, List

_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

_VANILLA = re.compile(
    r"^\[(?:\d{2}[A-Za-z]{3}\d{4} )?(?P<time>\d{2}:\d{2}:\d{2})(?:\.\d+)?\] "
    r"\[(?P<thread>[^/\]]+)/(?P<level>[A-Z]+)\](?: \[[^\]]*\])?: ?(?P<msg>.*)$"
)
_PAPER = re.compile(
    r"^\[(?P<time>\d{2}:\d{2}:\d{2}) (?P<level>[A-Z]+)\]: ?(?P<msg>.*)$"
)


@dataclass
class Entry:
    """One log record plus any continuation lines (usually a stack trace)."""

    line_no: int
    time: str
    level: str
    thread: str
    message: str
    extra: List[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join([self.message, *self.extra])


def parse_lines(lines: Iterable[str]) -> Iterator[Entry]:
    """Yield :class:`Entry` objects from an iterable of raw log lines."""
    current = None
    for line_no, raw in enumerate(lines, 1):
        line = _ANSI.sub("", raw.rstrip("\r\n"))
        match = _VANILLA.match(line) or _PAPER.match(line)
        if match:
            if current is not None:
                yield current
            groups = match.groupdict()
            current = Entry(
                line_no=line_no,
                time=groups["time"],
                level=groups["level"],
                thread=groups.get("thread") or "",
                message=groups["msg"],
            )
        elif current is not None:
            current.extra.append(line)
        # Lines before the first header carry no usable context; skip them.
    if current is not None:
        yield current

"""Analyze parsed log entries and produce a :class:`Report`."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Tuple  # noqa: F401

from .parser import Entry, parse_lines

SEVERITY_ORDER = {"error": 0, "warning": 1, "info": 2}

# --- plugin attribution ---------------------------------------------------

_EVENT = re.compile(r"Could not pass event \S+ to (?P<plugin>\S+) v\S+")
_ENABLING = re.compile(r"Error occurred while (?:enabling|disabling) (?P<plugin>\S+) v\S+")
_LOADING = re.compile(r"Could not load '(?:[^'/]*/)*(?P<jar>[^'/]+?)\.jar'")
_JAR_FRAME = re.compile(r"\[(?P<jar>[^\]]+?)\.jar:[^\]]*\]")
_PREFIX = re.compile(r"^\[(?P<plugin>[A-Za-z0-9_.\-]+)\] ")
_VERSION_SUFFIX = re.compile(r"[-_ ]v?\d[\w.\-+]*$")

# Jars that are the server itself or its libraries, not a plugin.
_NOT_PLUGINS = ("paper", "spigot", "bukkit", "craftbukkit", "purpur", "folia",
                "pufferfish", "server", "minecraft", "libraries", "log4j", "gson")


def _plugin_from_jar(jar: str) -> Optional[str]:
    name = _VERSION_SUFFIX.sub("", jar)
    if not name or name.lower().startswith(_NOT_PLUGINS):
        return None
    return name


def attribute_plugin(entry: Entry) -> Optional[str]:
    """Best-effort guess at which plugin an entry belongs to."""
    for pattern in (_EVENT, _ENABLING):
        match = pattern.search(entry.message)
        if match:
            return match.group("plugin")
    match = _LOADING.search(entry.message)
    if match:
        return _plugin_from_jar(match.group("jar"))
    for line in entry.extra:
        match = _JAR_FRAME.search(line)
        if match:
            plugin = _plugin_from_jar(match.group("jar"))
            if plugin:
                return plugin
    match = _PREFIX.match(entry.message)
    if match and entry.level in ("WARN", "ERROR", "FATAL"):
        return match.group("plugin")
    return None


# --- exceptions -----------------------------------------------------------

_EXC_LINE = re.compile(
    r"^(?:Caused by: )?(?P<cls>(?:[A-Za-z_$][\w$]*\.)+[A-Za-z_$][\w$]*"
    r"(?:Exception|Error|Throwable))(?::\s*(?P<msg>.*))?$"
)
_FRAME = re.compile(r"^\s+at (?P<frame>\S+\(.*?\))")


def _exceptions(entry: Entry) -> List[Tuple[str, str]]:
    found = []
    for line in [entry.message, *entry.extra]:
        match = _EXC_LINE.match(line.strip())
        if match:
            found.append((match.group("cls"), (match.group("msg") or "").strip()))
    return found


def _top_frame(entry: Entry) -> str:
    for line in entry.extra:
        match = _FRAME.match(line)
        if match and not match.group("frame").startswith(("java.", "jdk.", "sun.")):
            return match.group("frame")
    return ""


# --- known problems -------------------------------------------------------


@dataclass(frozen=True)
class Rule:
    pattern: re.Pattern
    severity: str
    title: str
    advice: str


RULES: List[Rule] = [
    Rule(re.compile(r"Unknown dependency (?P<dep>\w[\w\-]*)"), "error",
         "Missing dependency: {dep}",
         "Install {dep}, or remove the plugin that requires it."),
    Rule(re.compile(r"Error occurred while enabling (?P<name>\S+)"), "error",
         "Plugin failed to enable: {name}",
         "Check the root cause shown here. A broken config.yml or a missing dependency is the usual reason."),
    Rule(re.compile(r"Could not load '(?:[^'/]*/)*(?P<name>[^'/]+)'"), "error",
         "Plugin failed to load: {name}",
         "Usually a corrupt jar, a missing dependency, or a plugin built for a different server version."),
    Rule(re.compile(r"Failed to bind to port|Address already in use"), "error",
         "Server port already in use",
         "Another process, or a second copy of the server, holds the port. Stop it or change server-port in server.properties."),
    Rule(re.compile(r"You need to agree to the EULA"), "error",
         "EULA not accepted", "Set eula=true in eula.txt."),
    Rule(re.compile(r"UnsupportedClassVersionError|Unsupported class file major version"), "error",
         "Java version mismatch",
         "A jar was compiled for a newer Java than the one running the server. Compare `java -version` with the plugin's requirement."),
    Rule(re.compile(r"java\.lang\.OutOfMemoryError"), "error",
         "Out of memory",
         "Raise -Xmx, or look for a plugin that leaks memory."),
    Rule(re.compile(r"The server has stopped responding|A single server tick took"), "error",
         "Watchdog: main thread was blocked",
         "Something blocked the main thread. The thread dump under this message usually names the culprit."),
    Rule(re.compile(r"Ambiguous plugin name"), "warning",
         "Two plugins share a name",
         "Remove the duplicate jar from the plugins folder."),
    Rule(re.compile(r"SERVER IS RUNNING IN OFFLINE/INSECURE MODE"), "warning",
         "Server is in offline mode",
         "Players are not authenticated. Only expected behind a proxy such as Velocity or BungeeCord."),
]

_LAG = re.compile(r"Can't keep up! .*?Running (?P<ms>\d+)ms or (?P<ticks>\d+) ticks behind")
_SERVER = re.compile(r"This server is running (?P<server>.+)")
_MC_VERSION = re.compile(r"Starting minecraft server version (?P<version>\S+)")
_NORMALIZE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|\d+")


# --- results --------------------------------------------------------------


@dataclass
class Finding:
    severity: str
    title: str
    advice: str = ""
    count: int = 0
    plugin: Optional[str] = None
    first_line: int = 0
    last_line: int = 0
    detail: str = ""
    kind: str = "rule"


@dataclass
class Report:
    server: Optional[str] = None
    first_time: Optional[str] = None
    last_time: Optional[str] = None
    entries: int = 0
    levels: Dict[str, int] = field(default_factory=dict)
    lag_events: int = 0
    lag_worst_ms: int = 0
    findings: List[Finding] = field(default_factory=list)

    @property
    def has_errors(self) -> bool:
        return any(f.severity == "error" for f in self.findings)


def _record(table: Dict[str, Finding], key: str, entry: Entry, make) -> None:
    finding = table.get(key)
    if finding is None:
        finding = table[key] = make()
        finding.first_line = entry.line_no
    finding.count += 1
    finding.last_line = entry.line_no


def analyze(lines: Iterable[str], min_repeat: int = 5) -> Report:
    """Analyze raw log lines and return a :class:`Report`."""
    report = Report()
    levels: Counter = Counter()
    mc_version: Optional[str] = None
    table: Dict[str, Finding] = {}
    # normalized warning -> [count, first line, last line, sample message]
    warnings: Dict[str, list] = {}

    for entry in parse_lines(lines):
        report.entries += 1
        levels[entry.level] += 1
        report.first_time = report.first_time or entry.time
        report.last_time = entry.time

        match = _SERVER.search(entry.message)
        if match and report.server is None:
            report.server = match.group("server")
        match = _MC_VERSION.search(entry.message)
        if match and mc_version is None:
            mc_version = "Minecraft " + match.group("version")

        lag = _LAG.search(entry.message)
        if lag:
            report.lag_events += 1
            report.lag_worst_ms = max(report.lag_worst_ms, int(lag.group("ms")))
            continue

        text = entry.text
        plugin = attribute_plugin(entry)
        excs = _exceptions(entry)
        root = excs[-1] if excs else None
        detail = ""
        if root:
            detail = root[0].rsplit(".", 1)[-1] + (": " + root[1] if root[1] else "")
            frame = _top_frame(entry)
            if frame:
                detail += "  (at " + frame + ")"

        matched = False
        for rule in RULES:
            match = rule.pattern.search(text)
            if not match:
                continue
            fields = {k: v for k, v in match.groupdict().items() if v}
            title = rule.title.format(**fields)
            advice = rule.advice.format(**fields)
            _record(table, "rule:" + title, entry,
                    lambda: Finding(rule.severity, title, advice, plugin=plugin,
                                    detail=detail, kind="rule"))
            matched = True
            break
        if matched:
            continue

        if root:
            cls = root[0].rsplit(".", 1)[-1]
            title = cls + (" in " + plugin if plugin else "")
            severity = "error" if entry.level in ("ERROR", "FATAL") else "warning"
            _record(table, "exc:" + title, entry,
                    lambda: Finding(severity, title,
                                    "Full stack trace starts at log line {}.".format(entry.line_no),
                                    plugin=plugin, detail=detail, kind="exception"))
            continue

        if entry.level == "WARN":
            key = _NORMALIZE.sub("#", entry.message)[:140]
            seen = warnings.setdefault(key, [0, entry.line_no, entry.line_no, entry.message])
            seen[0] += 1
            seen[2] = entry.line_no

    if report.lag_events:
        table["lag"] = Finding(
            "warning",
            "Server overloaded ({} \"Can't keep up\" warnings, worst {} ms behind)".format(
                report.lag_events, report.lag_worst_ms),
            "Profile it with a tool such as spark to see what is using the tick time.",
            count=report.lag_events, kind="lag")

    for key, (count, first, last, sample) in warnings.items():
        if count >= min_repeat:
            table["warn:" + key] = Finding(
                "info", "Repeated warning: " + sample[:100],
                "This warning (ignoring numbers) appeared {} times and may bury other output.".format(count),
                count=count, first_line=first, last_line=last, kind="repeated")

    report.server = report.server or mc_version
    report.levels = dict(levels)
    report.findings = sorted(
        table.values(),
        key=lambda f: (SEVERITY_ORDER.get(f.severity, 9), -f.count, f.first_line))
    return report

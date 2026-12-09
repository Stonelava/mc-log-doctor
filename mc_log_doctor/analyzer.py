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
_TASK = re.compile(r"Plugin (?P<plugin>\S+) v\S+ generated an exception while executing task")
_COMMAND = re.compile(r"executing command '[^']*' in plugin (?P<plugin>\S+) v\S+")
_DEP_TARGET = re.compile(r"Please download and install these plugins to run '(?P<plugin>[^']+)'")
# Paper uses forward slashes; Spigot and Paper on Windows log backslashes.
_LOADING = re.compile(r"Could not load (?:plugin )?'(?:[^']*[/\\])?(?P<jar>[^'/\\]+?)\.jar'")
# "~[MyPlugin-1.0.jar:?]" in stack traces, "MyPlugin-1.0.jar//com.x.Y" in watchdog dumps.
_JAR_FRAMES = (
    re.compile(r"\[(?P<jar>[^\]\[:]+?)\.jar:[^\]]*\]"),
    re.compile(r"(?:^|\s)(?P<jar>[^\s/\[\]]+?)\.jar//"),
)
_PREFIX = re.compile(r"^\[(?P<plugin>[A-Za-z0-9_\-]+)\] ")
_VERSION_SUFFIX = re.compile(r"[-_ ]v?\d[\w.\-+]*$")

# Jars that are the server itself, not a plugin (compared after the version is stripped).
_SERVER_JARS = {"paper", "paper-api", "paper-server", "spigot", "spigot-api", "bukkit",
                "craftbukkit", "purpur", "purpur-api", "folia", "folia-api", "pufferfish",
                "pufferfish-api", "patched", "server", "minecraft-server", "libraries"}
# Libraries the server ships; matched as the whole name or the name followed by "-".
_LIBRARIES = ("netty", "guava", "gson", "log4j", "slf4j", "commons", "datafixerupper",
              "brigadier", "authlib", "fastutil", "jopt-simple", "jline", "asm", "snakeyaml",
              "adventure", "examination", "sqlite-jdbc", "mysql-connector", "mariadb-java-client",
              "h2", "hikaricp", "jna", "oshi-core", "kotlin-stdlib", "configurate")
# [Prefix] names that are server components, not plugins.
_NOT_PLUGIN_PREFIXES = {"modernpluginloadingstrategy", "legacypluginloadingstrategy",
                        "plugininitializermanager", "bootstrap",
                        "stdout", "stderr", "server", "tickregions", "spigot", "paper", "folia"}

_JDK = ("java.", "jdk.", "sun.", "javax.", "com.sun.")
_SERVER_CODE = ("net.minecraft.", "org.bukkit.", "io.papermc.", "com.destroystokyo.",
                "org.spigotmc.", "com.mojang.", "io.netty.", "ca.spigotmc.", "co.aikar.timings.")


def _plugin_from_jar(jar: str) -> Optional[str]:
    name = _VERSION_SUFFIX.sub("", jar.strip())
    lower = name.lower()
    if not name or lower in _SERVER_JARS or lower.startswith("minecraft_server"):
        return None
    if any(lower == lib or lower.startswith(lib + "-") for lib in _LIBRARIES):
        return None
    return name


def _plugin_in_line(line: str) -> Optional[str]:
    for pattern in _JAR_FRAMES:
        for match in pattern.finditer(line):
            plugin = _plugin_from_jar(match.group("jar"))
            if plugin:
                return plugin
    return None


def attribute_plugin(entry: Entry) -> Optional[str]:
    """Best-effort guess at which plugin an entry belongs to."""
    for pattern in (_EVENT, _ENABLING, _TASK):
        match = pattern.search(entry.message)
        if match:
            return match.group("plugin")
    text = entry.text
    for pattern in (_COMMAND, _DEP_TARGET):
        match = pattern.search(text)
        if match:
            return match.group("plugin")
    match = _LOADING.search(entry.message)
    if match:
        return _plugin_from_jar(match.group("jar"))
    for line in entry.extra:
        plugin = _plugin_in_line(line)
        if plugin:
            return plugin
    match = _PREFIX.match(entry.message)
    if (match and entry.level in ("WARN", "ERROR", "FATAL")
            and match.group("plugin").lower() not in _NOT_PLUGIN_PREFIXES):
        return match.group("plugin")
    return None


# --- exceptions -----------------------------------------------------------

_EXC_LINE = re.compile(
    r"^(?:Caused by: )?(?P<cls>(?:[A-Za-z_$][\w$]*\.)+[A-Za-z_$][\w$]*"
    r"(?:Exception|Error|Throwable))(?::\s*(?P<msg>.*))?$"
)
_FRAME = re.compile(r"^\s+at (?:[^\s/]+//)?(?P<frame>\S+\(.*?\))")


def _exceptions(entry: Entry) -> List[Tuple[str, str]]:
    found = []
    for line in [entry.message, *entry.extra]:
        match = _EXC_LINE.match(line.strip())
        if match:
            found.append((match.group("cls"), (match.group("msg") or "").strip()))
    return found


def _top_frame(entry: Entry) -> str:
    """The most useful frame: the first one in a plugin jar, else the first that
    is not JDK, server or library code. Server-only traces return ""."""
    fallback = ""
    for line in entry.extra:
        match = _FRAME.match(line)
        if not match:
            continue
        frame = match.group("frame")
        if _plugin_in_line(line):
            return frame
        if not fallback and not frame.startswith(_JDK + _SERVER_CODE):
            fallback = frame
    return fallback


# --- known problems -------------------------------------------------------


@dataclass(frozen=True)
class Rule:
    pattern: re.Pattern
    severity: str
    title: str
    advice: str
    blame: bool = True  # attach the plugin found in the stack trace


RULES: List[Rule] = [
    # Root causes come first: the first rule that matches an entry wins, and a
    # specific cause is more useful than "plugin failed to load".
    Rule(re.compile(r"Unknown(?:/missing)? dependency(?: plugins:)? \[?(?P<dep>[\w\-]+(?:, [\w\-]+)*)\]?\."),
         "error", "Missing dependency: {dep}",
         "Install the missing plugin(s): {dep}. Or remove the plugin that needs them."),
    Rule(re.compile(r"class file version (?P<need>\d+)\.\d+\), this version of the Java Runtime "
                    r"only recognizes class file versions up to (?P<have>\d+)"),
         "error", "Plugin needs Java {need_java}, server runs Java {have_java}",
         "Start the server with Java {need_java} or newer, or use a plugin release built for Java {have_java}."),
    Rule(re.compile(r"UnsupportedClassVersionError|Unsupported class file major version"), "error",
         "Java version mismatch",
         "A jar was compiled for a newer Java than the one running the server. Compare `java -version` with the plugin's requirement."),
    Rule(re.compile(r"Unsupported API version (?P<api>[\w.\-]+)"), "error",
         "Plugin built for a newer Minecraft version ({api})",
         "This plugin needs Minecraft {api} or newer. Update the server, or use a plugin release made for your Minecraft version."),
    Rule(re.compile(r"(?:NoClassDefFoundError|ClassNotFoundException|NoSuchMethodError|NoSuchFieldError)\b.*?"
                    r"(?:craftbukkit|net[/.]minecraft[/.]server)[/.](?P<nms>v\d+_\d+_R\d+)"), "error",
         "Plugin built for a different Minecraft version ({nms})",
         "The plugin uses server internals from one Minecraft version ({nms}). Get a release of the plugin built for your server's version."),
    Rule(re.compile(r"java\.lang\.OutOfMemoryError(?:: (?P<kind>[^\n]+))?"), "error",
         "Out of memory",
         "Raise -Xmx, or look for a plugin that leaks memory. The code running when memory ran out is not always what used it up.",
         blame=False),
    Rule(re.compile(r"(?i:failed to bind to port)|Address already in use"), "error",
         "Server port already in use",
         "Another process, or a second copy of the server, holds the port. Stop it or change server-port in server.properties."),
    Rule(re.compile(r"You need to agree to the EULA"), "error",
         "EULA not accepted", "Set eula=true in eula.txt."),
    Rule(re.compile(r"The server has stopped responding|The server has not responded for \d+ seconds"
                    r"|A single server tick took"), "error",
         "Watchdog: main thread was blocked",
         "Something blocked the main thread. The thread dump under this message usually names the culprit.",
         blame=False),
    Rule(re.compile(r"Region #\d+ centered at chunk .* failed to tick"), "error",
         "Folia region crashed while ticking",
         "One region of the world stopped ticking because of the exception shown here. If a plugin is named, check that it supports Folia."),
    Rule(re.compile(r"Error occurred while enabling (?P<name>\S+)"), "error",
         "Plugin failed to enable: {name}",
         "Check the root cause shown here. A broken config.yml or a missing dependency is the usual reason."),
    Rule(re.compile(r"Could not load (?:plugin )?'(?:[^']*[/\\])?(?P<name>[^'/\\]+)'"), "error",
         "Plugin failed to load: {name}",
         "Usually a corrupt jar, a missing dependency, or a plugin built for a different server version."),
    Rule(re.compile(r"Ambiguous plugin name"), "warning",
         "Two plugins share a name",
         "Remove the duplicate jar from the plugins folder."),
    Rule(re.compile(r"SERVER IS RUNNING IN OFFLINE/INSECURE MODE"), "warning",
         "Server is in offline mode",
         "Players are not authenticated. Only expected behind a proxy such as Velocity or BungeeCord."),
    Rule(re.compile(r"^\S+ moved (?:too quickly|wrongly)!"), "info",
         "Players moved too quickly or wrongly",
         "Usually a side effect of server lag, or of a movement cheat. Fix any lag findings first.",
         blame=False),
]

_LAG = re.compile(r"Can't keep up! .*?Running (?P<ms>\d+)ms or (?P<ticks>\d+) ticks behind")
_SERVER = re.compile(r"This server is running (?P<server>.+)")
_MC_VERSION = re.compile(r"Starting minecraft server version (?P<version>\S+)")
# Watchdog thread dumps log one frame per line, e.g. "\t\tMyPlugin-1.0.jar//com.x.Y.z(Y.java:9)".
_DUMP_FRAME = re.compile(r"^\s+(?:[^\s/]*/)*(?P<frame>[\w$.<>]+\([^)]*\))\s*$")
_DUMP_SECTION_END = re.compile(r"^-{10,}$|^Current Thread: ")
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


def _read_dump_line(finding: Finding, message: str, in_server_stack: bool) -> None:
    """Point a watchdog finding at the first plugin frame in the blocked thread."""
    if not in_server_stack or finding.plugin:
        return
    match = _DUMP_FRAME.match(message)
    if not match:
        return
    plugin = _plugin_in_line(message)
    frame = match.group("frame")
    if plugin:
        finding.plugin = plugin
        finding.detail = "blocked in " + frame
        finding.advice = ("The main thread was stuck inside {} when the watchdog fired. "
                          "Database or web requests on the main thread are a common cause; "
                          "report it to the plugin's author with this thread dump.".format(plugin))
    elif not finding.detail and not frame.startswith(_JDK + _SERVER_CODE):
        finding.detail = "blocked in " + frame


def analyze(lines: Iterable[str], min_repeat: int = 5) -> Report:
    """Analyze raw log lines and return a :class:`Report`."""
    report = Report()
    levels: Counter = Counter()
    mc_version: Optional[str] = None
    table: Dict[str, Finding] = {}
    # normalized warning -> [count, first line, last line, sample message]
    warnings: Dict[str, list] = {}
    # While reading a watchdog thread dump: the finding it belongs to, and
    # whether we are inside the stack of the blocked "Server thread".
    dump: Optional[Finding] = None
    in_server_stack = False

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

        if dump is not None:
            # A dump is a run of ERROR lines. It ends at any other level, or at
            # an entry that is a problem of its own (such as the next watchdog warning).
            if (entry.level not in ("ERROR", "FATAL") or _exceptions(entry)
                    or any(rule.pattern.search(entry.text) for rule in RULES)):
                dump = None
            else:
                message = entry.message.strip()
                if message.startswith("Current Thread: "):
                    in_server_stack = message == "Current Thread: Server thread"
                elif _DUMP_SECTION_END.match(message):
                    in_server_stack = False
                else:
                    _read_dump_line(dump, entry.message, in_server_stack)
                continue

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
            for key in ("need", "have"):  # class file version -> Java version
                if key in fields:
                    fields[key + "_java"] = str(int(fields[key]) - 44)
            title = rule.title.format(**fields)
            advice = rule.advice.format(**fields)
            blamed = plugin if rule.blame else None
            key = "rule:{}|{}".format(title, blamed or "")
            _record(table, key, entry,
                    lambda: Finding(rule.severity, title, advice, plugin=blamed,
                                    detail=detail, kind="rule"))
            if rule.title.startswith("Watchdog"):
                dump, in_server_stack = table[key], False
            matched = True
            break
        if matched:
            continue

        if root:
            cls = root[0].rsplit(".", 1)[-1]
            title = cls + (" in " + plugin if plugin else "")
            severity = "error" if entry.level in ("ERROR", "FATAL") else "warning"
            _record(table, "exc:" + title, entry,
                    lambda: Finding(severity, title, plugin=plugin,
                                    detail=detail, kind="exception"))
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

    if report.server and "folia" in report.server.lower():
        for finding in table.values():
            if finding.plugin and finding.detail.startswith("UnsupportedOperationException"):
                finding.advice = ("On Folia this usually means the plugin calls an API that Folia "
                                  "does not allow, such as the Bukkit scheduler. Check that "
                                  "{} supports Folia.".format(finding.plugin))

    report.server = report.server or mc_version
    report.levels = dict(levels)
    report.findings = sorted(
        table.values(),
        key=lambda f: (SEVERITY_ORDER.get(f.severity, 9), -f.count, f.first_line))
    return report

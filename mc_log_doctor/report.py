"""Render a :class:`~mc_log_doctor.analyzer.Report` as text, Markdown or JSON."""

from __future__ import annotations

import json
from dataclasses import asdict
from typing import List

from .analyzer import Report

_TAG = {"error": "ERROR", "warning": "WARN", "info": "INFO"}


def _summary(report: Report) -> List[str]:
    lines = []
    if report.server:
        lines.append("Server: " + report.server)
    if report.first_time:
        counts = ", ".join("{} {}".format(n, lvl.lower())
                           for lvl, n in sorted(report.levels.items()))
        lines.append("Log: {} to {} ({} entries: {})".format(
            report.first_time, report.last_time, report.entries, counts))
    return lines


def _where(finding) -> str:
    where = "line {}".format(finding.first_line)
    if finding.last_line != finding.first_line:
        where += "-{}".format(finding.last_line)
    return where


def _show_plugin(finding) -> bool:
    """Name the plugin unless the title already does."""
    return bool(finding.plugin) and finding.plugin not in finding.title


def format_text(report: Report, top: int = 10) -> str:
    out = ["mc-log-doctor report"] + _summary(report) + [""]
    if not report.findings:
        out.append("No known problems found.")
        return "\n".join(out) + "\n"
    shown = report.findings[:top]
    for f in shown:
        head = "[{}] {}".format(_TAG.get(f.severity, f.severity), f.title)
        if f.kind != "lag":
            head += "  (x{}, {})".format(f.count, _where(f))
        out.append(head)
        if _show_plugin(f):
            out.append("    plugin: " + f.plugin)
        if f.detail:
            out.append("    cause:  " + f.detail)
        if f.advice:
            out.append("    fix:    " + f.advice)
        out.append("")
    hidden = len(report.findings) - len(shown)
    if hidden > 0:
        out.append("... and {} more (use --top to show them)".format(hidden))
    return "\n".join(out).rstrip("\n") + "\n"


def format_markdown(report: Report, top: int = 10) -> str:
    out = ["# mc-log-doctor report", ""]
    out += ["- " + line for line in _summary(report)]
    out.append("")
    if not report.findings:
        out.append("No known problems found.")
        return "\n".join(out) + "\n"
    for f in report.findings[:top]:
        suffix = "" if f.kind == "lag" else " (x{}, {})".format(f.count, _where(f))
        out.append("## {}: {}{}".format(_TAG.get(f.severity, f.severity), f.title, suffix))
        if _show_plugin(f):
            out.append("- **Plugin:** " + f.plugin)
        if f.detail:
            out.append("- **Cause:** `{}`".format(f.detail))
        if f.advice:
            out.append("- **Fix:** " + f.advice)
        out.append("")
    return "\n".join(out).rstrip("\n") + "\n"


def format_json(report: Report, top: int = 10) -> str:
    data = asdict(report)
    data["findings"] = data["findings"][:top]
    return json.dumps(data, indent=2) + "\n"


FORMATS = {"text": format_text, "markdown": format_markdown, "json": format_json}

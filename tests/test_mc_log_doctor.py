import contextlib
import gzip
import io
import json
import tempfile
import unittest
from pathlib import Path

from mc_log_doctor import analyze, parse_lines
from mc_log_doctor.analyzer import Entry, attribute_plugin
from mc_log_doctor.cli import main

FIXTURES = Path(__file__).parent / "fixtures"


def lines(name):
    return (FIXTURES / name).read_text().splitlines(keepends=True)


def titles(report):
    return [f.title for f in report.findings]


class ParserTests(unittest.TestCase):
    def test_paper_header_and_stack_trace_attached(self):
        entries = list(parse_lines(lines("paper_sample.log")))
        enabling = next(e for e in entries if "Error occurred while enabling" in e.message)
        self.assertEqual(enabling.level, "ERROR")
        self.assertEqual(enabling.time, "12:00:08")
        self.assertEqual(len(enabling.extra), 3)

    def test_vanilla_and_dated_headers(self):
        entries = list(parse_lines(lines("vanilla_sample.log")))
        self.assertEqual(entries[1].thread, "Server thread")
        self.assertEqual(entries[1].time, "09:00:02")
        self.assertEqual(entries[-1].message, "Mixed style line still parses")

    def test_ansi_codes_are_stripped(self):
        entries = list(parse_lines(["\x1b[33m[12:00:00 WARN]: careful\x1b[m\n"]))
        self.assertEqual(entries[0].message, "careful")

    def test_text_before_first_header_is_ignored(self):
        self.assertEqual(list(parse_lines(["junk\n", "more junk\n"])), [])


class AttributionTests(unittest.TestCase):
    def entry(self, message, extra=(), level="ERROR"):
        return Entry(1, "00:00:00", level, "", message, list(extra))

    def test_event_pattern(self):
        e = self.entry("Could not pass event PlayerJoinEvent to ChatPlus v1.4")
        self.assertEqual(attribute_plugin(e), "ChatPlus")

    def test_jar_frame_strips_version_and_skips_server_jars(self):
        e = self.entry("boom", [
            "\tat a.b(C.java:1) ~[paper-1.20.4.jar:git-Paper-496]",
            "\tat com.x.Y.z(Y.java:2) ~[CoolPlugin-3.2.1.jar:?]",
        ])
        self.assertEqual(attribute_plugin(e), "CoolPlugin")

    def test_prefix_only_for_warnings_and_errors(self):
        self.assertEqual(attribute_plugin(self.entry("[Foo] bad", level="WARN")), "Foo")
        self.assertIsNone(attribute_plugin(self.entry("[Foo] fine", level="INFO")))


class AnalyzerTests(unittest.TestCase):
    def setUp(self):
        self.report = analyze(lines("paper_sample.log"))

    def test_server_and_summary(self):
        self.assertIn("Paper", self.report.server)
        self.assertEqual(self.report.first_time, "12:00:01")
        self.assertEqual(self.report.levels["ERROR"], 4)

    def test_missing_dependency_found_and_attributed(self):
        finding = next(f for f in self.report.findings if f.title == "Missing dependency: Vault")
        self.assertEqual(finding.severity, "error")
        self.assertEqual(finding.plugin, "BrokenPlugin")

    def test_enable_failure_reports_root_cause(self):
        finding = next(f for f in self.report.findings if f.title == "Plugin failed to enable: Shopkeep")
        self.assertIn("NullPointerException", finding.detail)
        self.assertIn("ShopManager.load", finding.detail)

    def test_exceptions_grouped_by_root_cause_and_plugin(self):
        finding = next(f for f in self.report.findings if f.title == "SQLException in ChatPlus")
        self.assertEqual(finding.count, 2)
        self.assertEqual(finding.first_line, 13)
        self.assertEqual(finding.last_line, 18)

    def test_lag_summarized_once(self):
        self.assertEqual(self.report.lag_events, 2)
        self.assertEqual(self.report.lag_worst_ms, 5123)
        lag = [f for f in self.report.findings if f.kind == "lag"]
        self.assertEqual(len(lag), 1)
        self.assertIn("5123", lag[0].title)

    def test_repeated_warnings_ignore_numbers_and_names_threshold(self):
        report = analyze(lines("paper_sample.log"), min_repeat=5)
        self.assertFalse([f for f in report.findings if f.kind == "repeated"])
        stable = ["[10:00:0{} WARN]: Saved chunk {} slowly\n".format(i, i) for i in range(6)]
        report = analyze(stable, min_repeat=5)
        repeated = [f for f in report.findings if f.kind == "repeated"]
        self.assertEqual(len(repeated), 1)
        self.assertEqual(repeated[0].count, 6)

    def test_errors_sort_before_warnings(self):
        order = [f.severity for f in self.report.findings]
        self.assertEqual(order, sorted(order, key=["error", "warning", "info"].index))

    def test_port_in_use_rule(self):
        report = analyze(lines("vanilla_sample.log"))
        self.assertIn("Server port already in use", titles(report))
        self.assertTrue(report.has_errors)

    def test_clean_log_has_no_findings(self):
        report = analyze(["[12:00:00 INFO]: Done (3s)!\n"])
        self.assertEqual(report.findings, [])
        self.assertFalse(report.has_errors)


class CliTests(unittest.TestCase):
    def run_cli(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(list(argv))
        return code, out.getvalue()

    def test_text_output(self):
        code, out = self.run_cli(str(FIXTURES / "paper_sample.log"))
        self.assertEqual(code, 0)
        self.assertIn("[ERROR] Missing dependency: Vault", out)
        self.assertIn("fix:", out)

    def test_json_output_is_valid(self):
        code, out = self.run_cli("-f", "json", str(FIXTURES / "paper_sample.log"))
        data = json.loads(out)
        self.assertEqual(data["lag_events"], 2)

    def test_markdown_output(self):
        _, out = self.run_cli("-f", "markdown", str(FIXTURES / "paper_sample.log"))
        self.assertTrue(out.startswith("# mc-log-doctor report"))

    def test_fail_on_error_exit_code(self):
        code, _ = self.run_cli("--fail-on-error", str(FIXTURES / "paper_sample.log"))
        self.assertEqual(code, 1)

    def test_top_limits_findings(self):
        _, out = self.run_cli("--top", "1", str(FIXTURES / "paper_sample.log"))
        self.assertIn("more (use --top", out)

    def test_gzip_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "2026-12-07-1.log.gz"
            with gzip.open(path, "wt", encoding="utf-8") as handle:
                handle.write((FIXTURES / "vanilla_sample.log").read_text())
            code, out = self.run_cli("--fail-on-error", str(path))
        self.assertEqual(code, 1)
        self.assertIn("port already in use", out)

    def test_missing_file_returns_2(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = main(["does-not-exist.log"])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()

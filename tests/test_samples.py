"""End-to-end checks against the sample logs in examples/.

The sample logs are synthetic, written by hand to match what Paper, Spigot and
Folia print. Each test pins down one problem a server owner would want named.
"""

import contextlib
import io
import json
import unittest
from pathlib import Path

from mc_log_doctor import analyze
from mc_log_doctor.analyzer import Entry, _plugin_from_jar, attribute_plugin
from mc_log_doctor.cli import main

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def report_for(name):
    with open(EXAMPLES / name, encoding="utf-8") as handle:
        return analyze(handle)


def find(report, title):
    for finding in report.findings:
        if finding.title == title:
            return finding
    raise AssertionError("no finding titled {!r}; got {}".format(
        title, [f.title for f in report.findings]))


class PaperSampleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = report_for("paper-1.21.log")

    def test_server_detected(self):
        self.assertTrue(self.report.server.startswith("Paper version 1.21.4"))

    def test_modern_missing_dependency_message(self):
        # Paper 1.19.4+ and current Spigot: "Unknown/missing dependency plugins: [A, B]".
        finding = find(self.report, "Missing dependency: Vault, ProtocolLib")
        self.assertEqual(finding.plugin, "SkyShops")
        self.assertIn("Vault, ProtocolLib", finding.advice)

    def test_java_version_named_from_class_file_version(self):
        finding = find(self.report, "Plugin needs Java 24, server runs Java 21")
        self.assertEqual(finding.plugin, "ClanWars")
        self.assertEqual(finding.severity, "error")

    def test_plugin_built_against_old_server_internals(self):
        finding = find(self.report, "Plugin built for a different Minecraft version (v1_20_R3)")
        self.assertEqual(finding.plugin, "LegacyHolograms")
        self.assertIn("NmsAdapter", finding.detail)

    def test_event_exception_grouped_and_points_at_plugin_code(self):
        finding = find(self.report, "IllegalArgumentException in ServerTools")
        self.assertEqual(finding.count, 3)
        self.assertIn("InteractListener.onInteract", finding.detail)
        self.assertNotIn("Material.valueOf", finding.detail)

    def test_command_exception_attributed_to_plugin(self):
        finding = find(self.report, "IllegalStateException in ServerTools")
        self.assertIn("missing the 'storage' section", finding.detail)
        self.assertIn("Settings.load", finding.detail)

    def test_paper_watchdog_names_plugin_from_thread_dump(self):
        finding = find(self.report, "Watchdog: main thread was blocked")
        self.assertEqual(finding.count, 2)  # the 10 and 15 second warnings
        self.assertEqual(finding.plugin, "WarpPads")
        self.assertIn("MySqlStorage.loadWarps", finding.detail)

    def test_lag(self):
        self.assertEqual(self.report.lag_events, 3)
        self.assertEqual(self.report.lag_worst_ms, 16234)


class SpigotSampleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = report_for("spigot-1.20.log")

    def test_unsupported_api_version(self):
        finding = find(self.report, "Plugin built for a newer Minecraft version (1.21)")
        self.assertEqual(finding.plugin, "ArenaBrawl")  # Windows path, version stripped

    def test_missing_dependency_with_windows_path(self):
        finding = find(self.report, "Missing dependency: Vault")
        self.assertEqual(finding.plugin, "EconomyBridge")

    def test_no_finding_title_contains_a_path(self):
        for finding in self.report.findings:
            self.assertNotIn("\\", finding.title)

    def test_scheduler_task_exceptions_grouped(self):
        finding = find(self.report, "ConcurrentModificationException in ChatGuard")
        self.assertEqual(finding.count, 4)
        self.assertIn("MuteExpiryTask.run", finding.detail)

    def test_spigot_watchdog_points_at_first_plugin_frame(self):
        finding = find(self.report, "Watchdog: main thread was blocked")
        self.assertIn("WordFilter.rebuildIndex", finding.detail)

    def test_moved_too_quickly_grouped_despite_player_names(self):
        finding = find(self.report, "Players moved too quickly or wrongly")
        self.assertEqual(finding.count, 5)
        self.assertEqual(finding.severity, "info")


class FoliaSampleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = report_for("folia-1.21.log")

    def test_region_tick_failure(self):
        finding = find(self.report, "Folia region crashed while ticking")
        self.assertEqual(finding.count, 2)
        self.assertEqual(finding.plugin, "ArenaDuels")

    def test_folia_hint_for_unsupported_operation(self):
        finding = find(self.report, "Plugin failed to enable: KitPvPCore")
        self.assertIn("Folia", finding.advice)

    def test_server_library_is_never_blamed(self):
        for finding in self.report.findings:
            self.assertFalse((finding.plugin or "").startswith("netty"), finding)
            self.assertNotIn("TickRegionScheduler", finding.plugin or "")


class OutOfMemorySampleTests(unittest.TestCase):
    def test_out_of_memory_is_not_blamed_on_a_plugin(self):
        finding = find(report_for("paper-out-of-memory.log"), "Out of memory")
        self.assertIsNone(finding.plugin)
        self.assertIn("StackCache.snapshot", finding.detail)


class AttributionRegressionTests(unittest.TestCase):
    def entry(self, message, extra=(), level="ERROR"):
        return Entry(1, "00:00:00", level, "", message, list(extra))

    def test_plugins_whose_names_start_like_server_jars(self):
        for jar in ("ServerListPlus-3.5.0", "PaperTweaks-1.0", "MinecraftChat-2.0"):
            self.assertIsNotNone(_plugin_from_jar(jar), jar)

    def test_server_and_library_jars(self):
        for jar in ("paper-1.21.4", "paper-api-1.21.4-R0.1-SNAPSHOT", "spigot-1.20.4-R0.1-SNAPSHOT",
                    "folia-1.21.11", "patched_1.20.4", "netty-transport-4.2.7.Final",
                    "guava-32.1.2-jre", "sqlite-jdbc-3.45.1.0"):
            self.assertIsNone(_plugin_from_jar(jar), jar)

    def test_loader_prefix_is_not_a_plugin(self):
        e = self.entry("[ModernPluginLoadingStrategy] Could not load plugin 'Foo-1.0.jar' in folder 'plugins'")
        self.assertEqual(attribute_plugin(e), "Foo")

    def test_class_name_prefix_is_not_a_plugin(self):
        e = self.entry("[io.papermc.paper.threadedregions.TickRegionScheduler] Region #1 failed to tick:")
        self.assertIsNone(attribute_plugin(e))

    def test_old_style_missing_dependency_still_works(self):
        report = analyze([
            "[12:00:05 ERROR]: Could not load 'plugins/Old-1.0.jar' in folder 'plugins'\n",
            "org.bukkit.plugin.UnknownDependencyException: Unknown dependency Vault. "
            "Please download and install Vault to run this plugin.\n",
        ])
        self.assertEqual(find(report, "Missing dependency: Vault").plugin, "Old")


class EveryRuleTests(unittest.TestCase):
    """One minimal log line per rule, so no rule goes untested."""

    CASES = [
        ("Unknown dependency Vault. Please download and install Vault to run this plugin.", "Missing dependency: Vault"),
        ("java.lang.UnsupportedClassVersionError: a/B has been compiled by a more recent version of the Java "
         "Runtime (class file version 65.0), this version of the Java Runtime only recognizes class file "
         "versions up to 61.0", "Plugin needs Java 21, server runs Java 17"),
        ("Unsupported class file major version 67", "Java version mismatch"),
        ("org.bukkit.plugin.InvalidPluginException: Unsupported API version 1.21.4",
         "Plugin built for a newer Minecraft version (1.21.4)"),
        ("java.lang.NoSuchMethodError: 'void net.minecraft.server.v1_8_R3.PacketPlayOutChat.<init>()'",
         "Plugin built for a different Minecraft version (v1_8_R3)"),
        ("java.lang.OutOfMemoryError: Metaspace", "Out of memory"),
        ("**** FAILED TO BIND TO PORT!", "Server port already in use"),
        ("You need to agree to the EULA in order to run the server. Go to eula.txt for more info.", "EULA not accepted"),
        ("A single server tick took 60.00 seconds (should be max 0.05)", "Watchdog: main thread was blocked"),
        ("[io.papermc.paper.threadedregions.TickRegionScheduler] Region #2 centered at chunk [0, 0] in world "
         "'world' failed to tick:", "Folia region crashed while ticking"),
        ("Error occurred while enabling Foo v1.0 (Is it up to date?)", "Plugin failed to enable: Foo"),
        ("Could not load 'plugins/Foo.jar' in folder 'plugins'", "Plugin failed to load: Foo.jar"),
        ("Ambiguous plugin name `Foo' for files `plugins/Foo.jar' and `plugins/Foo2.jar'", "Two plugins share a name"),
        ("**** SERVER IS RUNNING IN OFFLINE/INSECURE MODE!", "Server is in offline mode"),
        ("Builder_01 moved wrongly!", "Players moved too quickly or wrongly"),
    ]

    def test_each_rule(self):
        from mc_log_doctor.analyzer import RULES
        self.assertEqual(len(self.CASES), len(RULES))
        for line, title in self.CASES:
            with self.subTest(title=title):
                report = analyze(["[12:00:00 ERROR]: " + line + "\n"])
                self.assertEqual([f.title for f in report.findings], [title])


class SampleCliTests(unittest.TestCase):
    def test_every_sample_runs_and_reports_errors(self):
        for path in sorted(EXAMPLES.glob("*.log")):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(["--fail-on-error", "-f", "json", str(path)])
            self.assertEqual(code, 1, path.name)
            self.assertTrue(json.loads(out.getvalue())["findings"], path.name)

    def test_text_report_names_the_plugin_when_the_title_does_not(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            main([str(EXAMPLES / "paper-1.21.log")])
        self.assertIn("plugin: SkyShops", out.getvalue())


if __name__ == "__main__":
    unittest.main()

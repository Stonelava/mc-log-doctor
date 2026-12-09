# mc-log-doctor

Reads a Minecraft server log and tells you which plugin is broken and why.

When a server crashes or a plugin won't load, the cause is usually one stack trace buried in thousands of lines. mc-log-doctor groups the errors, names the plugin each one came from, and gives a fix for the common ones. It works on Paper, Spigot and Folia logs (plus vanilla and Forge-style headers), runs offline, and needs nothing but Python.

## Before and after

This is part of `examples/paper-1.21.log`, a 113-line sample log:

```
[14:02:13] [ServerMain/ERROR]: [ModernPluginLoadingStrategy] Could not load 'plugins/.paper-remapped/SkyShops-3.2.0.jar' in 'plugins/.paper-remapped'
org.bukkit.plugin.UnknownDependencyException: Unknown/missing dependency plugins: [Vault, ProtocolLib]. Please download and install these plugins to run 'SkyShops'.
	at io.papermc.paper.plugin.entrypoint.strategy.modern.ModernPluginLoadingStrategy.loadProviders(ModernPluginLoadingStrategy.java:82) ~[paper-1.21.4.jar:1.21.4-232-12e8a40]
	... 6 more lines ...
[14:02:13] [ServerMain/ERROR]: [ModernPluginLoadingStrategy] Could not load 'plugins/.paper-remapped/ClanWars-2.4.1.jar' in 'plugins/.paper-remapped'
org.bukkit.plugin.InvalidPluginException: java.lang.UnsupportedClassVersionError: dev/clanwars/ClanWarsPlugin has been compiled by a more recent version of the Java Runtime (class file version 68.0), this version of the Java Runtime only recognizes class file versions up to 65.0
	... 9 more lines ...
[14:02:20] [Server thread/ERROR]: Error occurred while enabling LegacyHolograms v2.0.3 (Is it up to date?)
java.lang.NoClassDefFoundError: org/bukkit/craftbukkit/v1_20_R3/entity/CraftPlayer
	at dev.legacyholo.nms.NmsAdapter.<init>(NmsAdapter.java:31) ~[LegacyHolograms-2.0.3.jar:?]
	... 40 more lines ...
[14:15:02] [Server thread/ERROR]: Could not pass event PlayerInteractEvent to ServerTools v1.8.0
java.lang.IllegalArgumentException: No enum constant org.bukkit.Material.GRASS
	at java.base/java.lang.Enum.valueOf(Enum.java:293) ~[?:?]
	at org.bukkit.Material.valueOf(Material.java:1) ~[paper-api-1.21.4-R0.1-SNAPSHOT.jar:?]
	... 37 more lines ...
[15:40:12] [Paper Watchdog Thread/ERROR]: The server has not responded for 10 seconds! Creating thread dump
[15:40:12] [Paper Watchdog Thread/ERROR]: ------------------------------
... 6 more lines ...
[15:40:12] [Paper Watchdog Thread/ERROR]: 		WarpPads-1.3.2.jar//dev.warppads.storage.MySqlStorage.loadWarps(MySqlStorage.java:88)
[15:40:12] [Paper Watchdog Thread/ERROR]: 		WarpPads-1.3.2.jar//dev.warppads.listeners.JoinListener.onJoin(JoinListener.java:27)
...
```

Running `python -m mc_log_doctor examples/paper-1.21.log` prints:

```
mc-log-doctor report
Server: Paper version 1.21.4-232-ver/1.21.4@12e8a40 (2025-04-02T10:00:00Z) (Implementing API version 1.21.4-R0.1-SNAPSHOT)
Log: 14:02:11 to 15:41:00 (55 entries: 39 error, 13 info, 3 warn)

[ERROR] IllegalArgumentException in ServerTools  (x3, line 44-60)
    cause:  IllegalArgumentException: No enum constant org.bukkit.Material.GRASS  (at dev.servertools.listeners.InteractListener.onInteract(InteractListener.java:44))

[ERROR] Watchdog: main thread was blocked  (x2, line 81-97)
    plugin: WarpPads
    cause:  blocked in dev.warppads.storage.MySqlStorage.loadWarps(MySqlStorage.java:88)
    fix:    The main thread was stuck inside WarpPads when the watchdog fired. Database or web requests on the main thread are a common cause; report it to the plugin's author with this thread dump.

[ERROR] Missing dependency: Vault, ProtocolLib  (x1, line 4)
    plugin: SkyShops
    cause:  UnknownDependencyException: Unknown/missing dependency plugins: [Vault, ProtocolLib]. Please download and install these plugins to run 'SkyShops'.
    fix:    Install the missing plugin(s): Vault, ProtocolLib. Or remove the plugin that needs them.

[ERROR] Plugin needs Java 24, server runs Java 21  (x1, line 13)
    plugin: ClanWars
    cause:  UnsupportedClassVersionError: dev/clanwars/ClanWarsPlugin has been compiled by a more recent version of the Java Runtime (class file version 68.0), this version of the Java Runtime only recognizes class file versions up to 65.0
    fix:    Start the server with Java 24 or newer, or use a plugin release built for Java 21.

[ERROR] Plugin built for a different Minecraft version (v1_20_R3)  (x1, line 29)
    plugin: LegacyHolograms
    cause:  ClassNotFoundException: org.bukkit.craftbukkit.v1_20_R3.entity.CraftPlayer  (at dev.legacyholo.nms.NmsAdapter.<init>(NmsAdapter.java:31))
    fix:    The plugin uses server internals from one Minecraft version (v1_20_R3). Get a release of the plugin built for your server's version.

[ERROR] IllegalStateException in ServerTools  (x1, line 68)
    cause:  IllegalStateException: config.yml is missing the 'storage' section  (at dev.servertools.config.Settings.load(Settings.java:52))

[WARN] Server overloaded (3 "Can't keep up" warnings, worst 16234 ms behind)
    fix:    Profile it with a tool such as spark to see what is using the tick time.
```

The sample logs in `examples/` are made up. They were written by hand to match the format of real Paper, Spigot and Folia logs, and use invented plugin names, so no real server or player is in them.

## What it finds

- **Missing dependencies.** Both the current message (`Unknown/missing dependency plugins: [Vault, ProtocolLib]`) and the older one, with the plugin that needs them.
- **Version mismatches.** A plugin compiled for a newer Java (it tells you which Java it needs and which one the server runs), a plugin that needs a newer Minecraft (`Unsupported API version`), and a plugin built against another version's server internals (for example `craftbukkit/v1_20_R3` on a 1.21 server).
- **Plugin crashes.** Exceptions from events, scheduled tasks, commands and plugin startup, grouped so a trace that repeats 500 times shows once, with its root "Caused by" and the plugin's own line of code.
- **Lag.** "Can't keep up!" warnings, counted with the worst one, and Paper and Spigot watchdog thread dumps, with the plugin the main thread was stuck in.
- **Out of memory**, the port already in use, the EULA not accepted, offline mode and duplicate plugins.
- **Folia.** Regions that crash while ticking, and a hint when a plugin fails with `UnsupportedOperationException`, which on Folia usually means it isn't Folia-ready.
- **Noise.** Warnings that repeat so much they hide everything else, such as "moved too quickly".

## Install

You need Python 3.10 or newer. There are no other dependencies. It isn't on PyPI yet, so install it from GitHub:

```
pip install git+https://github.com/Stonelava/mc-log-doctor
```

Or clone it and run it from the folder without installing:

```
git clone https://github.com/Stonelava/mc-log-doctor
cd mc-log-doctor
python -m mc_log_doctor examples/paper-1.21.log
```

## Usage

Point it at your server's `logs/latest.log`:

```
mc-log-doctor logs/latest.log
mc-log-doctor logs/2026-12-06-1.log.gz logs/latest.log
cat latest.log | mc-log-doctor -
mc-log-doctor latest.log --format markdown
mc-log-doctor latest.log --format json
mc-log-doctor latest.log --fail-on-error
```

Several files are read in the order you give them, and `.log.gz` works. `--format markdown` is handy for pasting into an issue or Discord. `--format json` is for scripts and bots. `--fail-on-error` exits with status 1 if anything at error level turned up. `--top N` changes how many findings are shown (10 by default).

If you installed from a clone, use `python -m mc_log_doctor` in place of `mc-log-doctor`.

### In a browser

```
mc-log-doctor --serve
```

This opens a page at http://127.0.0.1:8765 where you can paste a log or drop the file in. It only listens on your own computer, so the log is never uploaded.

### From Python

```python
from mc_log_doctor import analyze

with open("latest.log", encoding="utf-8", errors="replace") as f:
    report = analyze(f)

for finding in report.findings:
    print(finding.severity, finding.title, finding.plugin, finding.count)
```

## Try the samples

| File | What's in it |
|---|---|
| `examples/paper-1.21.log` | Paper 1.21.4: missing dependencies, a plugin built for Java 24, an outdated plugin using 1.20 internals, event and command crashes, lag and a watchdog dump |
| `examples/spigot-1.20.log` | Spigot 1.20.4 console log with Windows paths: `Unsupported API version`, a missing dependency, a crashing scheduled task, "moved too quickly" spam, lag and a watchdog dump |
| `examples/folia-1.21.log` | Folia 1.21.11: a region that crashed while ticking, a plugin that isn't Folia-ready, and a server-side error that shouldn't be blamed on any plugin |
| `examples/paper-out-of-memory.log` | Paper 1.20.4 crashing with `OutOfMemoryError` |
| `examples/paper.log` | The original short Paper sample |

## Run the tests

```
python -m unittest
```

The tests use only the standard library. They cover the parser, plugin attribution, every rule, the text, Markdown and JSON output, the CLI and the local web page, and they check each sample log above end to end.

## Where it gets things wrong

- Blaming a plugin is a guess. It looks at "Could not pass event X to Y" style messages, jar names in stack traces and `[PluginName]` prefixes, so it can be wrong, especially when a plugin shades another library.
- It only knows a fixed list of problems. Exceptions it doesn't recognise are still grouped and shown, just without a suggested fix.
- Folia doesn't print "Can't keep up!", so lag on Folia isn't reported.
- For a watchdog dump it only reads the blocked server thread. On Spigot, dumps don't include jar names, so it shows the first frame that isn't server code instead of a plugin name.
- So far it has been tested on the sample logs in this repo, which are synthetic. It hasn't been run against a wide range of real servers yet, and real logs will turn up things it misses.

## Help test it

If it misses something or blames the wrong plugin, open an issue and paste the lines around it. Blank out IP addresses and player names first. Real logs that break it are the most useful thing anyone can send.

Adding a rule for a new problem is a small change, see [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT

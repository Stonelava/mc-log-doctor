# mc-log-doctor

Paste in a Minecraft server log and it tells you what's broken.

When a server crashes or a plugin won't load, the cause is usually one stack trace buried in a few thousand lines of log. This finds it, says which plugin it came from, and gives a fix for the common ones.

## Try it

You need Python 3.10 or newer, and nothing else.

```
pip install git+https://github.com/Stonelava/mc-log-doctor
mc-log-doctor --serve
```

A page opens in your browser at http://127.0.0.1:8765. Hit **Load example** to see what it does, then paste your own `latest.log` (it's in your server's `logs/` folder) or drop the file onto the box.

The page runs on your own computer. Nothing gets uploaded.

Don't want to install it? Clone the repo and run it from the folder:

```
git clone https://github.com/Stonelava/mc-log-doctor
cd mc-log-doctor
python -m mc_log_doctor --serve
```

## What it finds

- Exceptions, grouped so a stack trace that repeats 500 times shows up once, with the plugin it came from and the "Caused by" line
- Plugins that fail to load or enable, including missing dependencies
- "Can't keep up!" lag: how often it happened and the worst one
- Startup problems like the port already being in use, the EULA not accepted, the wrong Java version, running out of memory, or the watchdog killing the server
- Warnings that repeat so much they hide everything else

## Command line

```
mc-log-doctor logs/latest.log
mc-log-doctor logs/2026-12-06-1.log.gz logs/latest.log
cat latest.log | mc-log-doctor -
mc-log-doctor latest.log --format markdown
mc-log-doctor latest.log --format json
mc-log-doctor latest.log --fail-on-error
```

Several files are read in the order you give them, and `.log.gz` works. `--format markdown` is handy for pasting into an issue or Discord. `--fail-on-error` makes it exit with 1 if anything serious turned up, which is useful in scripts.

The `examples/` folder has a made-up log to try it on:

```
mc-log-doctor examples/paper.log
```

It prints this:

```
mc-log-doctor report
Server: Paper version git-Paper-496 (MC: 1.20.4) (Implementing API version 1.20.4-R0.1-SNAPSHOT)
Log: 12:00:01 to 12:31:00 (15 entries: 4 error, 4 info, 7 warn)

[ERROR] SQLException in ChatPlus  (x2, line 13-18)
    cause: SQLException: no such table: players  (at com.chatplus.Db.read(Db.java:10))

[ERROR] Missing dependency: Vault  (x1, line 3)
    cause: UnknownDependencyException: Unknown dependency Vault. Please download and install Vault to run this plugin.  (at io.papermc.paper.plugin.provider.entrypoint.DependencyContextHolder.validateDependency(DependencyContextHolder.java:50))
    fix:   Install Vault, or remove the plugin that requires it.

[ERROR] Plugin failed to enable: Shopkeep  (x1, line 6)
    cause: NullPointerException: Cannot invoke "ConfigurationSection.getKeys(boolean)" because "section" is null  (at com.example.shopkeep.ShopManager.load(ShopManager.java:42))
    fix:   Check the root cause shown here. A broken config.yml or a missing dependency is the usual reason.

[WARN] Server overloaded (2 "Can't keep up" warnings, worst 5123 ms behind)
    fix:   Profile it with a tool such as spark to see what is using the tick time.
```

## Where it gets things wrong

Blaming a plugin is a guess. It looks at jar names in the stack trace, "Could not pass event X to Y" messages and `[PluginName]` prefixes, so it can be off. It also only knows a fixed list of common problems. Exceptions it doesn't recognise are still grouped and shown, just without a suggested fix.

It reads Paper, Spigot and vanilla/Forge style logs, but so far it has only been tried on the sample logs in `tests/fixtures`, not on a wide range of real servers. Real logs will turn up things it misses.

## Help test it

If it misses something or blames the wrong plugin, open an issue and paste the lines around it. Blank out IP addresses and player names first. Real logs that break it are the most useful thing anyone can send.

Adding a rule for a new problem is a small change, see [CONTRIBUTING.md](CONTRIBUTING.md).

## Use it from Python

```python
from mc_log_doctor import analyze

with open("latest.log", encoding="utf-8", errors="replace") as f:
    report = analyze(f)

for finding in report.findings:
    print(finding.severity, finding.title, finding.count)
```

## License

MIT

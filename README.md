# mc-log-doctor

Turn a Minecraft server log into a short list of what actually went wrong.

Server logs are long. When something breaks, the cause is usually one stack trace buried between thousands of lines. `mc-log-doctor` reads `latest.log` (or a rotated `.log.gz`) and tells you:

- **Which plugin is throwing errors**, with identical exceptions grouped together and the root cause ("Caused by") shown
- **Plugins that failed to load or enable**, and missing dependencies
- **Lag**: how many "Can't keep up!" warnings there were and the worst one
- **Common startup failures**: port already in use, EULA, wrong Java version, out of memory, watchdog crashes
- **Warnings that repeat** so often they bury other output

It has no dependencies and needs only Python 3.9+.

## Install

```
pip install git+https://github.com/Stonelava/mc-log-doctor
```

Or run it straight from a clone with `python -m mc_log_doctor`.

## Usage

```
mc-log-doctor logs/latest.log
mc-log-doctor logs/2026-12-06-1.log.gz logs/latest.log     # several files, in order
cat latest.log | mc-log-doctor -                            # stdin
mc-log-doctor latest.log --format markdown                  # paste into an issue or Discord
mc-log-doctor latest.log --format json                      # for scripts
mc-log-doctor latest.log --fail-on-error                    # exit 1 if any error-level finding (CI, restart scripts)
```

Example output:

```
mc-log-doctor report
Server: Paper version git-Paper-496 (MC: 1.20.4)
Log: 12:00:01 to 12:31:00 (15 entries: 4 error, 4 info, 7 warn)

[ERROR] SQLException in ChatPlus  (x2, line 13-18)
    cause: SQLException: no such table: players  (at com.chatplus.Db.read(Db.java:10))
    fix:   Full stack trace starts at log line 13.

[ERROR] Missing dependency: Vault  (x1, line 3)
    cause: UnknownDependencyException: Unknown dependency Vault. ...
    fix:   Install Vault, or remove the plugin that requires it.

[WARN] Server overloaded (2 "Can't keep up" warnings, worst 5123 ms behind)
    fix:   Profile it with a tool such as spark to see what is using the tick time.
```

## Supported log formats

Paper/Spigot (`[12:00:01 INFO]: ...`), vanilla/Forge (`[12:00:01] [Server thread/INFO]: ...`) and the newer dated Log4j format. ANSI colour codes are stripped.

## Use as a library

```python
from mc_log_doctor import analyze

with open("latest.log", encoding="utf-8", errors="replace") as f:
    report = analyze(f)

for finding in report.findings:
    print(finding.severity, finding.title, finding.count)
```

## Limits

- Plugin attribution is a best guess based on the jar names in stack frames, the event/enable messages and `[PluginName]` prefixes. If it is wrong, please open an issue.
- It recognises a fixed set of common problems. It will not explain every error, but exceptions it does not know are still grouped and attributed.

## Contributing

New rules for common failures are very welcome, and are small to add. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT

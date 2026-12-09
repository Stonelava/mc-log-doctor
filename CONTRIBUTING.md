# Contributing

Thanks for helping. The most useful contribution is **a real log line from a failure that mc-log-doctor missed**.

## Adding a known problem

Known problems live in the `RULES` list in `mc_log_doctor/analyzer.py`. A rule is a regex, a severity, a title and a one-line fix. Named groups in the regex can be used in the title and fix text, for example `{dep}`.

1. Add your `Rule` (more specific rules go earlier; the first match wins per log entry).
2. Add the matching lines to a log in `examples/` or `tests/fixtures/` (remove IPs, usernames and anything private first).
3. Add a test in `tests/test_samples.py` or `tests/test_mc_log_doctor.py`.

## Running the tests

```
python -m unittest
```

There are no runtime dependencies and the tests use only the standard library. Please keep it that way.

## Reporting wrong plugin attribution

If a stack trace is blamed on the wrong plugin, open an issue with the (redacted) trace. Attribution logic is in `attribute_plugin()`.

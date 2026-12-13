---
name: run-conformance
description: Select, run and diagnose aodev black-box HTTP conformance profiles for a local Python fixture or a designated test server.
---

# Run HTTP conformance

Read [test profiles](../../../docs/testing.md#conformance-profiles) for complete
commands. Run from the repository root. Use disposable data and test credentials.
The suite mutates resources. Use an existing server only when designated for testing.

- For the default Python fixture run `just conformance-py`. It sets a test token
  and enables OpenSpec fixtures. The default omits durable memory.
- For memory use `AODEV_CONFORMANCE_MEMORY=1` or
  `AODEV_CONFORMANCE_RESTART_CHECK=1` for persistence, with the documented token.
- Run Reflection, OpenRouter and configuration seeding as separate launcher profiles.
  Check `scripts/conformance_py.py` for fixture-specific environment and startup.
- For change plans use the two-terminal recipe and stop only the fixture you started.
- For an existing test implementation set `CONFORMANCE_BASE_URL` including `/v1`
  and the required token, then run `just conformance` without starting another server.

Check collected, passed, skipped and failed tests. For unexpected skips, compare
the server's info capabilities with the test gates and launcher flags. For failures,
separate fixture startup issues from HTTP mismatches. Reproduce a single suite against
the running test server with `uv run --package aodev-conformance pytest <test-path> -rs`
using the same URL and credentials. Report the profile and missing coverage without
printing credentials.

# Build runner shutdown, status and CI

The specification is the user's 9 December 2026 task in this session. Work on
`maintenance/java21-bluegenes`, preserving documentation commit `5f9df6d1e4`.
Keep PostgreSQL quiescence and localhost guards strict, use only disposable
databases, support Python 3.9, and persist no command arguments or secrets in
attempt diagnostics. Existing attempt tuple consumers must continue to work.

## Task 1: Stop detached attempt workers

Add failing process and PostgreSQL regressions for detached workers, and a
Gradle adapter regression for private daemon cleanup. Run these first.
Expected: existing code leaves the worker/connection alive and omits `--stop`.
Implement attempt ownership tracking and bounded signal cleanup; keep private
Gradle homes durable and exclude seed daemon registries. Test unrelated workers
remain alive. Run process, Gradle adapter and detached recovery tests.
Expected: immediate recovery succeeds without a container restart.

## Task 2: Persist terminal attempts and explain status

Add failing tests for failed validators, interruptions, crash reconciliation,
checkpoint details, secret-free diagnostics and read-only legacy journals.
Expected: terminal attempt states and diagnostic fields are missing.
Implement writable-only schema upgrades, generated command labels, terminal
states and read-only status summaries. Preserve preview and old attempt tuples.
Run journal/status and recovery tests. Expected: all pass.

## Task 3: CI and validation record

Add an independent workflow job for remote guards, Python 3.9 grammar/Ruff and
the existing disposable PostgreSQL 15.17 Compose suite. Run the complete suite,
remote guards and static checks; scan touched files with Aislop.
Expected: all 47 baseline tests plus regressions pass, no fixable findings.
Update the README and a dated evidence record with local results and the
remaining AllianceMineDev verification. Review the complete change once, fix
substantive findings with regression tests, then commit the verified changes.

## Review focus

Check PID reuse, signal races, detached descendants after leader exit, private
Gradle registry lifetime, stop failures, old read-only SQLite schemas, inaccurate
failed-command attribution after checkpoint errors, secret leaks, and CI parity
with local PostgreSQL tests. No new EC2 full-mine validation is implied.

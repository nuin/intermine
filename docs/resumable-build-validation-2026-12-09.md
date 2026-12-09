# Build interruption hardening — 9 December 2026

Scope: `maintenance/java21-bluegenes`, starting from `5f9df6d1e4` (the documentation
successor of the supplied `87e18dbb87` baseline). This is local disposable test
evidence, not a new AllianceMineDev or full-mine validation.

## Reproduction and fix

Before the fix, a stage launched a worker in a new session, closing inherited
descriptors. The worker kept a real PostgreSQL connection open. SIGTERM stopped
the original group but immediate resume failed with `Build databases still have
connections (client backend: 1)`. A separate detached heartbeat test continued
writing after timeout. The Gradle adapter test also failed because SIGTERM exited
without calling `--stop`.

Commands now inherit a unique process ownership marker, persisted with their group
before launch. Cleanup finds detached workers on Linux through `/proc` and on
macOS through `ps`, rechecks identity, and signals only owned processes. Gradle
homes remain under the attempt directory; seed daemon registries are excluded;
the adapter handles SIGTERM and invokes `--stop` using its private home.
The detached PostgreSQL regression now resumes and verifies recovered data without
restarting either container. The unrelated-process survival test also passes.
The strict PostgreSQL quiescence check is unchanged.

Failed validators and crash-leftover attempts previously remained `running` in
SQLite. Regressions observed both failures. Terminal attempt states and generated
command labels now survive reopening. Reconciliation happens after writer and
connection checks. Status reports checkpoint timestamps, age, archive bytes,
table/object counts and failed command details. Legacy read-only status preserves
the SQLite bytes and returns null for previously unrecorded fields.

## Verification

The final disposable Docker PostgreSQL 15.17 suite passed: **66 tests in 184.674
seconds**, comprising all 47 baseline tests and 19 added regressions. Remote
YeastMine guards also passed (3 tests). No production database or EC2 build was
changed.

Additional checks cover the small window immediately after committing an attempt
row, credentials deliberately emitted into a private failure log, and detached
workers whose original leader has already exited. The attempt-commit interruption
initially left the row `running`; assigning the active attempt before the commit
fixed it. Credential values are absent from the saved plan, SQLite journal and
status output. A pre-existing budget test was stabilized to compare the size used
by the capacity check, rather than a later sample changed by PostgreSQL maintenance.

All 40 Python files in both runners parse with the Python 3.9 grammar and pass
Ruff 0.17.6 with the `py39` target. Aislop 0.24.1 scores the runner modules and
touched Python tests at 100, with zero errors, warnings or fixable findings.
Workflow and Compose YAML parse successfully; YAML is not scored by Aislop.
The first [GitHub Actions build-runner job](https://github.com/nuin/intermine/actions/runs/48360054312/job/148503818248)
failed during Python setup, before running the tests: `ubuntu-latest` selected
Ubuntu 26.04, for which setup-python had no Python 3.9 x64 distribution. The
[Python versions manifest](https://github.com/actions/python-versions/blob/main/versions-manifest.json)
provides Python 3.9.25 for Ubuntu 24.04. The build-runner job is now pinned to
`ubuntu-24.04`, retaining the actual Python 3.9 check. Workflow YAML parsing and
the one-line runner change were verified locally; a successful hosted rerun is
still pending.

A small offline smoke test also used real Gradle 8.14.7 with Java 21 on macOS.
It observed a single-use daemon in a different process group, interrupted a
sleeping Gradle task, saw the private-home stop invocation, and found no remaining
owned processes (6.251 seconds after the review fixes). An earlier smoke exposed a redundant signal to
a process group after its owner had exited; a regression now requires existence
checks only once owned processes are gone. This smoke does not exercise
ObjectStoreDataLoader or an EC2 database.

## Final review fixes

The fresh-context review identified additional shutdown and reporting cases.
Each was reproduced before its fix:

- Environment-clearing commands could survive timeout; the child PID is now
  reserved with `waitid(WNOWAIT)` through group termination and escalation.
- A second SIGTERM could interrupt cleanup and leave a writer holding a lock;
  cleanup now ignores SIGTERM/SIGINT until bounded escalation finishes.
- Linux checked a PID before signaling its numeric value; it now opens a pidfd,
  verifies ownership, and signals the descriptor. macOS retains a checked-PID
  fallback with a narrow, unavoidable check/signal race in this implementation.
- A completed attempt's old group number could be reused by an unrelated
  process; verified cleanup is now persisted and retired from future checks.
- Recursive cache exclusions removed legitimate nested `daemon` dependencies;
  only the seed home's top-level daemon registry is now excluded.
- Concurrent status reads could show different checkpoint sets in one response;
  a real concurrent SQLite writer regression now checks a consistent read snapshot.

The focused Linux shutdown/Gradle/process cases passed (11 tests, 52.488 seconds).
The new macOS shutdown cases passed (4, with the Linux-only pidfd case skipped;
33.203 seconds). All fixes are covered by the final 66-test full-suite run.

## Remaining rollout gate

Repeat the real 300,000-gene Gradle control and interrupted run on AllianceMineDev
using new run directories and this code. Require immediate resume without stopping
the builder container, no remaining attempt-owned daemon or loader connections,
and the existing biological/schema/ID/sequence comparisons. Existing pilot run
directories retain their old code fingerprints and must not be forced to resume
with changed runner code. Representative full-mine overhead remains unmeasured.

The earlier EC2 measurements and their container-stop workaround remain historical
evidence in [the 3 December record](resumable-build-validation-2026-12-03.md).

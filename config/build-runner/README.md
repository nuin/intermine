# Recoverable mine builds

Experimental runner for candidate builds on a dedicated PostgreSQL cluster.
It checkpoints each successful stage, then restores a clean database generation
before retrying an interrupted stage. Earlier completed stages are preserved.
The existing `remote-yeastmine` queue and normal Alliance builder are unchanged.

Requires Python 3.9+, POSIX process groups/flock and `waitid(WNOWAIT)`, PostgreSQL client tools compatible
with the server, and persistent run storage. The Gradle adapter targets InterMine
6.0.0-SNAPSHOT on Java 21 and requires already compiled converter artifacts.

## Commands

```sh
python3 config/build-runner/mine-build.py start --plan plan.json /build/run-001
python3 config/build-runner/mine-build.py status /build/run-001
python3 config/build-runner/mine-build.py preview /build/run-001
python3 config/build-runner/mine-build.py pause /build/run-001
python3 config/build-runner/mine-build.py resume /build/run-001
python3 config/build-runner/mine-build.py pin --checkpoint CHECKPOINT /build/run-001
python3 config/build-runner/mine-build.py unpin --checkpoint CHECKPOINT /build/run-001
```

`start` requires a new run directory. `pause` finishes and checkpoints the current
stage before stopping. SIGTERM interrupts the current stage and stops its process
group and detached descendants carrying that command's unique ownership marker.
The marker and group are saved before allowing the command to execute. The runner
keeps its child PID unreaped until cleanup finishes, reserving ownership of the
original group even when commands clear their environments. Cleanup of detached
workers uses same-user process environments; environment contents are never saved
or printed. Linux uses `/proc` and requires working pidfd support to avoid signaling
a recycled PID. Unsupported Linux kernels fail cleanup instead of falling back
to numeric PID signaling. macOS/POSIX uses `ps` and rechecks identity before `kill`;
this fallback cannot eliminate the narrow race between the identity check and
signal delivery. Use the Linux builder for the stronger signaling guarantee.
Detached workers must preserve the inherited `MINE_BUILD_PROCESS_TOKEN` and remain
visible to the runner's user/PID namespace.
Cleanup allows 15 seconds for SIGTERM, then five seconds for SIGKILL.
Repeated SIGTERM/SIGINT signals are ignored during this bounded cleanup.
Inherited locks and database connections still guard recovery after a crash.
Resume stops recorded, owned detached workers after acquiring the locks; legacy
records without ownership markers require their old process groups to be gone.
Verified cleanup is durably marked in `process.json`; later resumes skip those
records so reused group numbers cannot block recovery. Unresolved records remain
conservative.
The runner never kills PostgreSQL sessions directly.
Autovacuum workers may continue during logical checkpoints; client connections,
parallel workers and replication workers still block checkpointing and recovery.

The December EC2 Gradle pilot left ten loader connections open after SIGTERM.
Local detached-worker regressions now exercise immediate recovery without a
container restart. Repeating the real Gradle pilot on AllianceMineDev remains a
rollout gate. If writers cannot be confirmed stopped, recovery still refuses;
investigate the retained attempt directory and private daemon registry. Do not
bypass the connection guard or stop unrelated builds.

`status` and `preview` read the journal without modifying it, including journals
created before attempt diagnostics were added. `status` reads journal fields in
one SQLite read transaction. It includes checkpoint
creation timestamps and age in seconds, current archive byte sizes, per-database
table row counts and `public.intermineobject` counts when present. Older manifests
without timestamps report null age/date. Missing or corrupt metadata gets an
explicit error instead of inferred counts. These summaries read manifests and
file sizes, not PostgreSQL; they do not replace archive verification on resume.

Attempt details include terminal `failed`/`interrupted` states, finish timestamps
and zero-based failed command indices: `stage-command` is index 0 and
`validator-N` is index N. Arguments, environment values and log contents are not
included. Failures after a command succeeds have no failed command. Crash-leftover
`running` attempts become `interrupted` with reason `unrecorded-exit` after resume
confirms writers and connections have stopped; status alone never changes them.
`preview` reports the selected restore boundary and remaining stages.

`resume` validates
the plan and input fingerprints, verifies the selected archives and completed
file outputs, restores fresh databases, validates them, then publishes their
mapping. The failed databases are removed only after replacement validates.
Failed restoration leaves the previous mapping active.

The last checkpoint is selected by the durable journal, never by a filename or
success line in a log. If it is corrupt, recovery stops and lists intact
alternatives. Choose one explicitly with `resume --checkpoint CHECKPOINT`.

## Isolation and storage

Only `127.0.0.1`, `localhost` and the private Compose hostname `database` are
accepted. This is **not a production/RDS maintenance command**. Use a dedicated
cluster and role; cluster identification currently requires permission to read
`pg_control_system()`. The runner creates randomly named databases and records
their ownership in both the journal and database comments. It refuses to delete
a database with a different ownership marker.
If a crash leaves a database without a matching marker, cleanup quarantines its
name in the journal and leaves the database intact. `status` lists these names and
reasons. Their sizes still count against the budget; resolve ownership manually
before removing them. Quarantine is not permission to delete an unknown database.

Mount the database filesystem at the same path returned by PostgreSQL's
`SHOW data_directory` in the runner container, read-only, so it can monitor free
space. Mount one shared host lock directory into every runner container and set
`MINE_BUILD_LOCK_DIR` to that location. A separate lock directory or another host
does not provide the supported single-host exclusion guarantee. Use an init
process for containers so orphaned child processes are reaped.

Plans must set positive `storage.reserve_bytes` and `storage.budget_bytes`.
Capacity checks count run files, recorded database generations and room for
checkpoint/recovery copies. The latest two complete checkpoints are retained;
pinned checkpoints also count against the budget. No last usable checkpoint is
deleted to make room for a stage. You can increase storage limits in the saved
`plan.json` without changing its semantic fingerprint.
After checking that prior writers have stopped, recovery removes abandoned,
unjournaled checkpoint captures before enforcing the restore storage budget.

Input directories must be immutable and separate from run output. Symlinks and
noncanonical paths are refused. Materialize toolchain/cache snapshots with links
resolved before generating a Gradle plan. Inputs, manifests, archive checksums,
schemas, table counts, sequence values and large-object contents are checked.
Archive validation is not a substitute for periodic restore testing.
Completed output hashes are inherited unchanged and checked before each stage
and checkpoint. If a later stage alters earlier output, it cannot complete.

Run directories contain private logs and generated credentials and are created
with owner-only permissions. Supply PostgreSQL credentials through `PGPASSFILE`
or `PGPASSWORD`; the Java adapter requires `PGPASSWORD`. Do not put secrets in
commands or plan values. Java property secrets use `{"env":"VARIABLE_NAME"}`.
The complete Java properties file and database mapping are published together
through one atomic generation pointer; properties are never copied from a live
mine's profile database.

## Gradle adapter

Generate a plan from a clean mine snapshot and an explicit policy:

```sh
python3 config/build-runner/mine-build.py plan-gradle \
  --project /inputs/mine/project.xml --policy policy.json --output plan.json
```

The policy supplies `mine_name`, `version`, `target`, `databases`, `inputs`,
`storage`, `runtime`, `properties`, `source_databases`, `sources` and
`postprocesses`. See the concrete synthetic example in
[tests/gradle-pilot/prepare.py](tests/gradle-pilot/prepare.py). Runtime paths name
the Gradle executable, Java home, immutable Maven repository and offline Gradle
cache seed. All are fingerprinted. Source declarations must exactly cover
`project.xml`; each gives `kind` (`items`, `direct` or `xml`), `live` and
`postprocess`. Review custom converter side effects before declaring them.

- `items`: separate retrieval and load stages, preserving conversion output in
  the items database if loading fails.
- `direct`: a load stage; it does not invent a conversion stage.
- `xml`: retrieval writes into the integration database directly, so no empty
  items load is appended.
- `do-sources`: expands declared source postprocessors into separate stages.

The adapter uses a private project and cache copy for each Gradle invocation,
fixed Java 21 build configuration, offline dependency resolution and new
generation properties. It resolves the SO model paths against the copied project
instead of the Gradle daemon's working directory. Build/cache directories must be
absent from the immutable project snapshot. This first implementation favors
isolation; measure copy, compilation and checkpoint overhead before rollout.
The private `GRADLE_USER_HOME` lives in the attempt directory and is retained,
including on failure or interruption. Seed cache daemon registries are excluded.
On exit the adapter calls `gradle --gradle-user-home PRIVATE_HOME --stop` with a
ten-second timeout, even when `--no-daemon` created a single-use daemon. A failed
stop fails the attempt and preserves the registry for diagnosis; the runner also
cleans up owned detached processes. Retained cache/project copies count against
the run storage budget. Do not remove them while a worker might still be alive.

Only declared database postprocessors are supported. Search indexing and mixed
database/Solr stages are refused before starting; they need a candidate-core
adapter with its own recovery contract. Publication, deployment, arbitrary
external writes and direct live-database loaders are outside this adapter.

## Live sources and code fixes

Completed live-source conversion is reused after a load failure. Retrying an
interrupted live extraction requires `resume --refresh`, which records the
operator's choice and starts a new extraction. It cannot promise the same source
data. Refreshing an already completed extraction requires a new run.

Changed inputs, models, converter code or execution plans are refused. Dependency-
aware recovery after a localized code fix is a later increment. Pinning a
checkpoint preserves a boundary, but does not make incompatible code safe to use
with it. Exact-record resume, WAL-based checkpoints, cross-host recovery and
off-host backups are also later work.

## Verification

The disposable PostgreSQL test container has no external network and its own
volume. It is limited to one CPU and 512 MiB:

```sh
docker compose -f config/build-runner/tests/compose.yaml up --build -d --wait
docker compose -f config/build-runner/tests/compose.yaml exec -T database \
  python3 -m unittest discover -s tests -v
```

Tests deliberately interrupt conversion, loading, capture, publication and
restore; compare recovered rows, relationships, IDs, sequences and large objects;
and exercise locks, corrupt backups, live refresh, storage limits and ownership.
[restart_probe.py](tests/restart_probe.py) provides a two-phase database-restart
check. The separate EC2 Gradle pilot is under `tests/gradle-pilot/` and never reads
SGD or production RDS. Small fixture results do not establish full-mine overhead
or production readiness.
The `build-runner` job in `.github/workflows/im-build.yml` runs this same Compose
suite and the remote YeastMine guard tests. It also checks all Python files under
both runners with Python 3.9 grammar and Ruff's `py39` target. The PostgreSQL
container uses Debian's Python 3.11 runtime. The Gradle adapter regression uses a
detached daemon stand-in, not a full InterMine load.

The pilot generator accepts a gene count, a new fixture label, and an optional
immutable cache directory name under `/pilot/inputs`. The cache must contain the
complete postprocessor dependency graph as well as converter dependencies.
`exercise.py control PLAN RUN` runs an uninterrupted build;
`exercise.py interrupt PLAN RUN` interrupts after a committed partial batch of
at least 500,000 objects, resumes, and checks that completed stages were reused.
`exercise.py compare CONTROL.result.json RECOVERED.result.json` compares the final
data and schema. Use the same generated plan for both runs. See the
[validation record](../../docs/resumable-build-validation-2026-12-03.md) for measured
results and remaining gates.

# Recoverable mine builds

Experimental runner for candidate builds on a dedicated PostgreSQL cluster.
It checkpoints each successful stage, then restores a clean database generation
before retrying an interrupted stage. Earlier completed stages are preserved.
The existing `remote-yeastmine` queue and normal Alliance builder are unchanged.

Requires Python 3.9+, POSIX process groups/flock, PostgreSQL client tools compatible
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
group. Inherited locks, recorded process groups and database connections guard
recovery after a crash. Stop the old build's writers
before resuming. The runner never kills unrelated database sessions.
Autovacuum workers may continue during logical checkpoints; client connections,
parallel workers and replication workers still block checkpointing and recovery.

The real Gradle pilot exposed a shutdown limitation: after SIGTERM, ten loader
connections were still open when immediate resume was attempted. Recovery refused
to proceed. They closed when the dedicated builder container exited. Until this
shutdown path is hardened, stop that run's builder container before resuming;
retain PostgreSQL and the persistent run directory. Do not bypass the connection
guard or stop containers belonging to other builds.

`status` and `preview` read the journal without modifying it. `resume` validates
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

# Resumable build validation

Updated 3 December 2026. The runner remains experimental. Its implementation is
under `config/build-runner/`, on `maintenance/java21-bluegenes`. This record covers
the recovery fixes through `b54a0e8923` and autovacuum correction `f90a710631`,
both pushed to `nuin/intermine`.

## PostgreSQL recovery tests

The complete disposable test suite passed **47 tests in 251.381 seconds** on
PostgreSQL 15.17 and Python 3.11. The container has no external network and is
limited to one CPU and 512 MiB. It was stopped after verification.

Tests compare recovered rows, identifiers, relationships, sequences and large
objects with expected fixture data. They cover partial committed writes, pause,
checkpoint publication, corrupt archives, input changes,
concurrent writers, live extraction refresh and storage limits.
A separate PostgreSQL restart probe also passed.

The final review identified six substantive recovery defects. Eight regression
tests first failed against the previous implementation, then passed after fixes:

- An interrupted restore of the final checkpoint must finish before success is
  reported; a crash after the final journal commit must still finalize retention.
- A later stage cannot silently replace the recorded hashes of completed outputs.
- Cleanup tolerates missing generation directories. Databases with missing or
  conflicting ownership markers are preserved, quarantined in the journal and
  included in storage accounting.
- Termination stops a descendant that ignores SIGTERM after its leader exits.
- Source paths containing external symlinks are rejected before plan generation.
- Abandoned captures are reclaimed before restore capacity checks, while pinned
  checkpoints and unrelated directories are preserved.

Ruff passes with the Python 3.9 target, all Python sources parse with the 3.9
grammar, and Aislop reports 100 with no findings. These checks do not establish
full-mine performance or replace a real Java ingestion test.

## Real Java ingestion pilot

The separate EC2 pilot uses Java 21, Gradle 8.14.7, PostgreSQL 15.17 and previously
compiled InterMine 6.0.0-SNAPSHOT converters. It generates deterministic local GFF
input and has no connection to SGD or production RDS. Builder limits are three
CPUs and 8 GiB; PostgreSQL is limited to one CPU and 2 GiB.

The 250-gene pilot completed model creation, profile creation, retrieval and
loading. It exposed two adapter issues, now fixed: Gradle task dependencies for
the generated properties, and a storage-monitor race while Gradle removes
temporary files. A reduced-model fixture priority error was also corrected.
Postprocessing then stopped on a missing offline `org.jspecify:jspecify:1.0.0`
dependency. A separate cache snapshot was prepared; prior run inputs were kept.

The 25,000-gene pilot subsequently completed all six stages, producing 25,000
genes, 25,000 locations and 50,007 InterMine objects in 269.380 seconds. Its final
two checkpoint captures took 12.450 and 12.284 seconds. Every stage ran once.
The loader Gradle invocation took 46 seconds, including compilation and startup;
this is not a steady-state ingestion rate. Resource-based logging did not reach
the Ant loader, so the next pilot sets the Log4j configuration explicitly.

The 50,000-gene pilot also passed, with 100,007 objects in 292.496 seconds and
checkpoint captures of 13.717 and 13.462 seconds. All 50,000 identifiers,
coordinates, strands and chromosome links matched the generated input. The
logging configuration exposed an Ant/Gradle classloader conflict; the timing
fixture now sets `log4j.ignoreTCL=true`, verified against the cached logging
implementation. The subsequent run completed and provided the measurements below.

The corrected timing run measured 80,000 objects in 14.858 seconds between its
20,000- and 100,000-object progress points: 5,384 objects/second. Its first and
second 40,000-object windows took 7.544 and 7.314 seconds. The complete loader,
including startup and commit, processed 100,007 objects in 28.358 seconds; the
Gradle load invocation took 56 seconds.

Before launching the 300,000-gene comparison, a linear fit to the complete 25,000-
and 50,000-gene runs projected 523.7 seconds (8.7 minutes) for the control. This
assumes linear growth and is not a full-mine forecast. Each test run is capped at
30 minutes; a severalfold rate collapse invalidates the estimate. The EC2 host
had 84 GiB free disk and about 46 GiB available memory before launch.

The first 300,000-gene control loaded 600,007 objects in 105.060 seconds with
zero reported load errors. It then stopped before checkpoint publication because
the connection guard counted autovacuum workers. Database maintenance timestamps
overlapped the failure. A real autovacuum regression reproduced the refusal;
the corrected guard permits maintenance while still rejecting client connections
and replication workers. Checkpoint creation and owned-database cleanup during
autovacuum, plus the client-blocking regression, passed in 6.019 seconds.

With the fix, a fresh 300,000-gene control completed all six stages in 460.732
seconds (7.7 minutes), producing 600,007 objects. Every stage ran once, and all
300,000 gene identifiers, coordinates, strands and chromosome links matched the
input. Its final two checkpoint captures took 27.458 and 27.500 seconds.

The second run was interrupted after an independent query observed **500,001
committed objects**. The journal correctly retained conversion as the completed
boundary. Immediate resume refused because ten loader client connections were
still open. Those connections disappeared after the builder container exited.
This exposes a Gradle shutdown limitation; it does not justify weakening the
connection guard.

After confirming that the old writer connections had closed, resume from the same
checkpoint **passed in 374.584 seconds** (6.2 minutes). This duration excludes the
failed attempt and the intervening investigation. Model creation, profile creation
and conversion each ran once; only loading ran twice. Postprocessing and final
validation each ran once. All 600,007 objects matched the control's biological
row checksums, IDs, relationships, schema, table counts and sequences. The
independent input check also matched all 300,000 gene/location pairs. Final
checkpoint captures took 42.237 and 42.322 seconds.

This establishes recovery after the old writers have stopped, not successful
immediate automatic resume. These synthetic measurements do not establish
full-mine costs. The persisted evidence is under
`/home/ec2-user/intermine-recovery-20261203` on AllianceMineDev:
`run-batch300k-v2-control.result.json`,
`run-batch300k-v2-recovered.fault.json`, and
`run-batch300k-v2-recovered.result.json`. The separate
`run-batch300k-v2-recovered.resume-after-stop.log` preserves the successful retry.

The reproducible harness is
[`tests/gradle-pilot/exercise.py`](../config/build-runner/tests/gradle-pilot/exercise.py).
It waits for independently visible committed rows during the load, interrupts
the runner, checks that conversion remains the completed boundary, resumes, and
compares biological row checksums, IDs, relationships, schema and sequences with
a control. It also validates the generated gene identifiers and coordinates.

## Remaining scope

Gradle interruption cleanup needs a dedicated regression and fix before immediate
automatic resume can be considered validated. Search indexing, deployment, WAL
checkpoints, cross-host recovery and recovery
after code/input changes remain separate work. Status reporting still lacks
checkpoint age, size, object counts and the failed command; historical attempt
rows may say `running` after a global failure. Production adoption still requires
resolved Gradle shutdown behavior and representative full-mine checkpoint
measurements.

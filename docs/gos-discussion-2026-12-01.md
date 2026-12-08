# InterMine development update for Gos

Updated 8 December 2026. Work is on `nuin/intermine`, branch
`maintenance/java21-bluegenes`, with paired BlueGenes changes on
`nuin/bluegenes`, branch `maintenance/java21-intermine6`.
The aim is to coordinate these changes with your work and contribute them upstream.

## Security takes priority

The 5.1.1 and 5.0.9 security releases are now public. Our Java 21 branch still
lacks the XXE hardening and several DWR/tag authorization checks. A local check
confirmed external-entity expansion using only a temporary test marker. We
already guard superuser-form mutations, but that is only partial coverage.
The immediate work is to integrate the official fixes and regression tests,
preserve our existing admin controls, and verify deployment patch status
separately. The fork's `6.0.0-SNAPSHOT` label does not imply that it already
contains the forthcoming official release's fixes.
[Source review and patch scope](security-review-2026-12-08.md).

## Code changes

- **Java 21 baseline:** the next-major candidate is `6.0.0-SNAPSHOT` and requires
  Java 21. The build uses Gradle 8.14.7, with updated dependencies, Checkstyle and
  CI. Earlier stages retained Java 8 compatibility; the current candidate does not.
- **Search:** Solr/SolrJ 10.1.0 and Lucene 10.6.0. Fixes cover saved-item search,
  pagination, public/private list filtering, concurrent index updates and error
  propagation. Failed indexing now fails the build.
  [Search validation](search-validation-2026-11-20.md).
- **Database compatibility:** PostgreSQL 18 validation and a logical migration
  rehearsal cover mine and profile databases, saved lists, sequences and large
  objects. Metadata writes now propagate failures and clean up transactions.
  [Database validation](postgresql18-validation-2026-11-19.md).
- **Authentication and clients:** Nimbus replaces Apache Oltu, registry requests
  use Java's HTTP client, and browser/BlueGenes login handoff has stronger state,
  cancellation and logout handling. Real-provider validation remains outstanding.
  [OAuth scope](oauth-modernization.md).
- **BlueGenes:** a configurable primary-UI bridge preserves report, list, template
  and query links, with a documented route back to the legacy interface.
  Struts/JSP/Tiles retirement and full biological-tool validation remain separate
  work. [Paired validation](primary-ui-validation-2026-11-24.md).

## Ingestion improvement

Child-feature population now batches parent/child queries and collection writes.
On a 20,150-feature sample, elapsed time fell from **45.1 s to 3.0 s**, and SQL
statements from **44,510 to 233**, with identical relationships. The complete
optimized run reproduced all **83,013 relationships** in the restored snapshot.
These measurements validate the stage locally; a full production-build speedup
has not been measured. [Results and reproduction](child-feature-performance-2026-12-01.md).

## Recovery improvements to the existing build workflow

As Sergio clarified, incremental source updates and failure recovery are separate
topics. `project_build` already provides dump checkpoints and restart options.
This prototype explores stronger validation and stage tracking around that
workflow. Avoiding unnecessary restoration after parsing-only failures, and
resuming compatible work after a code/input correction, remain improvements to
coordinate; some retrieval paths write into the integrated database directly.

I am implementing an opt-in build runner so an interrupted or failed stage can
be retried without repeating earlier completed ingestion. It records durable
stage progress and validates database checkpoints. After partial writes, it
restores into new private database names before retrying the failed stage.
Completed conversion output can therefore be reused after a load failure.

The prototype includes bounded checkpoint retention, pins, input/artifact
fingerprints and guards against concurrent writers. Fault-injection tests have
covered partial commits, interrupted capture/restore and database restart, with
recovered fixture rows, relationships, sequences and large objects checked. All
47 disposable PostgreSQL tests pass. The real Java 21 GFF pilot completed with
300,000 genes and 600,007 objects. After interruption at 500,001 committed objects,
recovery reused conversion and repeated only loading. Final rows, IDs,
relationships, schema and sequences matched the uninterrupted control; generated
identifiers and coordinates also matched the input.

One issue remains: immediate resume was safely blocked while ten loader
connections were still open. Recovery passed after the old builder container
exited. Gradle shutdown needs hardening before automatic recovery is ready.
Representative full-mine checkpoint overhead remains unmeasured.
[Recovery validation and timings](resumable-build-validation-2026-12-03.md).

This first version retries a whole stage. Recovery after code changes,
exact-record continuation and a WAL-based checkpoint backend are later work.
It does not replace the existing builder or change production databases.
[Design](superpowers/specs/2026-12-01-resumable-mine-build-design.md) ·
[Runner and operating limits](../config/build-runner/README.md).

## Test infrastructure and validation

- A full YeastMine biological snapshot is restored in an isolated Docker test
  environment with Java 21 and PostgreSQL 15.17. It has a fresh profile database,
  local InterMine static assets, API replay and SQL-statistics capture. Using
  PostgreSQL 15 for this workload is separate from the PostgreSQL 18 compatibility
  tests. [Local test environment](local-testmine.md).
- The isolated EC2 build started after FlyMine. Converter compilation completed,
  but model creation stopped because a relative SO file path was resolved from
  the Gradle daemon directory. The new adapter resolves those paths against the
  project; the separate synthetic GFF pilot now completes all ingestion stages. It
  uses cached Java 21 artifacts and private PostgreSQL storage, with no live
  source connection. The full YeastMine ingestion result is still outstanding.
- Core, biological-module, client, migration and paired browser checks have passed
  at the revisions documented in the linked validation records. Production has
  not been upgraded by this work.

## Next work and coordination

1. **Security:** integrate the published XML and authorization fixes and their
   tests, audit trusted-file converter compatibility, and verify deployed artifacts.
   Record any private patches already applied before deciding on upgrades.
2. **Branch and release coordination:** compare our Gradle/dependency changes with
   yours, agree the Java 21 boundary for 6.0, and decide which fixes also belong in
   5.2. Pick reviewers and split non-overlapping work into small PRs.
3. **Build recovery:** discuss how the runner should fit alongside `project_build`
   and its existing dump/restore options. Agree recovery guarantees, test fixtures
   and acceptable checkpoint time/storage overhead before broader adoption.
4. **Shared validation:** combine your mini-HumanMine/deployed-service tests with
   the YeastMine and crash-recovery fixtures. Finish fresh ingestion and compare
   old/new child-feature processing from the same checkpoint.
5. **Next performance work:** profile ortholog loading, SGD integration and slow
   first-use queries while checking result fingerprints. No new query cache or
   PostgreSQL acceleration extension has been introduced.

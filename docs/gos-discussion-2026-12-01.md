# InterMine development update for Gos

1 December 2026. Work is on `nuin/intermine`, branch
`maintenance/java21-bluegenes`, with paired BlueGenes changes on
`nuin/bluegenes`, branch `maintenance/java21-intermine6`.
The aim is to coordinate these changes with your work and contribute them upstream.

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

## Test infrastructure and validation

- A full YeastMine biological snapshot is restored in an isolated Docker test
  environment with Java 21 and PostgreSQL 15.17. It has a fresh profile database,
  local InterMine static assets, API replay and SQL-statistics capture. Using
  PostgreSQL 15 for this workload is separate from the PostgreSQL 18 compatibility
  tests. [Local test environment](local-testmine.md).
- An isolated EC2 ingestion run is queued after the current FlyMine build. It
  uses private PostgreSQL/Solr volumes, pinned InterMine artifacts, copied and
  hashed file inputs, and a checkpoint before child-feature processing. SGD is
  still a live read-only source. Fresh ingestion validation is pending.
- Core, biological-module, client, migration and paired browser checks have passed
  at the revisions documented in the linked validation records. Production has
  not been upgraded by this work.

## Next work and coordination

1. Validate fresh ingestion, replay the old/new child-feature stage from the same
   checkpoint, then profile ortholog loading and SGD integration.
2. Investigate slow first-use queries while checking result fingerprints. No new
   cache layer or PostgreSQL acceleration extension has been introduced.
3. Compare our branches with your Gradle, dependency and tool updates; agree which
   changes belong in 5.2 versus 6.0 and split the non-overlapping work into PRs.
4. Agree reviewers and share useful fixtures and deployed-service tests, including
   your mini-HumanMine work, before expanding the legacy-framework removal.

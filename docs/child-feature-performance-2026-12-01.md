# Batched child-feature postprocessing

`PopulateChildFeaturesProcess` now fetches child IDs for groups of up to 1,000
parents and uses the existing object-store collection writer. It avoids loading
each child object, cloning every parent and rewriting unchanged parent rows.
Empty ontology mappings are cached too. Collection selection still uses the
existing ontology and superclass rules; this change does not revise those rules.

The conservative measured improvement is about **15×** on a 20,150-feature local
sample, with identical relationships. The complete optimized run reproduced all
83,013 relationships in the restored snapshot. Production was not changed.

## Measurements

Both versions ran with Java 21, a 2 GiB heap, PostgreSQL 15.17 and the same
isolated local database, `yeastmine_child_bench`. This is a copy of the October 7
YeastMine rc4 snapshot. The original query database and application were preserved.
The old source is from commit `302aaf88641d763aefbd33f23c7200236ae3fe57`.

| Eligible parent features | Original stage | Batched stage | Output |
| ---: | ---: | ---: | --- |
| 442 | 3.199 s | — | Baseline pilot, 73 relationships |
| 4,056 | 13.231 s | 0.780 s | Identical 851 relationships |
| 20,150 | 45.108 s; repeat 71.902 s | 2.970 s; repeat 2.275 s | Identical 4,141 relationships |
| 402,542, complete eligible set | Not timed locally | 11.729 s; harness verification 12.895 s | Identical to all 83,013 restored relationships |

Stage time includes ontology loading, reads, relationship writes and transaction
commit. It excludes JVM and connection startup. The first larger sample's complete
process wall time fell from 45.856 s to 3.804 s. These are ordinary warmed local
runs, not controlled cold-cache measurements or production runtime predictions.
The sample is stratified by ontology term and includes at least one feature from
each of the 46 represented terms. Larger samples amortize startup and mapping work;
the sampled ID constraint also gives a different query plan from the full scan.

For the 20,150-feature sample, `pg_stat_statements` counted **44,510 statements
before and 233 after**, a 99.5% reduction. PostgreSQL execution time fell from
5.671 s to 2.611 s in the first pair. These are differences for this database and
the test writer's role, without resetting global counters. They include reads,
writes and transaction/initialization statements. No CPU or allocation profile was
used to attribute the gain to one part of the combined change.

The two pilot sizes suggested roughly 15–22 minutes for a complete original local
run. Only the optimized complete run was performed. The approximately 54-minute
production stage used different data, hardware and InterMine artifacts; it is not
the denominator for any speedup reported here.

One repeat overlapped a regression fixture run. Its timing, SQL counts and output
were excluded, and the measurement was repeated with an exclusive harness lock.
Do not run fixture tests or other writers during a comparison.

## Correctness and validation

Each timing run began with only the copied database's `childfeaturessequencefeature`
table emptied. Sorted `(sequencefeature, childfeatures)` pairs matched byte for
byte between original and optimized samples. For the complete optimized output,
SQL `EXCEPT` in both directions against the saved restored table returned zero
rows. This verifies compatibility with existing output, not independent biological
truth or correctness of the historical ontology-selection rules.

Three database regression tests exercise empty and unknown types, mismatched
object/ontology classes, preserving existing relationships and parent attributes,
repeat runs, a child shared by two collections, and 1,003 parents across a batch
boundary. They pass against both implementations on the cloned YeastMine model.
The tests also compile against the standard genomic model. Full-snapshot comparison
additionally covers the deployed model's transcript subclasses and collections.

The Java module JAR build and Checkstyle pass. Aislop reports two informational
TODO markers already present in the ontology-mapping code; no blocking findings.
This does not represent a full InterMine test-suite run.
The original local mine's five biological query fingerprints also remain unchanged.

Aggregate measurements, source/dataset hashes, sample hashes and output hashes are
in [the evidence JSON](child-feature-performance-2026-12-01.json). Relationship hashes
use UTF-8, ascending numeric parent/child IDs, `|` between IDs and `\n` between
rows, without a final newline. Raw logs, SQL statistics and relationship files
remain under the ignored `intermine/build/yeastmine-test/child-features/evidence/`.

## Reproduce

Use the [local test mine](local-testmine.md), then create a separate database named
`yeastmine_child_bench` from its `yeastmine_test` database on the same local server.
PostgreSQL template copying requires stopping the local app's connections first;
restart the app afterward. Preserve the copied relationship table before clearing
it for comparisons:

```sql
CREATE TABLE childfeatures_reference AS SELECT * FROM childfeaturessequencefeature;
```

The [Java harness](../config/performance/ChildFeatureBenchmark.java) pins the writer
to this separate database at `127.0.0.1:55496`. It reads credentials and generated
model classes from the local deployment. It accepts `all` or a file containing one
parent ID per line. It neither creates databases nor clears relationship tables.

From the repository root, compile the original and current implementations into
separate directories, with the generated snapshot model ahead of the bio-core JAR:

```sh
CF_DIR="$PWD/intermine/build/yeastmine-test/child-repro"
CF_APP="$PWD/intermine/build/yeastmine-test/deploy/yeastmine/WEB-INF"
CF_CP="$CF_APP/classes:$CF_APP/lib/*:$PWD/bio/core/build/libs/bio-core-6.0.0-SNAPSHOT.jar"
CF_SOURCE="bio/postprocess/populate-child-features/src/main/java/org/intermine/bio/postprocess/PopulateChildFeaturesProcess.java"
mkdir -p "$CF_DIR/source" "$CF_DIR/baseline" "$CF_DIR/candidate" "$CF_DIR/driver"
git show "302aaf88641d763aefbd33f23c7200236ae3fe57:$CF_SOURCE" > "$CF_DIR/source/PopulateChildFeaturesProcess.java"
javac -cp "$CF_CP" -d "$CF_DIR/baseline" "$CF_DIR/source/PopulateChildFeaturesProcess.java"
javac -cp "$CF_CP" -d "$CF_DIR/candidate" "$CF_SOURCE"
javac -cp "$CF_DIR/candidate:$CF_CP" -d "$CF_DIR/driver" config/performance/ChildFeatureBenchmark.java
```

Generate the larger sample with this query in the copied database; export the IDs
as unaligned text without headers. Change the denominator to 100 or 1,000 for the
smaller samples:

```sql
SELECT id FROM (
  SELECT f.id,
    row_number() OVER (PARTITION BY f.sequenceontologytermid ORDER BY md5(f.id::text)) AS position,
    count(*) OVER (PARTITION BY f.sequenceontologytermid) AS total
  FROM sequencefeature f JOIN ontologyterm t ON f.sequenceontologytermid = t.id
) sample
WHERE position <= greatest(1, ceil(total / 20.0))
ORDER BY id;
```

In **only `yeastmine_child_bench`**, clear `childfeaturessequencefeature` before
each run. Run one version at a time, save its sorted relationship table and SQL
counter snapshots, then repeat with the other version:

```sh
java -Xmx2g -DSKIP_IDENTIFIER_CHECK=true \
  --add-opens=java.base/java.lang=ALL-UNNAMED \
  --add-opens=java.base/java.util=ALL-UNNAMED \
  --add-opens=java.base/java.io=ALL-UNNAMED \
  -cp "$CF_DIR/driver:$CF_DIR/baseline:$CF_CP" \
  ChildFeatureBenchmark "$CF_DIR/parent-ids.txt"
```

Change `baseline` to `candidate` for the optimized run. Compare sorted pairs, not
just their count. Use the standard `:bio-postprocess-populate-child-features:test`
Gradle task with a disposable `os.bio-test` database for ongoing regression checks.

Next: validate this stage on a fresh ingestion build, then profile DIOPT ortholog
conversion/integration and the SGD sources with pinned inputs. No PostgreSQL
extension or concurrent ingestion worker was needed for this improvement.

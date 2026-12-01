# YeastMine build performance baseline

The first optimization target is `populate-child-features`. It took about 54
minutes in each of the two most recent weekly builds. Together with
`diopt-orthologs` and `sgd`, it accounted for 71.4% of timed project actions on
November 28. The subsequent [batched implementation and local validation](child-feature-performance-2026-12-01.md)
show about a 15× improvement on the first larger sample with identical relationships.
Production remains unchanged.

## Evidence

Read-only SSH and SCP collected these runs from
`AllianceMineDev:/home/ec2-user/yeastmine-build/weekly/runs/`:

- `20261121T0600Z`: rc10, status `PUBLISHED`.
- `20261128T0600Z`: rc11, status `PUBLISHED`.

The private originals are under `intermine/build/ingestion-baseline/`. They are
ignored by Git. Published status means the builder passed its checks and published
artifacts; it does not establish that a deployment subsequently completed.

The ranking reads the `action ... took ... seconds` records in each
`project_build.log`. Each run contains 35 actions, whose durations exactly match
the log's final total. The repeated summary table is not counted twice.

| Stage | Nov 21 | Nov 28 | Share of Nov 28 action time |
| --- | ---: | ---: | ---: |
| Populate child features | 54m 27s | 54m 20s | 35.55% |
| DIOPT orthologs | 42m 03s | 32m 22s | 21.18% |
| SGD | 32m 11s | 22m 25s | 14.67% |
| Update publications | 12m 04s | 11m 01s | 7.21% |
| GO ontology | 5m 48s | 4m 21s | 2.85% |
| Attribute indexes | 2m 41s | 2m 09s | 1.41% |
| All project actions | 3h 01m 57s | 2h 32m 50s | 100% |

The wrapper's `RESULT` timestamps separately show:

| Phase | Nov 21 | Nov 28 |
| --- | ---: | ---: |
| Extract/stage files and refresh inputs | 33s | 31s |
| Project build, including startup overhead | 3h 03m 07s | 2h 33m 53s |
| Search index | 7m 55s | 6m 56s |
| Autocomplete index | 25s | 24s |
| Summary and WAR | 1m 05s | 1m 03s |
| Validation checks | 7m 06s | 4m 52s |
| Preflight through published status | 3h 20m 32s | 2h 47m 59s |

These are observational runs on shared infrastructure, with different release
candidates. Their difference is not a measured optimization gain. The source
action durations combine conversion and integration; these logs do not separate
Java CPU, database latency, source reads or commit time. The production builder
logs use InterMine 5.1.0 artifacts. They are not a Java 21 versus Java 8 comparison,
nor directly comparable with the local rc4 API timings.

## Experiments in priority order

1. **Child-feature postprocessing.** Profile a bounded, representative sample on
   a separate local build database. Capture SQL count/time and Java CPU/allocation
   profiles. The current implementation visits each parent and materializes its
   child collections. It also caches relationship mappings only when they are
   nonempty, so unsupported or childless types can repeat that work. These are
   code-based hypotheses, not explanations proven by the production logs. Check
   the deployed artifact before attributing its runtime to the current code.
   Compare caching empty mappings and batching collection reads independently.
   Acceptance requires identical parent-child edge sets, including empty
   collections and subtype relationships; matching row counts alone is insufficient.
2. **Ortholog conversion/integration.** Pin the input file and converter version,
   then separate parsing, identifier lookup and writes. Test streaming and batching
   before parallel workers. Any partitioning must preserve shared gene identities,
   cross-species edges, evidence and provenance.
3. **SGD database sources.** Use a fixed source snapshot for repeatable tests.
   Measure extraction query plans, round trips and integration separately. Test
   batched lookups and bounded workers only after establishing source dependencies.
4. **Database tuning or extensions.** Choose these from the profile. Current
   InterMine already uses binary PostgreSQL `COPY` and a background batch flusher.
   The existing local `pg_stat_statements` setup can measure SQL without adding
   another extension. Index construction is a small part of these builds.

PostgreSQL recommends bulk `COPY`, building appropriate indexes after a fresh
load, and measuring checkpoint and maintenance-memory settings. Those are useful
controlled experiments if the relevant stage is database-bound; they do not
establish that an extension will speed up this workload.
[PostgreSQL 15 loading guidance](https://www.postgresql.org/docs/15/populate.html).

Keep the restored query baseline intact. Ingestion writes belong in a separate
local database with explicit local connection settings. Production remains
read-only. Before a full run, measure a small sample and a larger sample to check
scaling, then record the runtime projection and correctness checks.

## Reproduce the timing ranking

```sh
python3 config/performance/build-timings.py \
  intermine/build/ingestion-baseline/20261121T0600Z/project_build.log \
  intermine/build/ingestion-baseline/20261128T0600Z/project_build.log \
  --output intermine/build/ingestion-baseline/timings-new.json
```

The output refuses overwrite and includes input SHA-256 hashes. The parser rejects
duplicate actions, missing totals and totals inconsistent with action durations.
It does not infer full-build success from a timing summary; inspect `status.json`
and the validation results as done for these two runs.

| Run | SHA-256 of `project_build.log` |
| --- | --- |
| Nov 21 | `584f8050cbd837f27f7c23edad47d106dba58c1907b5382f024f0519e4b6cf17` |
| Nov 28 | `0b4f68c5c5e00fb9d98fb8af79ee7d7a76bdf1790bcc32bdf991e9d90d834503` |

Relevant implementation: `PopulateChildFeaturesProcess`,
`ObjectStoreDataLoader`, `BatchWriterPostgresCopyImpl` and `Batch`.

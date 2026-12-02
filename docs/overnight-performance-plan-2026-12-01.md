# Deferred YeastMine performance build

The user authorized a fresh build with the optimized code on AllianceMineDev as
soon as FlyMine finishes. The proposed 22:00–06:00 window was not adopted. This
run waits for FlyMine completion and host capacity, then has an eight-hour limit.
No completion-time estimate has been measured on this host.

Installed host-side service: `yeastmine-java21-91bc36cb2e.service`, running as
`ec2-user` with a 33-hour total service limit covering wait, preparation and build.
It survives SSH disconnection and does not require the Mac to remain awake.

## Current prerequisite

The earlier FlyMine rc2 release finished successfully at 20:24 UTC on December 1.
A newer rc3 integration started at 23:56 UTC and failed at `flybase-allele-stubs`
at 00:24 UTC on December 2 (`build-release-rc3b.log`, exit 1). YeastMine must not
use the old rc2 success as permission to compete with a FlyMine retry.

The supervisor watches the latest `build-release-rc3*.log`, requiring the rc3
release completion marker, a final zero exit marker and no active FlyMine builder.
It also requires 28 GiB available memory and 70 GiB free disk. A changed release
or log name needs an explicit prerequisite update. Waiting expires after 24 hours.

## Isolated run

- Host: AllianceMineDev; directory `/home/ec2-user/intermine-java21-20261201`.
- Pinned application code: `91bc36cb2ecce06bfacb07d2ec2ba3025b8e1070`.
- Java 21, Gradle 8.14.7, PostgreSQL 15.17 and Solr 10.1.0.
- Separate Compose project, database and Solr volumes; no published host ports.
- All write aliases point to the private database service. The three database
  names are `yeastmine_java21`, `yeastmine_java21_items` and `yeastmine_java21_profile`.
- Input files and source projects are copied and hashed. SGD is a live read-only
  source, not a frozen snapshot; importers may fetch other remote resources.
- The database and configured postprocessing are the deliverable. No WAR,
  deployment, S3 publication, retention cleanup or production profile copy.

The builder has a 16 GiB Gradle heap within a 20 GiB container; database and Solr
limits are 4 GiB and 1500 MiB. These reduced limits fit the observed shared-host
capacity; they have not yet been proven sufficient for this fresh Java 21 build.
The supervisor stops the experiment at its runtime or resource limits and retains
logs and volumes. It does not retry automatically or increase memory after failure.

## Validation and follow-up

The private source preparation and Compose configuration passed; all three isolation
and FlyMine completion guard tests pass locally and on the remote Python 3.9 runtime.
Remote converter/model compilation remains the
first runtime gate before ingestion. Local launcher Aislop scan: 100, no findings.

Completed stages and integrated object counts accumulate in `timings.jsonl`.
The pipeline saves `checkpoints/before-child-features.dump` before the optimized
stage and final table counts on success. The fresh-eyes review recommended this
single-import checkpoint design instead of two complete imports.

Same-host baseline replay (`302aaf88641d763aefbd33f23c7200236ae3fe57`), exact edge
comparison, query fingerprints and ortholog/SGD analysis remain follow-up work.
The checkpoint isolates the child-feature input even though upstream SGD data
can change. A completed import alone does not prove a speedup or result equality.

See the [launcher and monitoring guide](../config/remote-yeastmine/README.md).

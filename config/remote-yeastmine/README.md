# Deferred isolated YeastMine build

This is a run-specific launcher for AllianceMineDev, not the normal release builder.
It uses locally built InterMine artifacts from
`91bc36cb2ecce06bfacb07d2ec2ba3025b8e1070`, Java 21, Gradle 8.14.7,
PostgreSQL 15.17 and Solr 10.1.0. It builds the database and runs configured
postprocessing; it does not produce or publish a WAR.

The run directory is `/home/ec2-user/intermine-java21-20261201`.
`prepare.py` verifies the Maven artifact manifest, copies the existing remote mine
and converter projects and file inputs, and records their hashes. Generated
credentials stay in that private directory. All writable database aliases point
to the isolated `database` Compose service. SGD source reads use the configured
remote source with read-only connection settings; that source is **live, not a
frozen snapshot**. Some importers can fetch external resources. Do not describe
this as a fully reproducible whole-build comparison.

The supervisor checks the most recently modified `build-release-rc3*.log` in the
FlyMine deployment directory. It requires `BUILD_RELEASE_DONE v1-2026-11 rc3`,
a final zero exit marker, no active FlyMine builder, at least 28 GiB available
memory and 70 GiB free disk. The earlier successful rc2 release is not the gate:
the rc3 retry failed at `flybase-allele-stubs` at 00:24 UTC on December 2.
The supervisor waits for a successful rc3 retry. If the target release or log
naming changes, update the prerequisite explicitly; it never treats failure or
container disappearance as success.

Resource bounds: builder 4 CPUs / 20 GiB with a 16 GiB Gradle heap; database 2 CPUs /
4 GiB; Solr 1 CPU / 1500 MiB. Stop the experiment if available host memory falls
below 1 GiB or free disk below 10 GiB. Wait for capacity for at most 24 hours;
limit the actual database build to eight hours. These are protective limits, not
runtime estimates. The supervisor stops only its Compose services and its named
one-off builder, retaining volumes and logs. It does not retry a failed import.

The first stages compile the migrated converters and build the model. Those
remote Java 21 project builds have not yet been validated; they must succeed
before any source is imported. A failure records the stage in `status.json`.
Do not restart against partially populated databases without reviewing the failure.

During import, `timings.jsonl` records completed source/postprocessing stages and
integrated object counts. `checkpoints/before-child-features.dump` preserves the
state immediately before the optimized stage. Same-host baseline replay and exact
relationship comparison are follow-up work from that checkpoint, not implemented
by this launcher. `counts.json` records the final object counts if the run finishes.

Monitoring:

```sh
sudo systemctl status yeastmine-java21-91bc36cb2e.service
cat /home/ec2-user/intermine-java21-20261201/supervisor.json
cat /home/ec2-user/intermine-java21-20261201/status.json
tail -n 20 /home/ec2-user/intermine-java21-20261201/timings.jsonl
```

The pipeline status and timings files appear only after the deferred build starts.
Stopping the supervisor uses its normal cleanup:

```sh
sudo systemctl stop yeastmine-java21-91bc36cb2e.service
```

Do not use shared weekly-build scripts, retention, S3 publication, production RDS
or production Solr for this run. No host ports are published by this Compose project.
The disposable profile database contains no production user copy.

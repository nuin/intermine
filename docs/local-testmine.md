# Local YeastMine for query experiments

The local service runs Java 21, Tomcat 9.0.124, PostgreSQL 15.17 and Solr 10.1.0.
It uses the full **October 7, 2026 R64_5_1_rc4 biological backup**, not the current
rc10 production database. The restored database contains 313 tables and occupies
16,100,392,295 bytes before runtime activity. No production userprofile was copied.

- Web application: <http://127.0.0.1:8096/yeastmine/>
- API: <http://127.0.0.1:8096/yeastmine/service>
- PostgreSQL: `127.0.0.1:55496`, database `yeastmine_test`, user `testmine`.
- Fresh local account database: `yeastmine_test_profile`.

This is a core API test environment with the snapshot's generated genomic model.
It supports identifier lookup, path queries and the basic InterMine web interface.
It does not reproduce SGD's custom displayers, enrichment configuration, templates
or the Alliance BlueGenes deployment. Keyword search and autocomplete require a
separate local index build; empty Solr cores do not validate search behavior.

InterMine JavaScript, stylesheets and fonts are served from `/yeastmine/cdn` in
the application image. They come from a checksum-verified snapshot of the
[official CDN repository](https://github.com/intermine/CDN/tree/fcaf61dfc2d46b9c16991a8f6f83dcf072388515).
The browser does not need `cdn.intermine.org`. Two broken, unused version aliases
in that upstream snapshot are omitted; valid aliases are copied as regular files
so Tomcat can serve them. Third-party integrations such as Google Charts retain
their own network requirements.

## Use the installed environment

Run from the repository root:

```sh
python3 config/local-testmine/manage.py status
python3 config/local-testmine/manage.py start
python3 config/local-testmine/manage.py stop
python3 config/local-testmine/manage.py restart
```

Stop and restart preserve the PostgreSQL and Solr volumes. The application and
databases use an internal Docker network. A fixed-destination TCP gateway exposes
only loopback ports; the application has no external network. This also allows
Docker Desktop to publish ports for the isolated services. Tomcat listens on 8096
internally because InterMine fetches its query XSD through its configured URL.

Generated state is ignored by Git under `intermine/build/yeastmine-test/`.
The directory is private to the local user. The database password is in `.env`;
the local `admin@local.test` password is in `model/admin-profile.xml`. Application
images and WARs contain these local credentials: keep these artifacts local.

## Record an experiment

Requires macOS or Linux, Python 3.10+, a local `psql` client and Node with JSON reviver source
support (Node 22 or newer). Docker must be running.

On this Mac, PostgreSQL 18's client is installed but not linked into the default
shell path. Before benchmarking, use:

```sh
export PATH="/opt/homebrew/opt/postgresql@18/bin:$PATH"
```

```sh
python3 config/local-testmine/manage.py restart
python3 config/local-testmine/manage.py benchmark --label before-change
# Apply the intended change to this local stack, then:
python3 config/local-testmine/manage.py benchmark --label after-change \
  --baseline intermine/build/yeastmine-test/evidence/before-change/api.json
```

Each unique label creates `evidence/LABEL/` with the exact workload, API results,
before/after PostgreSQL snapshots and SQL deltas. Existing labels are refused.
Five queries cover ACT1 lookup, GO annotations, proteins and two gene pages, with
five repeats each. The dataset label includes the archive name and SHA-256.
Every run must match all five row counts and fingerprints in the checked-in
snapshot reference before `api.json` is accepted. This reference is tied to the
verified archive digest and model. It guards against regressions; it is not an
independent biological truth set. `api-unverified.json` is retained for diagnosis
if the comparison fails. Later baseline comparisons check the same fingerprints.

The helper pins the generated state directory, credentials and local Docker Unix
socket, regardless of ambient Compose variables. It refuses remote Docker hosts.
Benchmark processes strip ambient PostgreSQL routing settings and API tokens.

Restart before **both** sides when comparing first-use behavior. Application
restart does not clear the operating-system or PostgreSQL caches. Fully warmed
queries may use InterMine's existing cache and generate no SQL against the mine.
These local timings are not comparable to production RDS timings. PostgreSQL 15
statistics can detect global resets and counter regressions, but not every
targeted reset that regrows between snapshots.

## Install from a verified backup

The setup requires the current branch's built artifacts:

- `intermine/webapp/build/libs/intermine-webapp-6.0.0-SNAPSHOT.war`
- `testmine/webapp/build/libs/webapp.war`

Build these with the repository's normal Java 21 workflow first. The Employee WAR
provides the resolved core dependency set; its `dbmodel.jar`, configuration and
test accounts are excluded. The generated biological classes come from the
restored database's model. Artifact hashes are recorded in `evidence/runtime-inputs.json`.

Allow at least 30 GiB of disk space for the database, backup and build artifacts.
This setup was tested with a 16 GiB Docker VM. Container memory limits are 3 GiB
for PostgreSQL, 3 GiB for the application, 1.5 GiB for Solr and 3 GiB for the
temporary builder. Account for other running applications as well.

```sh
python3 config/local-testmine/manage.py init
```

Copy the authorized biological custom-format dump and its SHA-256 sidecar into
`intermine/build/yeastmine-test/input/`. The sidecar must name the supplied file.
The validated snapshot is `yeastmine_R64_5_1_rc4.dump`, SHA-256
`10dce4d2a905602d4aed1d14c4b8bfc315f194214da4e6af22531a9b3a17d79b`.

```sh
python3 config/local-testmine/manage.py restore \
  --archive intermine/build/yeastmine-test/input/yeastmine_R64_5_1_rc4.dump \
  --checksum intermine/build/yeastmine-test/input/yeastmine_R64_5_1_rc4.dump.sha256
curl -fsSL https://repo.maven.apache.org/maven2/org/apache/tomcat/tomcat/9.0.124/tomcat-9.0.124.zip \
  -o intermine/build/yeastmine-test/input/tomcat-9.0.124.zip
curl -fsSL https://codeload.github.com/intermine/CDN/tar.gz/fcaf61dfc2d46b9c16991a8f6f83dcf072388515 \
  -o intermine/build/yeastmine-test/input/intermine-cdn-fcaf61dfc2d46b9c16991a8f6f83dcf072388515.tar.gz
python3 config/local-testmine/manage.py prepare
python3 config/local-testmine/manage.py profile
python3 config/local-testmine/manage.py start
python3 config/local-testmine/manage.py benchmark --label initial
```

`restore` rejects nonempty databases, checks the dump, stops on restore errors,
enables local `pg_stat_statements`, analyzes the restored tables and extracts the
model metadata. `prepare` checks Tomcat's published SHA-512, creates a stack-owned
Java 21 build image, generates the genomic classes, verifies the WAR's class
providers and builds the application image. It also checks the CDN archive's
SHA-256 and requires every configured CDN resource to exist locally. Use Python
3.10.12 or newer for safe archive extraction. It compares the input model with the
database, generates into a fresh source directory and checks the compiled class
set. `profile` refuses existing user tables, views or sequences, holds an exclusive
setup lock and seeds one local administrator. Its schema, metadata and
account steps use separate JVMs because schema creation closes its connection pool.

Setup refuses to overwrite initialized credentials, existing application staging
or populated databases. A failed restore or profile creation may leave partial
local state; inspect the private logs before explicitly resetting it. There is
no automatic reset or retry that deletes data.

## Rebuild and optional search

Stop the stack, move `deploy/yeastmine` to an unused backup name inside the state
directory, then run `prepare` and `start` again. Keep `model/admin-profile.xml`:
rebuilding reuses its password and leaves the profile database intact. Do not rerun
`profile` against an initialized database. Refresh the core build artifacts before
testing changes to InterMine itself.

```sh
python3 config/local-testmine/manage.py search
```

This optional command rebuilds only this stack's keyword and autocomplete indexes.
It is not part of the query-performance baseline and has not been timed on the full
snapshot. Check `logs/search.log` and actual search results before using it for
search experiments. The local properties intentionally define a small set of class
keys and autocomplete fields; they do not assert parity with production search.

For an intentional full reset, first stop this stack and back up any experiments.
Using the same local Docker context verified by `manage.py status`, remove this
project's containers and volumes explicitly:

```sh
docker compose --project-name intermine-yeastmine-test \
  --env-file intermine/build/yeastmine-test/.env \
  -f config/local-testmine/compose.yaml down --volumes
```

This deletes the local test database and Solr indexes. Then move its ignored state
directory to an unused backup name and repeat initialization and restore. Merely
stopping containers does not release their volume references. Do not remove the
separate `intermine-pg18-validation` volume or run a global Docker prune.

## Validation on November 27, 2026

The archive checksum passed. The full restore took 208 seconds including analysis.
The generated model compiled 274 Java sources. WAR validation found one provider
for each of 40,332 runtime classes and all 25 required providers. The local home
page returned HTTP 200; the API reported version 36 and the genomic model.

After a full stack restart, the five workloads returned 1, 21, 1, 100 and 100 rows.
Repeated medians were 8.3–11.1 ms in that run. The SQL comparison captured 25
statement patterns. A previously warmed run produced no mine SQL deltas; this is
evidence of existing caching, not a new optimization. The next experiment should
investigate the first-use SQL and fetch sizes before adding another cache.

The earlier Employee validation containers were already stopped when checked;
this setup did not start, reset or remove them. Production RDS was not changed.

Final verification on November 30 matched both the pinned snapshot reference and
the saved baseline for all five queries, with deliberately conflicting ambient
database routing and a dummy API token. The SQL interval contained 25 statement
patterns. Seventeen local Python tests, the 16 MiB gateway regression and the
real PostgreSQL view/sequence preservation checks passed; Aislop scored 100 with
no findings. The existing benchmark suite also passed 32 Node and 12 Python tests.

Code commit `4cabeeb02bbd3bac12d54c474a75fe99a10f2645` passed all eight
[InterMine CI jobs](https://github.com/nuin/intermine/actions/runs/46466649290)
and [Checkstyle](https://github.com/nuin/intermine/actions/runs/46466649088).

The final review added guards for ambient connection settings, remote Docker
contexts, existing profile views/sequences, concurrent profile setup, stale model
sources and initially incorrect query results. Database health now waits for the
TCP server rather than the temporary initialization socket. The gateway regression
receives and hashes a complete 16 MiB export after half-closing the request.

The November 30 browser follow-up reproduced remote CDN timeouts even though the
home page itself returned HTTP 200. The application now bundles the pinned CDN
snapshot, and its build verifies all 28 configured asset paths. With requests to
`cdn.intermine.org` blocked, a browser reload reached DOM ready in 256 ms and full
load in 270 ms, loaded eight CDN resources locally, and produced no JavaScript
exceptions or dialogs. The empty RSS configuration now skips its unnecessary DWR
request. The legacy page still lacks mine-specific logo/favicon assets; those
404s are separate from the fixed script-loading failure.

The final rebuilt application passed the five query result/hash comparisons in
`evidence/local-cdn-final/`. Repeated medians were 8.4–13.1 ms. Twenty local Python
tests and ten browser regression tests passed, and the Java 21 core WAR built.
This validates local asset loading and the bounded API workload, not every legacy
UI interaction or search indexing.

Run the unit and gateway checks with:

```sh
python3 -m unittest discover -s config/local-testmine
node --test config/local-testmine/gateway.test.cjs
```

The profile-preservation integration check uses a disposable, network-isolated
container; it does not use the installed test mine:

```sh
docker run --rm -d --name intermine-yeastmine-guard-check --network none \
  -e POSTGRES_PASSWORD=local-guard-fixture intermine-local-testmine-postgres:15.17
# Wait for pg_isready in this container before running the check.
python3 config/local-testmine/verify_profile_guards.py
docker stop intermine-yeastmine-guard-check
```

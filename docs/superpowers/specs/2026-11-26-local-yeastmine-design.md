# Local YeastMine test environment

The user requested a local test mine after production profiling remained read-only.
Use a full biological snapshot to support real query experiments. The optional size
question offered a full copy or a small fixture; the user explicitly selected the
full copy. An existing October 7 R64-5-1 rc4 backup is the
source, not a fresh export of the current rc10 deployment. Label that distinction.

Run an isolated PostgreSQL 15 database with local pg_stat_statements enabled,
InterMine from the Java 21 maintenance branch, and Solr 10. Publish only loopback
ports. Runtime containers use an internal network so configuration errors cannot
write to production. Preserve existing Employee runtime databases and all other
containers. Create a fresh local userprofile; do not copy production accounts.

Use the model stored in the biological database and generate its classes with the
current runtime. Package current core web resources and minimal biological configuration rather than
deploying a WAR containing production connection properties. Keep snapshots,
generated credentials, compiled artifacts and detailed inventory in ignored build
storage. Track reusable setup code and public operator instructions.

Success means a running local service returning the genomic model and known ACT1
results, repeatable query benchmarks, real SQL counter deltas, and documented
startup/shutdown/rebuild commands. Validate archive integrity, restore failures,
model identity, local-only connection configuration and preservation of prior
fixtures. Local timings compare changes on this machine; they do not predict RDS
latency. SQL/index/cache experiments become possible but are not required to claim
this setup is complete.

The query-test runtime uses the core API and generated genomic classes. The older
biological overlay has conflicting runtime libraries; importing its custom UI is
outside this setup. Solr cores are isolated and available, but keyword indexing
remains an explicit optional operation, separate from path-query validation.

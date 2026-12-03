# Resumable InterMine builds

Status: approved 2 December 2026; implementation and isolated validation underway.

The user wants an interrupted or failed mine build to recover without repeating
all completed work. The first version should recover at conversion, integration
and postprocessing boundaries. It will repeat the interrupted stage from a known
state; continuing at the exact failing record is later work.

## Current behavior and scope

- The legacy `project_build`, inspected in the neighboring FlyMine checkout,
  supports `dump="true"` boundaries, restoring the last dump with `-l`, and
  skipping earlier actions without restoring with `-r`. Its presence does not
  prove that a particular deployment creates usable checkpoints.
- [IntegratePlugin](../../../plugin/src/main/groovy/org/intermine/plugin/integrate/IntegratePlugin.groovy)
  exposes single-source `retrieve` and `load` actions. Retrieval recreates the
  shared items database; a load can reuse completed conversion output.
- [ObjectStoreDataLoader](../../../intermine/integrate/src/main/java/org/intermine/dataloader/ObjectStoreDataLoader.java)
  requests batch commits every 500,000 objects. A failed source may therefore
  leave committed writes. A log marker or a successful process restart cannot
  establish that rerunning it in place is safe.
- Retrieval is not universally read-only against the mine: the XML retrieval
  path in `IntegrateUtils` calls an integration writer directly. Custom converters
  and postprocessors also need explicit side-effect classification.
- Our [isolated runner](../../../config/remote-yeastmine/pipeline.py) records stage
  timings and one child-feature checkpoint. It has no general restore/resume path.

Implement a reusable orchestration package under `config/build-runner/` in this
repository, initially used by the isolated Java 21 YeastMine adapter. Use the
existing Gradle tasks and PostgreSQL tools. Python is already used for build
supervision; the journal can use its standard-library SQLite support. The precise
supported Python version must match the chosen runner image and be checked at
startup; the existing host supervisor runs Python 3.9.

This is a candidate-build feature. Initial support is one runner host, persistent
run storage and a dedicated PostgreSQL cluster with disposable build databases.
No changes to live mines, RDS settings, shared profile databases or active FlyMine
jobs. Do not replace the already queued runner while it is active. The neighboring
Alliance builder is being edited separately; its deployment adapter is follow-up
integration rather than an edit to that working tree.

## Approaches considered

| Approach | Benefits | Costs / decision |
| --- | --- | --- |
| Durable stage journal plus logical database checkpoints | Portable, explicit recovery, uses existing Gradle boundaries; preserves completed conversion output | Proposed first version. Full checkpoint capture and restore take time and space; measure them before a realistic rollout. |
| Physical backup plus PostgreSQL WAL restore points | Avoids a full backup after every stage | Later checkpoint backend if measurements justify it. Requires archive continuity, timeline handling and recovery of an isolated whole cluster. |
| Record-level cursors and idempotent chunks | Can preserve progress inside very long stages | Later importer/loader work. Requires stable ordering and durable integration mappings; a last-seen ID alone is insufficient. |

The recommended approach is the first. This is an engineering proposal, not a
choice already approved by the user. Do not implement all three at once.
PostgreSQL documents that [WAL recovery restores a whole cluster and needs a
physical base backup](https://www.postgresql.org/docs/15/continuous-archiving.html).
Database-template copying is another possible backend, but it still copies data,
has connection restrictions and can impose checkpoint overhead; it is not a
free snapshot. See [CREATE DATABASE](https://www.postgresql.org/docs/15/sql-createdatabase.html).

## Run and stage contract

Each run has an immutable identifier, ordered stage plan, artifact/input hashes,
database ownership record, persistent journal and separate logs for every attempt.
The generated model, priorities, configuration, converter artifacts and relevant
input files belong in stage fingerprints. Store secret references, not passwords
or access tokens, in manifests and logs.
Exclude attempt IDs, temporary database-generation names and log paths from
semantic fingerprints; recovery must not invalidate itself by changing those values.

The initial adapter expands the supported project into:

1. Compile/model setup.
2. Retrieve/convert source A, then load source A; repeat in project order.
3. Each configured postprocess, including individual source postprocessors where
   `do-sources` would otherwise hide multiple stages.
4. Search index construction and final validation as distinct stages.

Represent direct loaders as their actual operations. Do not invent an empty
conversion success or assume that all retrieval stages only write the items DB.
Reject unsupported project constructs or undeclared external writes before starting.
Publication and deployment are outside this first adapter and cannot occur on resume.

Journal states include pending, running, validating, checkpointing, complete,
failed/interrupted, restoring and paused. A stage is complete only after its
process succeeds, its declared validators pass and its checkpoint is durably
published. SQLite transactions must use durable settings. On startup, a leftover
running/checkpointing/restoring attempt is uncertain, not successful.

Use an exclusive run lock and a host-side database-target lock held across child
process execution and recovery. Refuse a second runner targeting the same owned
databases. Multi-host writers and external maintenance writers are unsupported.
Before recovery, prove the prior run's processes and database writers have stopped;
do not terminate unrelated sessions to acquire this guarantee.

## Checkpoint and restore contract

Initial implementation checkpoints all build-owned write databases after every
successful database-mutating stage. This includes the mine, items and disposable
profile database, while all build writers are stopped. Completion after retrieval
therefore preserves its items for retrying a later failed load.

Capture custom-format PostgreSQL dumps in a new temporary checkpoint directory.
Record database identities, schema/sequence metadata, row counts, required large
objects, artifact hashes and the stage boundary. Check command exit status,
archive readability and file checksums. Publish files and the manifest atomically
with the required filesystem syncs, then commit the journal's completed-stage
pointer. A readable archive is not proof of restoration; recovery tests must
exercise actual restores and compare their contents.

If capture fails or the process dies before that final journal transaction, the
previous checkpoint remains authoritative. The current stage may have to repeat,
even if its Gradle command had already returned success. Never advance the pointer
because a dump filename or partial output directory exists.

Resume performs these steps under the locks:

1. Validate run, stage fingerprints, checkpoint manifest and required files.
2. Determine the last complete boundary and show the recovery action.
3. Restore the checkpoint into fresh, run-owned database names. Use fail-fast
   restore commands and validate the restored schema, rows, sequences and required
   large objects against the recorded checkpoint.
4. Publish one complete active-database mapping and regenerate the entire mine
   properties file atomically. New Gradle processes read this mapping; partially
   restored generations never become active.
5. Rerun the interrupted stage and then its successors. Keep prior successful
   attempts as history; logs are never overwritten.

An interrupted restore repeats into a new generation from the same checkpoint.
The old working databases remain quarantined until the new generation validates.
Cleanup is limited to databases/artifacts recorded as owned by this run, with
explicit retention rules. A corrupt latest checkpoint stops with a diagnostic and
identifies any earlier intact checkpoint; it does not silently fall back or start
a full rebuild. An operator can explicitly select the earlier boundary.

## Files, search and external inputs

Only versioned read-only inputs and declared run-owned outputs are supported.
Stage output files are written in attempt-specific locations and published by
manifest after validation. A retry starts with clean attempt outputs; undocumented
converter caches cannot silently become authoritative input.

Search failures restart index construction in an attempt-specific candidate core
from the completed database. Keep any previous valid candidate until replacement
passes validation. A search-stage failure must not trigger biological reintegration.
A postprocess that mixes database and index writes needs a specific recovery
adapter; treat unclassified mixed side effects as unsupported.

Completed conversion output can be reused after a load failure without querying
the source database again. A failed conversion against a live external database
cannot promise identical input on retry. Require a frozen source or an explicit
refresh operation that records a new extraction attempt and invalidates affected
stages. Never imply that a timestamp alone freezes an external source.

For the initial YeastMine adapter, support an explicit refresh only when the
interrupted stage is the live-source conversion itself. Restore the checkpoint
before that conversion, record the operator's refresh choice and a new extraction
attempt, then repeat it against the live source. This does not promise identical
source data. It does not reuse any output from the failed extraction. Refresh of
an already completed conversion or changed file inputs requires the later replan
operation. Without frozen input or this explicit choice, resume stops with a
clear explanation. This restricted refresh is part of the first implementation,
not deferred general dependency-aware replanning.

## Changed code or inputs

`resume` requires compatible fingerprints. A converter or input fix is a separate
replan operation that finds the earliest affected stage and validates the retained
prefix before selecting a checkpoint. Reused converter types, generated-model
changes, integration priorities and shared libraries may affect earlier stages.
If dependency coverage cannot prove a prefix compatible, refuse to preserve it.

The initial implementation can conservatively reject changed fingerprints and
report the earliest known affected boundary. Support for applying a localized fix
and reusing a proven prefix is a subsequent increment of this design, required
before advertising general recovery after code changes. Some model/schema changes
legitimately require a fresh build; there is no unsafe force-resume option.

## Operator experience

Illustrative interface; final command spelling is an implementation choice:

```text
mine-build status RUN
  conversion:orthologs   complete
  load:orthologs         interrupted (attempt 1)
  recovery              restore checkpoint after conversion:orthologs

mine-build resume RUN
  validate → restore → retry load:orthologs → continue
```

`pause` stops at the next validated boundary. Termination during a stage marks it
interrupted and stops only that run's child processes; the next resume restores
first. `status` shows completed stages, object counts, checkpoint age/size, attempts
and the failure location. No automatic retry loop for data errors. Expose a recovery
preview before writes, and retain a clear exit status for automation.

## Storage and performance limits

Keep the latest two complete checkpoint sets by default, plus at most one capture
in progress. Delete an older checkpoint only after publishing its successor and
confirming no active restore uses it. Reserve space for archives, the current
databases, one restore generation, WAL and logs. Never delete the last usable
checkpoint to make an unsafe stage fit.

Allow an operator to pin a complete checkpoint before an experiment or planned
fix; pinned sets count against the same storage budget and are not pruned
automatically. The two-checkpoint default guarantees a recent recovery boundary,
not arbitrary historical rewind. If a fix affects stages older than every retained
compatible checkpoint, report that limit and require an explicit new run from an
available earlier boundary or a fresh build. Never treat a newer incompatible
checkpoint as usable merely to avoid repeating work.

Storage checks run before capture/restore and during long subprocesses; a resource
limit leaves recovery evidence intact. This cannot protect against loss of the
underlying persistent disk. Off-host backup and host-replacement recovery are
separate infrastructure work.

Measure capture time, restore time, archive bytes and WAL growth on small and
representative fixtures. Report checkpoint overhead separately from ingestion.
Do not invent a full-build ETA or deploy frequent full dumps to large builds until
the measured overhead and storage budget are acceptable. A WAL backend is a later
response to measured overhead, not an untested shortcut in the first release.

## Acceptance and implementation sequence

1. Implement journal, ownership, fingerprint and atomic checkpoint contracts with
   a small deterministic fixture. No live build replacement.
2. Prove recovery against real disposable PostgreSQL: kill the runner during
   conversion, after committed load batches, during checkpoint creation, between
   checkpoint publication and journal commit, and during restore. Kill/restart the
   database container as well as the runner. Resume to the same final rows,
   relationships, IDs, sequences and required large objects as an uninterrupted run.
3. Verify no repetition of earlier complete stages, no duplicate effects, rejection
   of a second writer, corrupted checkpoints and incompatible inputs, and retention
   of the previous checkpoint after simulated disk/capture failures. Ensure a
   failed index rebuild never changes the completed biological database.
   Test explicit live-source refresh separately from unchanged-input recovery,
   and prove that unapproved refresh and incompatible historical rewind are refused.
4. Exercise the supported Gradle retrieve/load path and a postprocess with fault
   injection, then the isolated YeastMine adapter. Include a source above the
   loader's batch-commit threshold; mock subprocess tests alone are insufficient.
5. Measure overhead on the isolated EC2 environment after FlyMine, then decide
   whether logical checkpoints are suitable for a realistic build. Keep heavy
   validation off the user's Mac. Coordinate the normal builder adapter separately.
6. Add dependency-aware recovery after localized fixes; later prioritize exact
   record/chunk resume for the slowest measured importer.

Pass criteria are recovered data matching the uninterrupted control and preserved
completed work, not merely a zero exit code or a printed success marker. Production
adoption remains a separate deployment decision after this evidence exists.

## Design review

A separate builder review identified two scope questions: how the first adapter
handles interrupted live SGD conversion, and how retained checkpoints limit
recovery after fixes. The proposed engineering decisions above make limited,
explicit live-source refresh part of the first increment and add checkpoint
pinning with a bounded storage budget. Arbitrary old rewinds are not promised.
The user approved implementation on 2 December 2026. The experimental runner and
Gradle adapter are under `config/build-runner/`; production adoption remains
separate from the current isolated validation.

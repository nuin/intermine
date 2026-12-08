# Development checkpoint — 8 December 2026

**Security comes first.** The [security review](security-review-2026-12-08.md)
confirms missing XXE protections and incomplete authorization fixes in our local
Java 21 branch. Production patch status requires separate verification. Earlier
functional validation is not security clearance for these new advisories.

## Saved work

The InterMine checkout is on `maintenance/java21-bluegenes` at `87e18dbb87`, pushed
on 3 December. There are no newer local InterMine commits or tracked source edits
at this checkpoint. Existing unrelated untracked files were left alone.

| Area | Last verified result | Remaining work |
| --- | --- | --- |
| Platform | Java 21 candidate, PostgreSQL 18 compatibility, Solr 10, authentication changes and BlueGenes primary-UI bridge validated at their documented revisions. | Integrate the newly published security fixes; complete release and deployment validation. |
| Ingestion | Child-feature sample: 45.1 s to 3.0 s with identical relationships; complete optimized snapshot output matched 83,013 edges. | Full fresh YeastMine build on EC2, then broader ingestion profiling. |
| Recovery | 47 tests passed. After interruption at 500,001 committed objects, recovery reproduced 600,007 final objects and reused completed conversion. | Stop Gradle's remaining writers before immediate resume; measure full-mine checkpoint costs. |
| Queries | Full local YeastMine snapshot and profiling tools are available. | Measure further improvements while preserving results; no new query cache or PostgreSQL acceleration extension has been added. |

The [recovery evidence](resumable-build-validation-2026-12-03.md) records that the
large comparison passed only after the old builder container exited. Both the
local recovery-test database and the separate EC2 pilot database were stopped
after those tests, with evidence retained. This is their last observed state,
not a fresh infrastructure inspection.

## Claude / Alliance BlueGenes handoff

Local `agr_bluegenes` is on `design/other-mines-fix` at `ad9d5b3d`. Its separate
`.claude/worktrees/dev-local` worktree is on `design/tool-loading-bar` at
`235dcdc3`, with an uncommitted `package-lock.json` change. Recent history includes
the results-page merge, revisions to other-mine links/species matching and tool
loading indicators. These new changes have not yet been reviewed or tested in
this thread. Do not overwrite that worktree when reconciling the UI changes.

## Sergio's clarification

Incremental source updates and recovery after failure are separate work.
`project_build` already supports `dump="true"`, restoration with `-l`, and
continuation without restoration with `-r`. Our contribution should build on this
workflow: verified checkpoints, explicit stage records and reusable conversion.

Future recovery improvements should distinguish parsing-only failures from
partial integration writes. Avoid restoring the integrated database only when a
source's declared and verified side effects make that safe; XML/direct loaders
can write during retrieval. The current prototype restores owned databases and
rejects changed code/inputs. Compatible recovery after a parser or data correction
is still future work. Diagnose the failure before retrying.

## Next order

1. Verify deployment protection and integrate/test the security fixes.
2. Review Claude's BlueGenes changes and reconcile the worklist.
3. Finish Gradle shutdown handling and coordinate phase-aware recovery with Gos
   and Sergio; design compatible recovery after code/input corrections separately.
4. Validate fresh YeastMine ingestion on EC2, then continue query performance work.
5. Supply verified mine metadata for the registry refresh.

The [worklist](development-worklist.md) tracks these priorities. Shared Alliance
login remains internal Alliance work and is excluded from the Gos discussion.

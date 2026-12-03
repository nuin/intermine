# Development worklist

Updated 2026-12-03 from the user's selected order. Retain the InterMine and BlueGenes
names and collaborate with Gos Micklem on upstream integration.
The [Gos update](gos-discussion-2026-12-01.md) covers code, infrastructure,
performance and upstream coordination. Shared Alliance login is internal Alliance work.

| Item | Status | Scope |
| --- | --- | --- |
| Query efficiency and result quality | Current priority | Full October 7 rc4 YeastMine snapshot restored locally with Java 21 and local SQL statistics. Biological queries and restart checks pass. Investigate first-use SQL/fetch sizes, then measure one improvement while preserving result fingerprints. Warm results already use InterMine caching. Production remains read-only. See the [local test mine](local-testmine.md), [original baseline](query-performance-validation-2026-11-25.md) and [profiling guide](query-performance.md). |
| Ingestion and build efficiency | First optimization validated locally | Batched child-feature reads/writes: 45.1 s to 3.0 s on the first 20,150-feature sample, identical relationships; full optimized output matches all 83,013 restored edges. Production unchanged. Next validate a fresh build, then profile ortholog loading and SGD. See the [measurements and reproduction guide](child-feature-performance-2026-12-01.md) and [production baseline](ingestion-performance-2026-11-30.md). |
| Recoverable mine builds | Experimental; recovery matches control after writer shutdown | 47 PostgreSQL tests pass. The Java 21 EC2 pilot recovered after 500,001 committed objects and matched all 600,007 final objects; completed conversion was reused. Immediate resume refused while ten loader connections remained open, then passed after the builder container exited. Next: harden Gradle shutdown and measure representative full-mine checkpoint overhead. Changed code/inputs require a new run. See [validation](resumable-build-validation-2026-12-03.md), the [operator guide](../config/build-runner/README.md) and [design](superpowers/specs/2026-12-01-resumable-mine-build-design.md). |
| Shared Alliance login | Assessment ready for Alliance discussion | Cognito as an optional OIDC provider; retain each mine's profile database and explicitly link identities to existing profile IDs. YeastMine schema and aggregate counts inspected read-only. No login or account migration implemented. See the [internal profile assessment](cognito-profile-assessment-2026-12-01.md). |
| 1. Product renaming | Discarded | No Alluvium rebrand. |
| 2. Biological workflow validation | Queued | Small genomic mine; gene reports, tools, enrichment, exports and scientific correctness. |
| 3. BlueGenes primary UI | Complete | Configurable entry bridge, preserved report/list/template/query links, capability errors and paired production-browser validation. See the [validation record](primary-ui-validation-2026-11-24.md). |
| 4. Legacy UI/runtime retirement | Queued | Feature/route inventory, missing administration/configuration, then remove Struts/JSP/Tiles/DWR from the default deployment. |
| 5. Dependency and release work | Queued | Remaining advisories, operator migration, full integration/release checks and review. |

Java 21 readiness and paired authentication are complete; see
[java21-auth-decisions-2026-11-24.md](java21-auth-decisions-2026-11-24.md).
The completed primary UI phase does not claim completion of the queued biological
or legacy work. Rollback remains available by clearing `bluegenes.primary.url` and
rebuilding/redeploying the WAR; see the [operator guide](bluegenes-primary-ui.md).

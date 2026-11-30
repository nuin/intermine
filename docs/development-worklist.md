# Development worklist

Updated 2026-11-30 from the user's selected order. Retain the InterMine and BlueGenes
names and collaborate with Gos Micklem on upstream integration.

| Item | Status | Scope |
| --- | --- | --- |
| Query efficiency and result quality | Current priority | Full October 7 rc4 YeastMine snapshot restored locally with Java 21 and local SQL statistics. Biological queries and restart checks pass. Investigate first-use SQL/fetch sizes, then measure one improvement while preserving result fingerprints. Warm results already use InterMine caching. Production remains read-only. See the [local test mine](local-testmine.md), [original baseline](query-performance-validation-2026-11-25.md) and [profiling guide](query-performance.md). |
| Ingestion and build efficiency | Baseline collected; next experiment selected | November 21 and 28 production build logs identify child-feature postprocessing (~54 minutes), ortholog loading and SGD as 71% of timed work. Profile child-feature processing on a separate local database first; test preprocessing, batching, bounded parallelism and database changes against identical outputs. See the [ingestion baseline](ingestion-performance-2026-11-30.md). |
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

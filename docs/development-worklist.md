# Development worklist

Updated 2026-12-09. The official security fixes pass local Java 21 and WAR
verification; independent audit and production deployment verification come next.
Retain the InterMine and BlueGenes
names and collaborate with Gos Micklem on upstream integration.
The [Gos update](gos-discussion-2026-12-01.md) covers code, infrastructure,
performance and upstream coordination. Shared Alliance login is internal Alliance work.
See the [8 December checkpoint](development-status-2026-12-08.md),
[baseline security findings](security-review-2026-12-08.md) and
[9 December security validation](security-validation-2026-12-09.md).

| Item | Status | Scope |
| --- | --- | --- |
| Published security advisories | Ported and locally validated; audit/deployment pending | GHSA-qwg8-vp66-4q94 and GHSA-vmm3-v783-wgpg: all six upstream implementation changes and accompanying regressions integrated, preserving stronger admin/CSRF, OAuth and registration protections. DWR debug and Safari GET exception disabled. Java 21: 2,523 JVM tests, 33 live WAR tests, 10 browser-session unit tests passed; Checkstyle has zero errors. Claude should audit the security diff and remaining XML paths. Production artifacts/private patches were not inspected or changed. See [exact provenance and limitations](security-validation-2026-12-09.md). |
| Query efficiency and result quality | Resume after security work | Full October 7 rc4 YeastMine snapshot restored locally with Java 21 and local SQL statistics. Biological queries and restart checks pass. Investigate first-use SQL/fetch sizes, then measure one improvement while preserving result fingerprints. Warm results already use InterMine caching. Production remains read-only. See the [local test mine](local-testmine.md), [original baseline](query-performance-validation-2026-11-25.md) and [profiling guide](query-performance.md). |
| Ingestion and build efficiency | First optimization validated locally | Batched child-feature reads/writes: 45.1 s to 3.0 s on the first 20,150-feature sample, identical relationships; full optimized output matches all 83,013 restored edges. Production unchanged. Next validate a fresh build, then profile ortholog loading and SGD. See the [measurements and reproduction guide](child-feature-performance-2026-12-01.md) and [production baseline](ingestion-performance-2026-11-30.md). |
| Recoverable mine builds | Shutdown/status hardened locally; EC2 repeat pending | At `6f69a6fa3b`, 66 disposable PostgreSQL tests pass, including detached-worker cleanup; real Java 21/Gradle shutdown also passes locally. Attempt failure states, checkpoint status and CI coverage are implemented. The earlier EC2 pilot matched all 600,007 final objects after stopping the builder; immediate resume with the new code still needs an AllianceMineDev rerun. Measure full-mine checkpoint overhead before rollout. Changed code/inputs require a new run. See [local follow-up](resumable-build-validation-2026-12-09.md), [EC2 evidence](resumable-build-validation-2026-12-03.md) and [operator guide](../config/build-runner/README.md). |
| Shared Alliance login | Assessment ready for Alliance discussion | Cognito as an optional OIDC provider; retain each mine's profile database and explicitly link identities to existing profile IDs. YeastMine schema and aggregate counts inspected read-only. No login or account migration implemented. See the [internal profile assessment](cognito-profile-assessment-2026-12-01.md). |
| Claude / Alliance BlueGenes review | Security audit and Legacy UI inventory next | Audit this security port, especially AdminAccess, OAuth, ProfileManager and remaining XML paths. UI work was last inspected at 235dcdc3 on design/tool-loading-bar on 8 December, with an uncommitted package-lock.json change; recheck Claude's worktree before integration. Review results-page, other-mine links and loading indicators. See [handoff](development-status-2026-12-08.md). |
| Registry refresh | Details to verify | Prepare each mine's icon, deployment/version/organism information and maintainer contacts for Gos after the security work. No submission sent. |
| 1. Product renaming | Discarded | No Alluvium rebrand. |
| 2. Biological workflow validation | Queued | Small genomic mine; gene reports, tools, enrichment, exports and scientific correctness. |
| 3. BlueGenes primary UI | Complete | Configurable entry bridge, preserved report/list/template/query links, capability errors and paired production-browser validation. See the [validation record](primary-ui-validation-2026-11-24.md). |
| 4. Legacy UI/runtime retirement | Queued | Feature/route inventory, missing administration/configuration, then remove Struts/JSP/Tiles/DWR from the default deployment. |
| 5. Dependency and release work | Queued | Remaining advisories, operator migration, full integration/release checks and review. |

Java 21 functional readiness and paired authentication were validated at the
recorded revisions. The new security validation above adds advisory coverage
for the tested local WAR; production verification remains separate. See
[java21-auth-decisions-2026-11-24.md](java21-auth-decisions-2026-11-24.md).
The completed primary UI phase does not claim completion of the queued biological
or legacy work. Rollback remains available by clearing `bluegenes.primary.url` and
rebuilding/redeploying the WAR; see the [operator guide](bluegenes-primary-ui.md).

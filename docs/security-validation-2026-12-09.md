# InterMine 5.1.1 security port — 9 December 2026

The official security fixes and regression tests are integrated and locally
validated on `maintenance/java21-bluegenes`, based on
`6f69a6fa3bdeffe5853e25df01482c7931fcef1e`. This record covers local Java 21
verification; it does not establish that any production deployment is patched.

## Upstream provenance

The official [5.1.0–5.1.1 comparison](https://github.com/intermine/intermine/compare/intermine-5.1.0...intermine-5.1.1)
runs from `b5f10bd40cae111d696a4ba93580c299edb3b67a` to
`0b659bd8103ba66b0378553eef4bae7f115cce3c`. Both attempts to run
`git fetch upstream --tags` failed because the host could not resolve GitHub.
The GitHub connector supplied the exact comparison and the initial SAX test
source instead. No local release tag was invented.

These six implementation commits were ported:

| Commit | Change |
| --- | --- |
| `0cd4ac6697a2c8bca25edca2fc84ab64f8639277` | Harden both SAX parser helpers; adapt Entrez organism/publication and InterPro converters. |
| `314008879ff96fde25428d750f586bacf892799e` | Reject invalid query XML before accessing the session, with a fixed HTTP 400 response. |
| `fb253cb57c690ab8ae7fff2096c535753ba3a007` | Validate request XML through a hardened SAX reader. |
| `f79583d7bce32e0bee600cfaf8c5d1b023f0e83c` | Harden parsing of the deployed service descriptor. |
| `3f86c23c02a7fbbd11e5f8f22bd76b93b337bc62` | Guard anonymous tag operations and tag import/export. |
| `03ab59365cc3c515c7fe29d299ef92448a0b63e9` | Restrict API keys, list changes, template export/computation, tracking data and news preview. |

Regression tests and their schema-location correction came from:

- `39928e51f82caf38abda36ffb70c4a5065db2ec5`
- `f02d1e8a4307815fecb95476080c37a6b11dcfe7`
- `e1b296c7482345da327afdb7b3f07503aa1e24e6`
- `268104e8c83d12c5e23717fd3661f4bfd21d8009`
- `3a2f706490d948e504385502c3b8d901115e3b74`
- `56e52109db17cea97387c984412afcabccacdd5f`

The version, publishing and release-only commits `438f3967e7`, `02c5c0c865`
and `0b659bd810` were excluded. The development version remains
`6.0.0-SNAPSHOT`.

## Reconciliation with this branch

`ModifySuperUserAction` retains `AdminAccess.requireAdminMutation`, including
administrator authorization, POST and a single-use CSRF token. The upstream
weaker replacement was not applied. Its regression mocks were adapted to the
existing guard's `sendError(403)` overload. `AdminAccess`, `EditPropertiesAction`,
`ShowPropertiesController`, `UsersController`, `ProfileManager`, registration and
OAuth implementations were not changed.

Both DWR `debug` and `allowGetForSafariButMakeForgeryEasier` are set to `false`.
`config/ci/security.test.cjs` adds deployed-WAR checks to the existing JS
web-service CI runner and restricts its target to loopback hosts.

The live checks also exposed a format-detection gap outside the upstream diff:
only strings beginning with `<query` reached the XML path. A DOCTYPE or XML
declaration was routed to JSON and produced HTTP 500. Two added JVM regressions
failed before correcting the format checks in `PathQueryBuilder`,
`AbstractQueryService` and `SequenceService`. XML prologs now reach the strict
validator; JSON handling is retained.

The XML factory audit covered `SAXParserFactory`, `DocumentBuilderFactory`,
`XMLInputFactory`, `SchemaFactory` and `TransformerFactory`, plus common
third-party reader constructors, in core and bio webapp Java sources. The
request-facing factory is in `XMLValidator`, which now uses the strict helper.
Its schema URL comes from the application's configured schema location; it is
not a request-selected schema. `ServicesListingsServlet` reads the application's
own `web.xml`. Its DOCTYPE allowance and the three trusted data converters do
not permit external entity or external DTD access. No web-request parser calls
`parseAllowingDoctype`.

The port also preserves secondary rollback exceptions in `Profile` and logs
organism-writer close failures, addressing existing empty-catch findings in
the touched files. Test cleanup removes unused imports and checks expected
exception messages without reducing the upstream assertions.

The full postprocess gate exposed a missing Javassist test dependency: all three
`PopulateChildFeaturesProcessTest` methods failed with
`NoClassDefFoundError: javassist/util/proxy/MethodHandler`. The postprocess build
now declares the same `testImplementation` version, `3.33.0-GA`, as the other
three bio builds. No Gradle version or publication configuration was changed.

## Baseline reproduction

On the unpatched baseline, a Java 21 probe parsed ordinary XML and expanded
only a test-created temporary marker file through an external entity. The
same probe with the patched parser rejected the DOCTYPE.

The baseline regression run executed 45 tests: 34 failed. Of these, 32 exposed
missing security fixes; two were the admin-response mock mismatch described
above, not missing administrator authorization. The initial upstream SAX tests
were used for this run because the final tests also call the new trusted-file
API. Network probes used listeners created by the tests on `127.0.0.1`.

## Verification environment

Tests run in a clean snapshot under `/private/tmp/intermine-security-2026-12-09`,
with a disposable PostgreSQL 18.7 cluster, Solr 10.1.0 and Temurin Java 21.0.13.
The builder uses Gradle 8.14.7 and Maven Local. The testmine HTTP port is bound
only to `127.0.0.1:28080`. No production RDS or live mine is involved.

The first converter run exhausted the disposable cluster's default 100
connections while testmine was also building. The local cluster was restarted
with `max_connections=300`; the full converter rerun then passed. The initial
live search run also preceded a preloaded list's startup upgrade; subsequent
live verification uses the upgraded fixture, as the CI initialization does.

The snapshot keeps test-generated files away from the user's checkout.
`CLAUDE.md`, `bio/core/obo-converter-tgt.xml`,
`docs/gos-discussion-2026-12-01.html` and `.playwright-mcp/` are protected by
before/after content hashes.

The installer covers plugin, intermine, bio, bio/sources and bio/postprocess.
The remaining bio/postprocess-test publication and testmine build run afterward.
Detailed command logs, upstream comparison, baseline results and scan reports
are retained locally under the ignored directory
`intermine/build/security-validation-2026-12-09/`.

## Gates

All counts below come from the final test reports, not from Gradle task counts.

| Gate | Result |
| --- | --- |
| Plugin JVM suite | 2 tests passed. |
| InterMine JVM suites | 2,348 tests passed, including the upstream security regressions and two new XML format-detection regressions. |
| Bio JVM suites | 92 tests passed. |
| Bio sources JVM suites | 66 tests passed. |
| Bio postprocess JVM suite | 3 tests passed. |
| Bio postprocess-test JVM suites | 12 tests passed. |
| Total JVM tests | **2,523 passed; zero failures, errors or skips.** |
| Browser-session unit suite | 10 tests passed, zero failures or skips. |
| Deployed-WAR security/auth/OAuth/registration/search suites | **33 tests passed**, zero failures or skips. These use HTTP browser-session helpers, not graphical browser automation. |
| Checkstyle | 61 reports covering 1,444 source entries; zero errors, including before the report parser's filtering. |
| WAR verification | 25 required providers and 40,101 unique runtime classes verified. |
| Aislop 0.24.1 | Zero fixable findings in the scanned Java and JavaScript files; residual findings and coverage limits are described below. |

The Maven Local chain used `python3 config/lib/install_intermine.py --central_url
https://repo.maven.apache.org/maven2/`, followed by the
`bio/postprocess-test` install and testmine build. Each JVM build root ran
`./gradlew --no-daemon --max-workers=4 build writeCheckstyleReportManifest`.
After the format-detection correction, InterMine was rebuilt and reinstalled;
the final WAR was rebuilt against those artifacts. The final source hashes
match the tested snapshot.

Additional gate commands, run in that snapshot against the disposable services:

```sh
python3 config/lib/parse_checkstyle_report.py .
python3 config/lib/verify_war.py testmine/webapp/build/libs/webapp.war
npm test --prefix config/ci/browser
TESTMODEL_URL=http://localhost:8080/intermine-demo node --test \
  config/ci/security.test.cjs config/ci/browser-auth.test.cjs \
  config/ci/oauth.test.cjs config/ci/registration.test.cjs config/ci/search.test.cjs
```

With DWR 2.0.1, disabled debug pages return **501**, while `dwr/engine.js` remains
available. A well-formed DWR GET batch returns its `GET Disalowed` security
exception and no callback. POST-based search/autocomplete still passes. Thus
both DWR flags remain `false`; the tested clients do not need the Safari GET
exception. This does not claim compatibility with obsolete Safari versions.

The live WAR rejects anonymous tag/admin/API-key/template operations and rejects
DOCTYPE query XML with HTTP 400. Ordinary XML, leading whitespace, XML
declarations and comments continue to work. OAuth checks use fixture credentials
and exercise local validation/session behavior; no real provider login or
production account mutation was performed.

Eighteen security-related classes in the WAR were checked byte-for-byte against
the final compiled classes, including the unchanged `ModifySuperUserAction`.
Both DWR flags were checked in the packaged `web.xml`. The final WAR SHA-256 is:

```text
8558425fb36c7f8c100beca32543eb5ed5ed0459b6374e98b92462ba03a593dd
```

Evidence files include `final-jvm-counts.json`, `checkstyle-counts.json`,
`live-final.log`, `browser-unit.log`, `war-verification-final.log`,
`war-security-provenance.json`, `tested-source-hashes.json` and
`preserved-guards.json` in the local evidence directory above.

### Aislop findings retained for review

Scans covered 20 touched production Java files, 12 Java test/helper files and
the new live JavaScript suite. Test packages were scanned separately because
the repository-root scan excludes test directories. No rules were disabled.
The three format-detection files and live suite score 100; the main 17-file
security port scores 52, so this is not an overall score-100 claim.

Two non-fixable error findings in production code are treated as false positives:

- The SAX helper deliberately catches an unsupported optional JAXP property.
  Mandatory factory features and the refusing entity resolver remain enforced;
  failure to set a required feature still fails closed. This is upstream's
  parser compatibility behavior, covered by the XML regressions.
- The Entrez publication cache uses `ObjectInputStream`, but already installs
  an `ObjectInputFilter` class allowlist with depth/reference/array limits and
  enforces a byte limit. That existing protection is preserved.

Five analogous test findings concern four local listener shutdown/disconnected
client catches and the schema-resource URI fallback in `XMLValidatorTest`.
The listener request counters and rejection assertions remain in place. These
are intentional upstream test behavior, not ignored assertion failures.
The 32 remaining non-fixable production warnings concern legacy complexity,
method/file size and exception declarations; they remain visible in the scan
reports for subsequent review. Existing TODO information also remains. Actual
empty catches and fixable imports/comments encountered in this pass were fixed.

Aislop reported no supported files for Gradle, shell, XML and Markdown inputs;
that invocation is not a clean bill for those formats. Gradle and packaged XML
were exercised by the builds/live tests, `bash -n config/run-ws-tests.sh` passed,
and `git diff --check` passed.

## Deployment follow-up

Claude's security diff audit and Legacy UI inventory remain separate follow-up
work. Production deployers must rebuild and deploy a patched web application;
this local verification neither deploys a patch nor inspects administrative
accounts, API keys, public lists or templates in production. No database rebuild
is required for these upstream security fixes.

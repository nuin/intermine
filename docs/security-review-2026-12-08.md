# InterMine security review — 8 December 2026

**9 December update:** the official fixes and regression tests have now been
ported and validated locally on Java 21 and the rebuilt testmine WAR. See the
[validation record](security-validation-2026-12-09.md) for exact provenance,
test counts and remaining audit/deployment work. Production patch status is
still unverified. The findings below describe the **8 December baseline**.

**At this review's baseline, the Java 21 fork was not cleared for these advisories.** At
`87e18dbb877d0e16463119bd6d374166472b979c`, the XXE fix is absent and the
authorization fixes are incomplete. `6.0.0-SNAPSHOT` is our development version,
not evidence that the forthcoming official 6.0 security changes are present.
Security verification and patch integration take priority over UI, performance
and build-recovery work.

## Upstream announcement checked

The official [5.1.1 release](https://github.com/intermine/intermine/releases/tag/intermine-5.1.1)
and [5.0.9 release](https://github.com/intermine/intermine/releases/tag/intermine-5.0.9)
were published on 8 December 2026. Both describe fixes for:

| Advisory | Severity in Gos's announcement | Issue |
| --- | --- | --- |
| [GHSA-qwg8-vp66-4q94](https://github.com/intermine/intermine/security/advisories/GHSA-qwg8-vp66-4q94) | High | XML external entities can expose server files or cause server-side requests. |
| [GHSA-vmm3-v783-wgpg](https://github.com/intermine/intermine/security/advisories/GHSA-vmm3-v783-wgpg) | Critical | Missing authorization checks affect accounts, administrative operations and shared data. |

Release notes and the [5.1.0-to-5.1.1 source comparison](https://github.com/intermine/intermine/compare/intermine-5.1.0...intermine-5.1.1)
were retrieved through the GitHub connector. The comparison contains 15 commits
and 45 changed files. The advisory pages themselves could not be retrieved in
this session; their full mitigation rules and any subsequently assigned CVE
numbers remain unverified. Maven Central availability is stated by the releases;
artifact downloads were not independently checked.

## Local findings

This was a targeted source review, plus one isolated parser check. It was not an
exploit test against a deployed mine.

| Area | Evidence in this checkout | Result |
| --- | --- | --- |
| Shared XML parser | [Metadata SAXParser](../intermine/model/src/main/java/org/intermine/metadata/SAXParser.java) creates a default factory without the upstream DOCTYPE/entity restrictions. | XXE reproduced locally. |
| Other XML entry points | [Objectstore SAXParser](../intermine/objectstore/src/main/java/org/intermine/util/SAXParser.java) lacks the complete fix; [XMLValidator](../intermine/webapp/src/main/java/org/intermine/webservice/server/query/result/XMLValidator.java) still validates a StreamSource without the new hardened reader. | Upstream changes missing. |
| API-key ownership | [AjaxServices](../intermine/webapp/src/main/java/org/intermine/dwr/AjaxServices.java) looks up the supplied username in `generateApiKey` and `deleteApiKey` without the new caller-account check. The class is exposed in `WEB-INF/dwr.xml`. | Authorization fix missing. |
| Tags and anonymous profiles | [TagManager](../intermine/api/src/main/java/org/intermine/api/profile/TagManager.java) lacks the new null-username guards; [Profile](../intermine/api/src/main/java/org/intermine/api/profile/Profile.java) still passes anonymous usernames into tag operations. Tag import/export also lack the new entry checks. | Authorization fixes missing. |
| Other affected actions | The upstream changes to list ownership, template export, template summarization, usage statistics and news preview are not covered by our existing administrative-form guard. | Include the complete upstream change set in integration and tests. |
| Superuser modification | [ModifySuperUserAction](../intermine/webapp/src/main/java/org/intermine/web/struts/ModifySuperUserAction.java) already calls `AdminAccess.requireAdminMutation`: superuser, POST and a request token are required. | Partial existing protection; preserve it when reconciling upstream. |
| DWR test pages | [web.xml](../intermine/webapp/src/main/webapp/WEB-INF/web.xml) has `debug=true` for `dwr-invoker`. | Disable for the candidate release; this alone does not fix either advisory. |

On OpenJDK 21.0.13.1, a standalone probe compiled the current metadata parser,
checked ordinary XML, then referenced a temporary marker file created by the
probe itself. It reported:

```text
ordinary_xml_control=true
external_temporary_marker_expanded=true
```

The marker file was removed afterwards. No sensitive file or network resource
was used. Local reproduction artifacts are in
`intermine/build/security-review-2026-12-08/`; `result.json` records the source
SHA-256 and inspected commit. This proves the local parser behavior, not exposure
or compromise of a particular deployment. Authorization findings above are from
source comparison, not live account mutations. No security fix was applied during
this documentation pass.

## Deployment status and immediate work

Current deployed artifacts and temporary protection rules for MouseMine,
YeastMine, AllianceMine and FlyMine were **not inspected in this pass**. Historical
5.1.0 build logs do not establish today's patch status. A private patch may already
be deployed without a version change; verify the artifact or patch provenance.
BlueGenes does not remove the need to patch its backend.

1. Establish each deployment's version, image/WAR identity, private-patch status
   and proxy protections. Where fixes are absent, use 5.1.1 for the 5.1 line or
   5.0.9 for the 5.0 line, pinning both `systemProp.imVersion` and
   `systemProp.bioVersion`. Rebuild and redeploy the webapp; **no biological
   database rebuild is required**. Older lines need their corresponding patch
   and verified temporary protections from the maintainers.
2. Integrate the official security changes and regression tests into our Java 21
   branch. Relevant implementation commits are `0cd4ac6697`, `314008879f`,
   `fb253cb57c`, `f79583d7bc`, `3f86c23c02` and `03ab59365c`; their tests are in the
   linked comparison. Preserve our stronger administrative-form checks. Do not
   blindly merge the release's version and publishing changes into the 6.0 fork.
3. Include the trusted-file converter adaptations: Entrez organism/publications
   and InterPro use `parseAllowingDoctype`. Audit mine-specific converters too;
   web-request XML must retain the strict parser. Disable DWR debug pages.
4. Run the upstream XML and authorization regressions on Java 21, retain our
   existing auth tests, rebuild the actual WAR/image, and verify that deployed
   artifacts contain the fixes. The previously passing recovery tests do not
   establish security coverage.
5. After deployment, review superusers, renew administrative API keys and verify
   public list/template visibility, as Gos requests. No accounts, keys or
   production databases were changed by this review.

## Registry follow-up

After the security work, prepare a verified record for each mine: icon, name,
description, namespace, URL, maintainer name/URL/email/GitHub URL, API version,
data-release version, InterMine version, organisms and neighbours. HumanMine's
values in the email are an example, not values to reuse. Confirm deployed versions
and ownership details before sending anything to Gos. No registry submission or
message has been sent.

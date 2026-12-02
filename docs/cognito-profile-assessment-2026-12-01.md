# Shared Alliance login: profile assessment

Audience: Alliance internal planning. Assessment only, 1 December 2026.
The user selected shared Alliance login across
mines. No Cognito pool, account, database schema or production setting was changed.
The Alliance discussion itself and existing pool configuration have not been inspected.

## Verified current behavior

| Component | Finding | Consequence |
| --- | --- | --- |
| [Profile model](../intermine/api/src/main/resources/userprofile_model.xml) | Profiles own saved bags, queries, templates, tags and permanent tokens. Bags refer to stored membership IDs. | Keep the mine profile database and stable profile IDs. Cognito does not store this application state. |
| [ProfileManager](../intermine/api/src/main/java/org/intermine/api/profile/ProfileManager.java) | `grantPermission` looks up or creates a username built as `issuer + ":" + identity`. | Adding a provider alone creates a separate account for an existing local user. The current string key is not a general multi-identity link model. |
| [OAuthIdentityProfiles](../intermine/webapp/src/main/java/org/intermine/web/logic/oauth2/OAuthIdentityProfiles.java) | Profile selection uses provider and ID; email updates preferences afterwards. | Preserve the separation between identity and contact information. |
| [PasswordHasher](../intermine/objectstore/src/main/java/org/intermine/util/PasswordHasher.java) | The 88-character format joins a base64 salt and SHA-256 digest of the salt string plus password. | This is not bcrypt, scrypt, Argon2id or PBKDF2-SHA256. Direct import into Cognito's documented hash formats is not compatible. |
| [OAuth migration](oauth-modernization.md) | Nimbus code exchange and userinfo lookup; no ID-token authentication or PKCE yet. | Cognito support needs protocol and account-linking work, not only endpoint configuration. |
| [Legacy JWT verifier](../intermine/webapp/src/main/java/org/intermine/webservice/server/JWTVerifier.java) | A separate API-token verifier supports `NAMED_ALIAS`, `ANY` and `WHITELIST`. Audience checking is enabled by default but skips blank/missing `aud`; the algorithm name must end in `withRSA`, unlike Cognito's standard `RS256`. | Keep this existing protocol separate from new OIDC browser login. Do not assume Cognito tokens already work here or configure an unsupported `NONE` strategy. Live settings and keys have not been inspected. |
| [Token removal](../intermine/api/src/main/java/org/intermine/api/profile/ProfileManager.java) | `removeTokensForProfile` removes temporary tokens from the current process's map; it does not delete permanent tokens or profile API keys. | Define revocation separately for each credential type and across replicas. |
| [Paired BlueGenes auth](oauth-transactions.md) | Mine-bound transaction handoff; process-local pending state. | Retain mine binding and cancellation checks. Validate deployment affinity or add a shared transaction store before using non-affine replicas. |

The profile schema also includes `userpreferences`, `sharedbag`, `baginvites`,
tracking tables and bag storage outside the generated profile model. A migration
must account for these, rather than exporting only `userprofile`. The unchanged
Alliance checkout and our paired BlueGenes maintenance branch differ; choose and
test the exact release pair before deploying authentication changes.

## Read-only deployed inventory

Verified the `yeastmine` container on Multitenant mounts the YeastMine WAR and read
its active, expanded `WEB-INF/classes/intermine.properties`. Its profile alias
points to `yeastmine_userprofile_test` on InterMine RDS. The `_test` suffix is the
observed configuration; it is not evidence that the running service is disposable.
Queries enforced read-only transactions, TLS verification, a 15-second statement
timeout and a 2-second lock timeout. Only schema metadata and aggregate counts
were returned; no usernames, passwords, hashes, emails, list contents or tokens
were returned. No extensions were installed and no statistics were reset.

| Item | Count |
| --- | ---: |
| Profiles, all flagged local | 35 |
| Password entries matching the legacy 88-character shape | 35 |
| Saved lists | 68 |
| Saved templates | 155 |
| Saved queries | 0 |
| Preferences / shared-list rows / invitations / permanent-token rows | 0 each |

Hash shape is not proof of successful password verification. Zero permanent-token
rows does not establish absence of API access: profiles also contain `apiKey`, and
temporary credentials can be held in memory. Empty preferences prevent an email
collision assessment from that table. Other mines and cross-mine account overlap
remain unassessed; these counts do not establish which accounts are active.

## Proposed design and staged validation

Begin with a disposable one-mine OIDC protocol proof using the existing BlueGenes
handoff. Verify repeat login selects the same test profile, invalid claims and
callback replay fail, and the legacy API-token route does not gain unintended
Cognito-token acceptance. Then add explicit linking to existing profiles and
prove list/permission preservation before the two-mine SSO pilot below.

1. **Separate identity from ownership.** Add a profile identity relation with
   exact issuer, opaque subject and profile reference, with uniqueness on
   `(issuer, subject)` within a mine. Use a transactional link operation with
   reauthentication and an audit record; a conflicting link must fail. Back up
   existing profiles and preserve legacy provider identities during transition.
   Do not merge accounts or promote administrators based on email or an unreviewed group claim.
2. **Complete OIDC at the backend.** Pin trusted issuers and callbacks; use code
   grants with S256 PKCE, single-use state and nonce. Validate signature, expected
   algorithm, issuer, client audience, token purpose and expiry before resolving
   a profile. Handle key rotation. Keep provider credentials/refresh tokens out of
   BlueGenes tools and browser storage; issue existing mine-scoped credentials
   through the validated handoff. Do not accept an arbitrary Cognito ID token as
   a general mine API credential. [Claims](https://docs.aws.amazon.com/cognito/latest/developerguide/amazon-cognito-user-pools-using-the-id-token.html),
   [PKCE](https://docs.aws.amazon.com/cognito/latest/developerguide/using-pkce-in-authorization-code.html).
3. **Pilot two mines with disposable accounts.** Verify one identity reaches the
   correct separate profiles, old lists and memberships stay identical, and
   same-email accounts cannot take each other over. Test concurrent linking,
   expired/wrong-audience tokens, callback replay, mine switching, cancellation,
   logout, key rotation and provider outage. Test browser and script access.
   Each application must establish its own session through the shared login;
   sharing a pool is not sufficient to implement that flow.
4. **Define lifecycle before wider rollout.** Distinguish mine logout, Alliance
   sign-out and revocation of API tokens. Cognito's browser logout does not revoke
   previously issued tokens or sign users out of external OIDC/social providers.
   Define disabled/deleted-user propagation to local sessions, recovery, unlinking,
   list retention and a local administrator recovery route.
   [Cognito logout](https://docs.aws.amazon.com/cognito/latest/developerguide/logout-endpoint.html).

For passwords, the current AWS documentation supports importing bcrypt, scrypt,
Argon2id and PBKDF2-SHA256 hashes, subject to format/parameter limits; the inspected
InterMine algorithm differs. Keep account linking independent from credential
migration. If password migration is later chosen, evaluate a reset flow or a
bounded migration Lambda that verifies an explicitly selected legacy account.
Do not search multiple mines by email and accept the first password match.
[Hash import](https://docs.aws.amazon.com/cognito/latest/developerguide/cognito-user-pools-using-import-tool.html),
[first-login migration](https://docs.aws.amazon.com/cognito/latest/developerguide/cognito-user-pools-import-using-lambda.html).

The next concrete deliverable is an agreed link schema and a two-mine test plan
for the Alliance team. Alliance owns the login policy, pool configuration and
rollout decisions. A production rollout requires a separate, verified account
inventory and recovery rehearsal.

## Claude consultation

Claude Code reviewed the supplied assessment in a separate CLI conversation with
tools disabled. It did not independently inspect files or change code. Codex
checked the legacy JWT and token-removal implementations and corrected several
claims in the initial response; Claude accepted those corrections.

The resulting recommendation is a one-mine protocol proof, explicit account
linking with preserved ownership, then a two-mine SSO pilot. Backend work covers
OIDC validation, identity links, mine credentials and revocation; BlueGenes work
covers login initiation, the existing mine-bound handoff, link/conflict screens
and logout. Browser token storage changes need a separate review. Pool ownership,
app clients, identity providers, recovery, deletion and the target BlueGenes release
remain Alliance decisions. This consultation did not authorize implementation.

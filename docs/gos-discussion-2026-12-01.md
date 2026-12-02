# InterMine / Alliance discussion with Gos

Working proposal, 1 December 2026. Keep the InterMine and BlueGenes names and
coordinate small upstream changes with Gos. This note proposes shared Alliance
login; it does not record an Alliance-wide decision or a production migration.

## Shared Alliance login

Use one Alliance Cognito user pool, with application clients for the participating
deployments, through an optional, provider-neutral OIDC implementation in InterMine.
AWS supports multiple [application clients in one pool](https://docs.aws.amazon.com/cognito/latest/developerguide/user-pool-settings-client-apps.html).
BlueGenes remains the primary interface. Each mine retains its profile database
and permissions: shared login does not automatically share lists across mines.

The key addition is an explicit mapping from **issuer + subject → existing mine
profile ID**. Cognito recommends `sub` for identity; its issuer identifies the pool.
See [Cognito token claims](https://docs.aws.amazon.com/cognito/latest/developerguide/amazon-cognito-user-pools-using-the-id-token.html).
Link an account only after proving control of both identities, or through an
audited recovery process. Matching email addresses alone must not link accounts.
Preserve profile IDs, list membership, templates, sharing, and existing API access.

**Profile check:** the running YeastMine container currently uses the RDS database
named `yeastmine_userprofile_test`. A read-only inventory found 35 local accounts,
68 saved lists and 155 saved templates. All 35 password entries match the legacy
InterMine hash shape. This is one deployment, not an inventory of all Alliance
accounts. See the [technical assessment](cognito-profile-assessment-2026-12-01.md).

**Work still needed:** the Nimbus migration supplies OAuth transport, but does not
yet provide OIDC ID-token validation or PKCE. Add authorization-code login with
PKCE, state/nonce checks, trusted issuer/audience/signature validation, account
linking, and explicit session/logout behavior. Cognito supports
[code grants with PKCE](https://docs.aws.amazon.com/cognito/latest/developerguide/using-pkce-in-authorization-code.html).
Keep Cognito credentials on the server and retain mine-scoped API authorization.

Password migration is a separate decision. InterMine's salted SHA-256 format is
not among Cognito's documented [password-hash import formats](https://docs.aws.amazon.com/cognito/latest/developerguide/cognito-user-pools-using-import-tool.html).
Start by linking existing accounts; assess reset or first-login migration only if
Alliance wants to move password ownership to Cognito.

## Development ready to discuss

- **Java 21 and BlueGenes:** the maintenance branches contain the Java 21 baseline,
  Nimbus migration, authentication handoff and configurable primary-UI bridge.
  Paired tests passed; real Cognito login and legacy-framework removal remain open.
  [Validation](primary-ui-validation-2026-11-24.md), [OAuth scope](oauth-modernization.md).
- **Ingestion:** child-feature batching reduced one 20,150-feature sample from
  45.1 s to 3.0 s. Full optimized output matched all 83,013 restored relationships.
  This is local validation, not a measured full production-build speedup.
  [Measurements](child-feature-performance-2026-12-01.md).
- **Next performance work:** a fresh, isolated Java 21 YeastMine build on
  AllianceMineDev after FlyMine finishes, then ortholog/SGD profiling and query
  comparisons. Production remains unchanged. [Worklist](development-worklist.md).

## Decisions for the conversation

1. Which upstream branch and reviewers should receive the Java 21, UI and ingestion changes?
2. Who owns the Alliance user pool, app clients, recovery policy and test environment?
3. Agree a provider-neutral identity-link model and pilot it on YeastMine plus a
   second mine, proving existing lists and permissions survive cross-mine login.
4. Define local-account coexistence, administrator recovery, API-token lifetime,
   logout and account deletion before deciding on any password migration.

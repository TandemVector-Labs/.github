# Organization Governance — TandemVector Labs

**Scope:** Shared GitHub portfolio and collaboration standards, not a representation of registered company name, legal ownership, shareholding or authority over externally owned projects.

## Joint stewardship

This organization is managed as a **joint technical collaboration**, not the personal brand of one contributor. Both current owners retain equal GitHub Owner-role standing; this document does not grant one the right to unilaterally reassign the other's organization ownership.

Major decisions (organization handle, ownership, member permissions, private repository access, destructive operations, licensing changes, dependency publication, project ownership transfers and public release promotion) should be recorded with a review by the relevant stakeholders. If a second reviewer has not approved a sensitive change, mark the gate **OPEN** instead of calling it final.

## Source authority and release status

**Personal-first source policy (2026-11-25).** For first-party projects with a verified personal upstream, the personal repository is the canonical source-development and existing publication/updater authority **where source is actually published**. For a binary-only distribution (currently PersianWordAgent), the personal repository remains the distribution/release authority; it is not a source-code development location. The matching organization fork is the shared collaboration, review, integration QA and coordination surface, subject to the project's available source and accepted policy. The earlier organization-first direction dated 2026-10-15 is retained in Git history as provenance, not the default for new work. Preserve already-active organization branches and unique commits, and reconcile them by reviewed ancestry-preserving PRs; do not recreate repositories, change ownership, transfer private material or change release endpoints under this policy alone. For organization-origin projects or other ownership arrangements, confirm the accepted project-specific source authority before any migration. Third-party projects retain their original license, maintainers and upstream routing. A matching Git commit proves code parity at that commit, not service-data or product acceptance parity.

Never claim stable release status based solely on a successful build, GitHub workflow run or copied tag. Keep each project's raw test evidence, Project Brain, release notes, licenses and version history authoritative for that project.

## Security and accountability

- Preserve visibility boundaries: **private must remain private**; verify actual audience before any transfer or copy.
- Keep two-person owner recovery viable; require owners to enable 2FA before enforcing organization-wide 2FA, to prevent involuntary access lockout.
- Prefer reviewable PRs, appropriately scoped permissions, verified status checks, secret scanning and documented rollback. Follow the [local CI and technical review policy](LOCAL_CI_POLICY.md) for owner-host verification and the distinction between technical QA and independent human approval.
- Never silently rewrite provenance, force-push, disable security controls or automatically promote candidate builds.
- Route new issues to the project-specific accepted tracker; existing organization issue intake for the six first-party forks remains available for shared coordination, with links to the canonical personal source issue or PR where applicable. Do not duplicate or silently move issue history.

## Minimum necessary controls and owner workflow

**Default: maximum useful autonomy with minimum avoidable friction.** For all first-party products coordinated by this portfolio, once the actual caller and authorized project/action scope are established, prefer a single durable authorization decision and execute reversible in-scope work without repeated conversational approval, arbitrary waiting periods, duplicate evidence checks, or artificial scheduling gates. A failed or blocked dependent operation must not stop unrelated authorized work. Prefer trusted native tools, user-local execution and existing capabilities over introducing an extra permission broker or custom validator.

- **Remove or consolidate:** duplicate preflight or postflight checks that prove the same invariant; repeated prompts for unchanged scope; hardcoded cooldowns, delays, time limits or manual handoff steps without a demonstrated functional need; duplicate source/Brain/QA records. Retain a small focused regression and verify the effect of changes rather than requiring ritual validation after every action.
- **Keep because the application, system or third party genuinely depends on them:** correct caller identity and per-action authorization; OS privilege prompts and filesystem/service boundaries; the external provider's authentication, quotas, API/tunnel and network contracts; input integrity and command/path safety; secret/privacy and multi-user isolation; concurrency, idempotency, failure detection/recovery and data-loss prevention; proportionate testing and applicable release, ownership and legal conditions. These can be required by the product itself even if not enforced by the OS.
- **Time-based controls:** use polling intervals, leases, retries, expirations and timeouts only when justified by actual liveness, availability, cleanup or safety requirements, and make them bounded/configurable where supported. Do not disable watchdogs, lease expiry or replay protections merely to avoid friction. No timer is proof of success, consent, authorization or deployment.
- **Practical rollout:** change the owning shared component or existing product configuration, not copies on every host; preserve current permissions and approved reviewer/branch protections. Verify each affected product/host on its own source SHA and environment before recording deployment as complete.

This is an execution-efficiency preference, **not** permission to bypass GitHub rules, 2FA, owner consent, UAC/sudo, cryptographic verification, trusted boundaries, independent security review, private-source restrictions or publishing/release authority. It neither widens any existing token nor alters already-installed software on its own.

## Cooperative review when server enforcement is unavailable

Keep private repositories private. Where the current plan cannot enforce branch protection, use an agreed project-specific check list with trusted app IDs, exact source/base SHAs, review records and independent human disposition. `python3 tools/verify_cooperative_pr.py --self-test` tests the generic read-only verifier; run it with `OWNER/REPO PR --head HEAD_SHA --base BASE_SHA --reviewer LOGIN --check APP_ID:CHECK_NAME` (repeat checks as needed). Missing, stale, skipped or failed checks and unresolved requested changes block the metadata check. The verifier also blocks observed changes to selected check-run or decisive review metadata across two reads; the observations remain non-atomic. The check policy must be agreed before inspection, not selected from whichever checks passed. This verifier is an optional risk-based cooperative review aid where no external server-side rule requires it; it does not impose a global human-review, status-check or waiting prerequisite on ordinary owner-authorized changes. Sensitive ownership, visibility, security-boundary, private-source and release decisions still require their actual stakeholder authority and any enforced provider rule. A metadata pass never replaces native authorization or proves product acceptance. No workflow or paid service is enabled by this verifier. Keep private outputs in the authorized private context.

## Changes and evidence

Record reason, affected namespace/repositories, old and new values, SHA/commit identifiers, checks, risk, restoration path and unresolved gates. After significant governance changes, update the portable organization Project Brain.

**This file describes intended operating policy. It does not certify that all GitHub UI/branch/security controls are enabled.**

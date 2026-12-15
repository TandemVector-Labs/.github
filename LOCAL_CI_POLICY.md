# Local CI trust boundary — TandemVector Labs

**Scope:** Reviewable guidance for developer-owned computers and the public
organization repository. This document does not register a GitHub runner,
change branch protection, accept a release, approve a pull request, or confer
any private-project publication rights. Repository-specific policy and
[GOVERNANCE.md](GOVERNANCE.md) remain authoritative.

## Use the free, safe default

On **public GitHub repositories**, standard GitHub-hosted Actions runners
currently have no runner-compute charge; prefer the existing short,
read-only, SHA-pinned hosted checks for untrusted PRs. This is different from
claiming that a workflow consumes zero runner minutes, and does not imply
that artifact storage, larger runners or private repos are always free.
Re-check the current [official billing reference](https://docs.github.com/en/actions/concepts/billing-and-usage)
before enabling anything with a cost or quota.

A persistent self-hosted Actions runner on an owner's regular desktop is
**not approved for public or fork-origin PR code**. Self-hosted machines lack
the clean ephemeral boundaries of a GitHub-hosted VM; an untrusted PR could
gain access to local files, credentials or network resources. Follow
[GitHub's secure-use reference](https://docs.github.com/en/actions/reference/security/secure-use).
Two owners having access to a machine does not make arbitrary PR code safe.

## Personal-host local verification (no hosted runner required)

Use owner-trusted, already-accepted source in its existing canonical root.
A simple **manually invoked or repository-local pre-push** verifier can
run entirely on that computer. Keep its current process unprivileged,
without administrator elevation, and preserve other active services.

Only when claiming a local QA PASS for the selected scope (not as a prerequisite to every ordinary source edit):
1. Record the exact repository, commit SHA, tested base/head SHAs if a PR,
   verifier revision, operating system, Python/runtime versions and scoped
   expected test inventory. Confirm the worktree/index are clean when the
   result claims a committed revision. Never silently substitute a stale
   PR-head SHA for the live source ref.
2. Reject unexpected test skips, timeout, missing dependencies or a
   reduced test inventory. Mark an unavailable machine or missing fixture
   **NOT_RUN**, not PASS.
3. Where there is a release artifact, verify it against an independently
   pinned digest and record the *actual* result. A successful source suite
   does not establish publisher signing, model quality, hardware validation
   or release authority.
4. Persist a bounded nonsecret receipt: result/status, exact SHAs, test
   command identity, counts, exit code, limits and SHA-256 of evidence. Do
   not put access tokens, machine addresses, private project paths,
   raw prompts, confidential logs or other users' files into public CI.
5. Only after inspecting the resulting evidence, optionally post an
   **advisory** GitHub comment or commit status with the *same exact head
   SHA*. Label it as owner-host local QA, not GitHub-hosted or independent
   human review. Such a status is not a replacement for the repository's
   required protected-branch checks or Code Owner approval.

A pass on one operating system or GPU is scoped to that environment.
Do not infer Windows, Linux, physical GPU or clean-install coverage from a
different host. Never run a live hardware/firmware change as a side effect of
local source CI.


### Reproducible organization profile QA

For an explicitly owner-trusted, committed checkout of this repository, use the
fixed offline verifier in `tools/run_owner_local_ci.py`. It does not fetch code,
publish status, install a runner, or execute arbitrary PR-provided commands.
Run its offline contract tests first:

```text
python -I tools/run_owner_local_ci.py --self-test
```

Use the reviewed exact commit and independently known expected inventory (not
counts chosen merely to make a run pass):

```text
python -I tools/run_owner_local_ci.py --head COMMIT_SHA --owner-trusted-source --brand-cases N --cooperative-cases N --markdown-files N --relative-links N
```

**Windows Python launcher fallback (no installation required):** If `python` invokes
the Microsoft Store execution alias but a Python interpreter is already installed,
use the installed `py` launcher and explicitly select an existing 3.x runtime:

```text
py -0p
py -3.13 -I tools/run_owner_local_ci.py --self-test
py -3.13 -I tools/run_owner_local_ci.py --head COMMIT_SHA --owner-trusted-source --brand-cases N --cooperative-cases N --markdown-files N --relative-links N
```

Here `3.13` is an example: use an installed compatible version displayed by
`py -0p`. If the launcher is unavailable, invoke the installed interpreter by its
absolute path. Preserve the exact commit, source trust, inventory and clean-tree
checks; this fallback does not authorize software installation or any review bypass.

The command emits a JSON receipt with exact source tree/verifier blobs, runtime,
per-step exit codes, test inventories and output digests. Save it outside the
checkout; inspect it before optionally using the existing advisory status
process above. A nonzero exit is not PASS. Use a regular checkout with exact
verifier bytes (no CRLF rewriting); do not change another developer's worktree
to satisfy the clean-check requirement. The explicit trust flag is an operator
assertion, not a sandbox or proof of trust. Read-only Git inventory calls ignore
system/global Git configuration and explicitly disable core.fsmonitor, so a
local fsmonitor command is not executed during snapshot checks. This helper is
not a PR admission, human approval, signing, or release gate.

## If a GitHub-connected private runner becomes necessary

Create a separate **disposable, isolated** VM/container/runner with minimal
read-only repository access and short-lived credentials, and evaluate its
isolation before admitting any PR-origin code. Prefer a new, clean,
single-job runner destroyed after the job; keep the owner's normal PC,
password store, browser sessions, model files and production network outside
the trust boundary. Do not use a broad administrative credential or add a
public organization-level runner to the personal desktop. Treat even private
repo PRs as potentially untrusted if collaborators can modify the workflow.
Registration and any cost/security-policy change need the actual owners'
authorization, not an automatic assumption of "full access."

**Avoid:** `pull_request_target` with checkout/execution of untrusted head
code, arbitrary shell interpolated from PR content, persistent tokens in
scripts, unbounded package installs, automatic merges based on synthetic
review accounts, and publishing private release evidence into this public
repository. For the event-specific constraints see
[GitHub's pull_request_target guidance](https://docs.github.com/en/actions/reference/security/securely-using-pull_request_target).

## Two-account technical review is not two-human approval

An AI agent may perform source, diff, test and policy checks using either
authorized GitHub identity and publish **COMMENT** reviews with exact-SHA
evidence and explicit AI-assistance disclosure. If one operator controls
both account sessions, those reviews are not two independent human
judgments. Do **not** treat AI-assisted reviews from two account sessions as independent human signoff. For routine owner-authorized source changes, human review is advisory unless an actually enforced GitHub rule or a specific sensitive stakeholder/release decision requires it. Set `REVIEW_REQUIRED` only for those real requirements; do not add a generic human-review gate to ordinary work. Preserve any actual server-enforced protection and all necessary security, provenance and owner-consent boundaries.

This policy is a separate acceptance boundary from
[existing GitHub development routing](COLLABORATION_HOME.md), source
ownership, model or dependency licensing and public release promotion.

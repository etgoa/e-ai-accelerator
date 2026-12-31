# Local orchestrator

Run from the accelerator checkout with `python -m orchestrator --project <worktree> --home <state-home>`.
The shell wrappers can run from another directory. Start a roster with `session start`,
queue work with `task add implementer "<prompt>"`, and inspect it with `task dispatch <id>`.
Use `task claim <id>` for manual assist, then `task complete <id> --attempt <id>
--fence <number>` after checking the work. Expired manual claims need an explicit
`task retry-assist <id>` after the operator has stopped work in that worktree.

Use `handoff sync <source> --expected-hash <sha256>` to publish a prepared handoff.
`handoff reconcile` resumes interrupted publication or records a conflict if an external
edit changed the base revision. `handoff archive` saves a revision by content hash.

Unattended dispatch defaults to assist. The doctor runs a synthetic Windows fixture
using a disposable Codex profile and records observational evidence. It does not
authorize use of an ordinary user profile. AGY and Copilot remain assist-only.
Run `python onboarding/installer.py doctor --verify-windows-dispatch --home <state-home>`
to write the evidence under `<state-home>/.e-ai-accelerator/capabilities.json`.
A successful doctor exit means it wrote a report. Inspect the individual policy
results for failures. The network probe covers local loopback on the fixture.
The CLI does not register an automated executor. Human Git-ref confirmation checks
a locally visible ref against the approved object ID. It does not fetch or push.


## Offline session inspection

From this checkout in PowerShell, run
`python -B -m orchestrator --project "C:\dev\my project" --home "C:\local state" session inspect`.
Use the same state home as the session, or omit it for the default user home.
Use a trusted local checkout and Git configuration. Run with -B to suppress Python bytecode writes.

The JSON snapshot reports UTC, hashed repository and worktree identifiers, local branch,
commit, cached upstream counts when available, change counts and reason codes.
Keep the report local. Branch names may identify private work. Ignored entries may
represent entire directories. Filtered files and configured index extensions can
make change counts unavailable. Submodules require separate inspection.
A live WAL, journal or redirected state path prevents database inspection.
A missing runtime, ambiguous handoff or expired task cannot prove inactivity.

Exit 3 means incomplete evidence. Every offline snapshot lacks fresh remote and
participant verification, even when the tree looks clean. Exit 4 means inspection
failed. Preserve the tree in both cases. No fetch, GitHub query, migration, lease,
event, archive or removal is requested. No other lifecycle operation is enabled.

## Local telemetry v1 (opt in)

Use one private state home outside Git for all clients of a repository.
Starting a session alone retains the original format. For an existing roster,
stop all clients sharing the database, update them together and resolve pending
attempts, approvals and handoff syncs. Only the human operator should confirm
adoption. The flag records operator intent. It cannot detect another state home.

In PowerShell, from the accelerator checkout, use the same project and home for
every command. Replace the example paths with trusted local directories.

```powershell
$context = @("--project", "C:\dev\project", "--home", "C:\private-state")
python -B -m orchestrator @context session show
# If there is no roster yet, run session start first.
python -B -m orchestrator @context telemetry enable --confirm-clients-stopped --issue 12
python -B -m orchestrator @context telemetry list
```

The issue number is optional local metadata. No GitHub access occurs. Enabling
creates one UUID per tracked worktree session and a repo UUID shared within this
database. Repeat with the same issue to recover the same session ID. Other
worktrees require their own adoption. Legacy history remains in events. No
historical tasks are replayed. The opening roster is retained for audit.

First adoption writes a consistent SQLite backup named pre-telemetry-UUID.db
beside the database. Protect it like the original because it contains legacy
prompts. Check private directory permissions before adoption, especially inherited
Windows ACLs. Migration adds tables and twelve triggers in a single transaction.
The triggers depend on a connection-local collation so older writers fail even
with trusted_schema disabled. This is a client compatibility check, not access
control against a user with database access.

After a task claim, use its id, attempt and fence. The actor must match the
assigned role. Test counts are optional and ordered as passed, failed, skipped.

```powershell
$key = [guid]::NewGuid().ToString()
python -B -m orchestrator @context telemetry progress 1 --actor codex --attempt $attempt --fence $fence --key $key --tests 8 0 1
```

Reuse the same key and counts for a retry while the attempt remains active.
A conflicting replay is quarantined. A failed command does not authorize another
action. Inspect local state before retrying. The assisted roster indicates assigned
responsibility and does not authenticate a human or agent. A review verdict records
a task decision only. It cannot approve release.

The [event contract](../docs/contracts/session-event-v1.schema.json) limits facts
to 4096 UTF-8 bytes. The two terminal session events are reserved. This increment
has no closure, archive, delivery queue, remote transport or removal command.

### Recovery

On migration failure keep the original database and snapshot. Verify user_version,
integrity and task counts on an isolated copy before resuming. To revert after
adoption stop all writers, make a fresh SQLite backup and reconcile post-migration
work first. Test the rollback on a separate copy. Under BEGIN IMMEDIATE remove
only the twelve triggers named by telemetry_db.guards(), reset user_version to
zero and commit together. Verify a legacy write on the copy. Preserve facts and
backups separately before any operator-led recovery. Never replace an active
database with a stale snapshot. Re-adoption after manual rollback requires
reconciliation of the retained v1 tables.

## GitHub Issue bridge simulator (increment 3)

The simulator runs before project discovery. It accepts only the built-in synthetic
v1 batch and a fictional destination. It never opens project telemetry, calls Git
or gh, reads credentials or sends a request. The in-memory queue and virtual clock
reset at each invocation. No real approval, release or remote receipt is produced.

In PowerShell, preview the fixed comments and inspect them before simulating a run.

```powershell
$preview = python -B -m orchestrator bridge preview --budget 12 | ConvertFrom-Json
$preview.messages | Format-List
python -B -m orchestrator bridge simulate --budget 12 --scenario timeout --simulate-approval $preview.fingerprint
python -B -m orchestrator bridge simulate --help
```

The fingerprint covers the ordered sanitized messages, event IDs, destination,
budget and virtual expiry. It only stands in for approval in this exercise.
The default budget is zero. At most 100 delivery attempts can be budgeted per
exercise. Identical adjacent progress reports collapse to the latest before
preview. All nine v1 types appear, including fictional closure and archive events.
No session lifecycle command runs.

Read the JSON receipt states even when the CLI exits successfully. Exit 0 means
the exercise ran, including intentional denials. Only simulated_posts counts
fictional posting attempts, including outcomes that remain uncertain.

| Scenario | Expected behavior |
|---|---|
| ok, duplicate | Simulate delivery or reconcile an exact author, marker and body match |
| spoof, pagination | Stop on conflicting evidence or more than 500 comments |
| public, transfer, forbidden, redirect, redirect-same-host, redirect-cross-host | Refuse the synthetic preflight |
| offline, rate-limit | Try at most three times before simulated delivery, with deterministic jitter and a virtual Retry-After |
| revoked, expired, visibility-change | Refuse the retry after policy changes |
| crash, timeout | Reconcile a previously recorded comment without another post |
| server-error, unknown | Stop for manual review when the effect is unclear |

These fixtures test decisions on synthetic responses. They cannot establish how
a real HTTP client handles authentication, redirects or crash recovery across
processes. A persistent delivery queue and live transport remain outside this scope.

## Safe closure and handoff rescue (increment 4)

All commands below run from the accelerator checkout. Use the same project and
private local state home as telemetry. The original handoff and worktree remain
in place after a successful close. No operation grants release or removal authority.

A close requires an adopted telemetry run, all clients stopped, no pending tasks,
participants or handoff sync, and a clean Git tree. Ignored files are counted and
remain outside the handoff archive. Verify the roster and set the handoff Session
ID to the run UUID, Status to done, Repo Common ID to the canonical project ID
and Branch / HEAD State to the current branch and revision. For tracked handoffs,
a final single-parent commit that changes only SESSION-CONTEXT.md may name the
immediate parent revision. This avoids a self-referential commit hash.

Only a trusted absolute local bare Git upstream with the exact branch tip is
supported for closure. The operator must confirm that no PR applies. Network
remotes and PR-dependent sessions remain blocked pending separately authorized
verification. Do not reconfigure an upstream to obtain clearance.

Review the preview before supplying its exact digest. The stop confirmation
covers all clients sharing this database, including manual agents and any former
recovery worker. Do not supply it unless their termination is established.

```powershell
$context = @("--project", "C:\dev\project", "--home", "C:\private-state")
$preview = python -B -m orchestrator @context session close --confirm-stopped --no-pr | ConvertFrom-Json
$preview
# Only after reviewing a successful preview
python -B -m orchestrator @context session close --confirm-stopped --no-pr --apply --confirm $preview.confirm
```

Exit 0 indicates the requested preview or operation succeeded. Check status.
Exit 2 blocks the operation, 3 indicates missing evidence and 4 means inspection
or I/O failed. Preserve all work on any failure. The first confirmed closure pins
the canonical home by digest in the Git common directory and backs up the v1
database before migration. Schema v2 reserves a run as closing. The receipt and
the two terminal facts commit together with archived. Use telemetry list to check
the latest run. Only telemetry enable --new-run --confirm-clients-stopped opens a
successor after archival. A prior receipt never transfers to the next session.

Archives live under the state home's .e-ai-accelerator/archives directory, grouped
by repository hash, worktree hash and run UUID. The filename is the SHA-256 of the
original bytes plus .md. Protect the state home and its ancestors. Windows requires
local NTFS with private ACLs. On POSIX use a private local filesystem. To restore,
copy to an unused isolated path and compare the size and SHA-256 with the receipt.
Never overwrite a working handoff. Retain all backups and partials for human review.

If interrupted after reservation, establish that the old owner stopped, then run
both commands again with --reconcile and a fresh recovery digest. Reconciliation
increments the generation and accepts only matching bytes and evidence. If WAL
sidecars remain after a crash, --reconcile returns runtime_recovery_preview.
Confirming this digest only reopens the existing database and requests a SQLite
checkpoint. After runtime_reopened repeat the preview for a new closure digest.
If no reservation survived, use a normal preview. Never delete sidecars manually.

When synchronization or task evidence prevents closure, session rescue offers a
separate preview. Repeat session rescue --apply --confirm with its own digest for
a handoff-only copy in a separate rescue namespace. It does not archive unrelated
changes, issue a closure receipt or change telemetry state.

## Temporary worktree review

Use only for trusted local repositories. The CLI reads evidence and never grants
permission, changes registration, consumes an approval or removes a worktree.
An operator maintains the temporary register and approval log outside the target.
Keep any tree that lacks evidence, including a previous session without a
registration. No retroactive registration or fallback to a rescue copy.

Run the CLI from the accelerator checkout with --project pointing to the exact
primary root. The temporary tree must be a separate, non-nested linked checkout
of the same repository. During its open telemetry run, the operator designates
the temporary tree and the intended integration branch. Record the returned
registration, run, target and base in the private register.

```powershell
$ctx = @("--project", "C:\dev\main", "--home", "C:\private-state")
$tree = @("--target", "C:\dev\temporary", "--base", "main")
$id = python -B -m orchestrator @ctx worktree identity @tree | ConvertFrom-Json
$id
```

After verified closure, retrieve the original registration from the register.
Check out the intended base in the primary worktree. Both branches must use
their own same-name tracking branch on the same canonical local bare upstream. The current base tip
must contain the archived target commit. A network remote, PR-dependent
integration or uncertain merge evidence cannot qualify in this increment.
Confirm that all writers, including editors outside the orchestrator, have
stopped and that no PR applies before supplying the flags below.

```powershell
$check = @("--registration", $id.registration, "--confirm-stopped", "--no-pr")
$report = python -B -m orchestrator @ctx worktree eligibility @tree @check | ConvertFrom-Json
$report
```

Submodule metadata, gitlinks and ignored entries block the report. Missing tracking evidence returns exit 3.
The report checks participants, archive bytes, terminal events, receipt, identity and ancestry twice. Exit 0 indicates
identity_only or eligible_for_human_review. Exit 2 blocks review, 3 indicates
missing evidence and 4 indicates a verification error. Always keep the tree
unless a separate human decision covers precisely this report.

If the human approves, log the repository, registration, run, generation, SHA,
base tip, archive hash, expiry and one-use decision in the private register.
Recheck using the original value immediately before any separate operator action.

```powershell
python -B -m orchestrator @ctx worktree eligibility @tree @check --recheck $report.recheck
```

The comparison value is an unsigned digest with a five-minute lifetime. It is
not a credential. It does not extend expiry or prevent reuse of an external
decision. The operator must mark the approval consumed before acting and keep
writers stopped. Any mismatch, lapse or concurrent activity requires a new
review. No lock is held after the report. Only the operator may perform a
separate normal Git worktree removal. Never force it. Verify git worktree list
and record the outcome outside the target, including refusals or failures.
Do not delete a branch or directory, or prune as part of the procedure.

## GitHub read qualification (6A)

Run from the accelerator checkout.

```powershell
python -B -m orchestrator github qualify
python -B -m unittest discover -s tests -p test_github_read.py -v
```

This command uses two HTTPS listeners bound to IPv4 loopback. It accepts no
URL, repository, credential, TLS override or live mode. It runs before Git or
SQLite discovery. The clients use only a synthetic value in a fresh environment.
No gh session, user credential or project data is needed. Temporary certificate
material is generated for the exercise and removed when it ends. No certificate
is installed in the system trust store.

Requirements include curl 8.3 or later, OpenSSL with req -addext support and a
Python build with TLS. Windows uses System32 curl and the OpenSSL bundled with
Git under C:/Program Files/Git/usr/bin. Other systems use /usr/bin. The exercise
fails closed when these tools are unavailable.

Exit 0 and local_pass mean the synthetic repository, commit, source and base
references, merged PR and ancestry checks succeeded. The exercise also tries
301, 302, 303, 307 and 308 against three loopback destinations each.
The first uses the original address and port. The others use a second port
with localhost and the IPv4 literal respectively. Any follow-up request fails the exercise. Exit 3 indicates a failed
check or an unavailable dependency. Reports contain no raw response bodies.

The synthetic graph covers one merged PR and one later commit. It verifies
the previous base, source tip, two merge parents, merge SHA and final tip in a
complete comparison. Other histories and incomplete pages cannot qualify.

Both github_verified and authorized remain false. No real repository has been
qualified. Do not use the result to close a remote session, clear a worktree,
publish an event or approve a release. Real read access and write access each
require a separate decision. See [ADR-008](../docs/adr/008-github-read.md).

### Fixed-host GitHub read verification (6A.1)

`github qualify` remains unchanged and uses only loopback fixtures. Increment
6A.1 adds `github verify` for a single private repository over fixed
`https://api.github.com` HTTPS GET requests.

```powershell
# The external issuer prints one bounded JSON envelope on stdout.
$envelope | python -B -m orchestrator --project "C:\dev\project" github verify `
  --repo owner/name --repo-id 202 --pr 12 `
  --source fix/topic --base main --remote origin --auth-stdin
```

The command accepts no host, URL, token, TLS override, or apply flag. It runs
before `Store` discovery and never calls `gh`, reads ambient environment tokens,
or invokes a connector.

External provider requirements:

- Supply a short-lived GitHub App installation token (`token_type` equal to
  `installation`) through non-TTY stdin as a single UTF-8 JSON object up to
  4096 bytes.
- Include exactly the keys `provider`, `token`, `token_type`, `repository`,
  `repository_id`, `permissions`, and `expires_at`.
- Set `provider` to an external issuer alias. Values such as `gh`, `gh-cli`,
  `ambient`, `env`, `connector`, `pat`, `classic-pat`, and `oauth` are rejected.
- Set `permissions` to exactly `{"contents": "read", "metadata": "read", "pull_requests": "read"}`.
- Set `expires_at` to a future UTC timestamp (`YYYY-MM-DDTHH:MM:SSZ`) at most
  3600 seconds ahead.
- Bind the installation to the single target repository (`repository_selection`
  equal to `selected`, `total_count` equal to `1`, and one repository entry).
  The issuer validates the installation token's exact App permissions. The
  repository actor-permissions field is not used as a substitute for token
  permission evidence.

Transport and local Git safeguards:

- `curl` runs with `-q`, `--proto =https`, `--no-location`, `--max-redirs 0`,
  `--noproxy *`, `--retry 0`, `--request GET`, `--max-filesize`, timeouts, and
  `--variable` / `--expand-header` in a clean child environment containing only
  the OS system path and the single token variable.
- Responses must return HTTP 200, `num_redirects` equal to `0`,
  `application/json`, an empty `X-OAuth-Scopes` header, no `rel="next"` `Link`
  header on installation or compare routes, unique JSON object keys, and a body
  within the 256 KiB bound.
- Local binding checks that configured and effective remote URLs both resolve
  to the target `github.com` repository, rejects shallow repositories, grafts,
  replace refs, and `GIT_*` overrides, checks local and remote-tracking refs
  for drift, and confirms local commit ancestry and parents with
  `--no-replace-objects`.
- Remote verification executes 11 reads per run: installation scope,
  repository identity, source ref, base ref, source commit, pull request,
  comparison, then repeats source ref, base ref, repository identity, and
  installation scope to catch drift during the check.
- Supported compare topologies are `merge_at_tip` (one merge commit at the base
  tip with parents `[pr_base, head]`) and `merge_plus_one` (three commits
  `[pr_base, merge, tip]` where `merge` has parents `[pr_base, head]` and `tip`
  has parent `[merge]`).

Remaining limits:

- GitHub REST responses for `/installation/repositories` and `/repos/{owner}/{repo}`
  do not enumerate non-Git fine-grained scopes such as `issues: write`, so the
  verifier depends on the external issuer and installation configuration for
  those permissions.
- Classic PATs, fine-grained PATs, `gh` sessions, and connector credentials fail
  closed.
- Squash merges, rebase merges, fast-forward merges, octopus merges, extra
  commits beyond `merge_plus_one`, deleted branches, and paginated comparisons
  fail closed.
- A `verified_read_only` report keeps `authorized`, `lifecycle_clearance`, and
  `bridge_enabled` set to `false`. It never closes a session, clears a
  worktree, approves a release, or enables 6B.

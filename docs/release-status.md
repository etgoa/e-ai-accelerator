# Release status

## 6A.2 release candidate

This candidate builds on the local session lifecycle features and the 6A
GitHub read qualification. See the [6A.2 implementation plan](plans/6a2-release-candidate.html).

### Included

- Local session rosters and project-scoped handoffs
- Opt-in local telemetry and task tracking
- Offline session inspection and guarded lifecycle helpers
- Synthetic GitHub transport qualification
- Fixed-host, read-only verification of a selected repository and merged PR
- A configurable local GitHub App token issuer
- Linux and Windows CI for local tests and synthetic qualification
- Public quick-start, sessions, security, and GitHub read documentation

### Limits

- The configurable issuer is still a release candidate and needs review on
  more than one target shape.
- AGY and Copilot remain assist-only in the orchestrator.
- GitHub write transport, automatic publication, lifecycle clearance, and 6B
  are excluded.
- The live result on one repository does not qualify every repository or
  history topology.

### Local verification record

The full Python suite passed 135/135. The Node configuration tests passed 4/4.
Synthetic qualification returned local_pass with nine fixture reads and 15
blocked redirects. Node syntax, example JSON, PowerShell parsing, local
documentation links, and git diff --check passed.

The CI workflow runs the full Python suite on Linux. Its Windows job runs the
GitHub read suite and the cross-platform config and syntax checks. Existing
archive tests depend on Windows ACL ownership behavior that GitHub-hosted
Windows runners do not reproduce as the local test environment does.

Live read-only qualification passed for one private repository and PR before
the issuer was generalized. That result had 11 verified reads, local Git
binding, and merge_at_tip history. The configurable issuer itself was not run
with a credential during RC validation. Its execution flow still needs a
second authorized target before broad release.

## GitHub Pages

The docs directory is the proposed GitHub Pages source and uses GitHub's
built-in Jekyll theme. Pages has not been enabled or published. A human can
select the main branch and docs directory in repository Settings → Pages after
reviewing and pushing the release candidate. No Pages workflow or public
website is active yet.

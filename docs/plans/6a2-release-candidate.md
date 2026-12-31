# 6A.2 release candidate

## Goal

Make the verified GitHub read check reusable for a single configured target and
prepare public documentation without publishing or enabling write access.

## Scope

- Move App ID, installation ID, repository identity, PR, branches, key path, and
  local project path into a private JSON config outside the checkout.
- Keep the API host fixed to api.github.com and permissions fixed to read-only
  contents, metadata, and pull_requests.
- Request one repository ID per App installation token and validate GitHub's
  returned repository and permission grant before piping the token to the
  verifier.
- Add public documentation source under docs/ for quick start, sessions,
  security, and read qualification.
- Add CI on Linux and Windows for the Python suite, synthetic GitHub
  qualification, issuer config tests, and file format checks.
- Use GitHub Pages' built-in Jekyll support from the docs directory, with
  publication left for a later human-reviewed step.

## Acceptance

- Example JSON contains placeholders only and is valid JSON.
- Local config path is ignored by Git and remains outside the checkout.
- Node source passes syntax checking without executing the issuer.
- Existing 6A tests, full suite, synthetic qualify, docs link checks, and
  whitespace checks pass after the final edit.
- CI workflow YAML parses locally and uses read-only repository permissions.
- The public Pages source contains no personal paths, private target IDs, keys,
  tokens, or live-only evidence.
- No live request, push, Pages enablement, publication, 6B, or lifecycle
  clearance occurs in this increment.

## Known limits

Each App installation remains selected for one repository. A different repo
requires a corresponding App installation and its own local configuration.
The live qualification remains proven for the previously authorized target.
The configurable runner is a candidate until reviewed against additional
offline cases and a second authorized target.

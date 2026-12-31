# GitHub read qualification

GitHub verification is an opt-in, read-only check for one private repository
and one merged pull request. The verifier uses the fixed GitHub REST host over
HTTPS and supports only GET requests. Redirects, excessive permissions,
incomplete comparisons, unsupported merge histories, and local reference drift
fail closed.

## Prepare a local target

Create the local configuration directory, copy the example, and open it:

    New-Item -ItemType Directory -Force "$env:LOCALAPPDATA\e-ai-accelerator"
    Copy-Item .\scripts\github-6a-config.example.json "$env:LOCALAPPDATA\e-ai-accelerator\github-6a-config.json"
    notepad "$env:LOCALAPPDATA\e-ai-accelerator\github-6a-config.json"

Fill the placeholders
with:

- GitHub App ID and installation ID
- repository owner/name and numeric repository ID
- merged pull request number
- source and base branch names
- absolute local path to the private key
- absolute local path to the project checkout

Install the GitHub App with only the target repository selected. The token
issuer requests and checks exactly contents: read, metadata: read, and pull
requests: read. Keep the private key outside Git and protect it with local
account permissions. The configuration file contains local paths and is ignored
by Git. Never paste the key or token into a shell command or chat.

## Run the check

From PowerShell in the accelerator checkout:

    .\scripts\verify_github_pr_6a1.ps1

The issuer reads the PEM locally and pipes a short-lived, repository-scoped
installation token to the verifier through standard input. It does not write
the token to a file or print it. The verifier reports sanitized evidence.

## Interpret the result

verified_read_only means the selected repository, pull request, references,
history, local checkout binding, and read-only token scope passed this
qualification. It does not set authorized, lifecycle_clearance, or
bridge_enabled. It grants no permission to write to GitHub, close a session,
remove a worktree, or publish.

Supported histories are merge_at_tip and merge_plus_one. Other merge shapes,
deleted branches, pagination, and repository transfer cases require separate
qualification.

The issuer and runner have been exercised against one authorized target. The
configurable path is a candidate feature and should receive additional review
before broad distribution.

# Run a configured 6A read check

The verifier is reusable across repositories. It always contacts
`https://api.github.com` with GET requests and accepts only a short-lived GitHub
App installation token for one repository. Its permissions stay fixed at
`contents: read`, `metadata: read`, and `pull_requests: read`.

## Configure a local target

Create the private config directory and copy the example:

    New-Item -ItemType Directory -Force "$env:LOCALAPPDATA\e-ai-accelerator"
    Copy-Item .\scripts\github-6a-config.example.json "$env:LOCALAPPDATA\e-ai-accelerator\github-6a-config.json"
    notepad "$env:LOCALAPPDATA\e-ai-accelerator\github-6a-config.json"

Fill in the App ID, installation ID, repository name and stable
repository ID, merged PR number, source and base branch names, absolute private
key path, and absolute local checkout path. The App must be installed with
`Only select repositories` and only the target repository selected.

Do not add a token or App private key to this JSON. Do not copy the PEM into the
repository. Protect the key using the Windows account's file permissions. The
example file contains placeholders and is safe to commit.

## Run

From PowerShell in the accelerator checkout:

```powershell
.scripts\verify_github_pr_6a1.ps1
```

The runner reads the local JSON configuration, the Node issuer signs a
short-lived App JWT using the private key, and GitHub returns an installation
token limited to the configured repository and fixed read permissions. The
runner pipes the token envelope directly to `github verify`. It is not saved
or printed.

The verifier checks the private repository ID and name, selected installation
scope, exact target PR, merge ancestry, local Git binding, drift, HTTPS
transport, redirects, response limits, and read-only evidence. Supported merge
histories are `merge_at_tip` and `merge_plus_one`. Unsupported history shapes
fail closed.

`verified_read_only` qualifies only the named repository and PR for read-only
inspection. It does not authorize lifecycle clearance, publication, or 6B.

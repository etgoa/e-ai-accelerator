# Security and scope

The accelerator coordinates local work. It does not grant provider credentials
or release authority.

## Local state

Use a private state directory outside project repositories. Local event history
may contain task prompts or project context. Keep backups private too.

## Provider roles

Rosters record assigned responsibility. They do not authenticate a provider.
AGY and Copilot remain assist-only in the orchestrator. Human release approval
is a separate role.

## GitHub access

The 6A verifier is read-only. It fixes the API host, uses GET requests, rejects
redirects, bounds response time and size, verifies a single selected repository,
and checks the local Git binding against the remote evidence. The issuer requests
only contents, metadata, and pull request read permissions.

The qualification result is limited to one repository and PR. It does not
enable lifecycle operations or GitHub writes. GitHub write transport and 6B
publication are not part of the current release candidate.

## Secrets

Keep GitHub App private keys outside the repository. Do not commit private keys,
tokens, or local configuration. The sample configuration contains placeholders.
The local 6A configuration is ignored by Git.

## Human release control

The accelerator does not autonomously push, merge, publish, deploy, or remove
project worktrees. A human keeps release control.

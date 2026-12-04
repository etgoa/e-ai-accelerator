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


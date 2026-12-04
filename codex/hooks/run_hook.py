#!/usr/bin/env python3
"""OpenAI Codex rust-v0.173.0 hook entrypoint delegating to guardrails.adapters."""

from __future__ import annotations

import sys
from pathlib import Path

ACCELERATOR_ROOT = Path(__file__).resolve().parents[2]
if str(ACCELERATOR_ROOT) not in sys.path:
    sys.path.insert(0, str(ACCELERATOR_ROOT))

from guardrails.adapters import handle_codex_event  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    event_type = args[0] if args else "PreToolUse"
    stdin_text = sys.stdin.read() if sys.stdin and not sys.stdin.isatty() else "{}"
    try:
        exit_code, stdout_text, stderr_text = handle_codex_event(
            stdin_text,
            event_type,
            ACCELERATOR_ROOT,
        )
    except Exception as exc:
        if event_type == "PreToolUse":
            sys.stderr.write(f"Guardrail hook failure ({exc}); failing closed.\n")
            return 2
        return 0

    if stdout_text:
        sys.stdout.write(stdout_text + ("\n" if not stdout_text.endswith("\n") else ""))
    if stderr_text:
        sys.stderr.write(stderr_text + ("\n" if not stderr_text.endswith("\n") else ""))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())

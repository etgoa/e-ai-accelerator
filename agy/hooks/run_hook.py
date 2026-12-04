#!/usr/bin/env python3
"""Antigravity lifecycle hook entrypoint delegating to guardrails.adapters."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ACCELERATOR_ROOT = Path(__file__).resolve().parents[2]
if str(ACCELERATOR_ROOT) not in sys.path:
    sys.path.insert(0, str(ACCELERATOR_ROOT))

from guardrails.adapters import handle_agy_event  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    event_type = args[0] if args else "PreToolUse"
    headless = "--headless" in args
    stdin_text = sys.stdin.read() if sys.stdin and not sys.stdin.isatty() else "{}"
    try:
        exit_code, stdout_json = handle_agy_event(
            stdin_text,
            event_type,
            ACCELERATOR_ROOT,
            headless_mode=headless,
        )
    except Exception as exc:
        if event_type == "PreToolUse":
            decision = "deny" if headless else "ask"
            stdout_json = json.dumps({"decision": decision, "reason": f"Hook failure ({exc}); failing closed."})
        else:
            stdout_json = "{}"
        exit_code = 0
    print(stdout_json)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())

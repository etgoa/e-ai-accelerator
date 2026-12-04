#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-python3}"

echo "e-ai-accelerator Orchestrator Setup Check"
"$PYTHON_BIN" "$SCRIPT_DIR/installer.py" doctor --root "$REPO_ROOT" --report "$@"
echo "Note: Full orchestrator runtime (Phase 2) is scheduled next in SESSION-CONTEXT.md."

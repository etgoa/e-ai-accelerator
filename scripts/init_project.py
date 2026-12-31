#!/usr/bin/env python3
"""Safely bootstrap a full-stack repository with e-ai-accelerator project files."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path

ACCELERATOR_ROOT = Path(__file__).resolve().parents[1]
TEMPLATES_DIR = ACCELERATOR_ROOT / "templates" / "project"

BEGIN_MARKER = "<!-- BEGIN E-AI-ACCELERATOR PROJECT MANAGED -->"
END_MARKER = "<!-- END E-AI-ACCELERATOR PROJECT MANAGED -->"

RECOMMENDED_GITIGNORE = [".env", ".env.*", "!.env.example", "*.pem", "*.key"]


def resolve_within_root(root: Path, relative_or_path: str | Path) -> Path:
    """Resolve target path and reject any traversal outside root."""
    root_resolved = root.resolve()
    candidate = (root_resolved / relative_or_path).resolve()
    try:
        candidate.relative_to(root_resolved)
    except ValueError as exc:
        raise ValueError(f"Path '{candidate}' escapes target root '{root_resolved}'") from exc
    return candidate


def merge_managed_block(existing: str, block_body: str) -> str:
    """Insert or replace the delimited managed block without clobbering user content."""
    wrapped = f"{BEGIN_MARKER}\n{block_body.strip()}\n{END_MARKER}"
    if BEGIN_MARKER in existing and END_MARKER in existing:
        start_idx = existing.index(BEGIN_MARKER)
        end_idx = existing.index(END_MARKER) + len(END_MARKER)
        before = existing[:start_idx].rstrip()
        after = existing[end_idx:].lstrip()
        parts = [p for p in (before, wrapped, after) if p]
        return "\n\n".join(parts) + "\n"
    if not existing.strip():
        return wrapped + "\n"
    return existing.rstrip() + "\n\n" + wrapped + "\n"


def _git_metadata(target: Path) -> tuple[str, str]:
    """Detect (repo_common_id, branch_or_head_state) cleanly for git repos."""
    def _run(args: list[str]) -> tuple[int, str]:
        try:
            proc = subprocess.run(
                ["git", "-C", str(target), *args],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            return proc.returncode, proc.stdout.strip()
        except OSError:
            return 1, ""

    rc, common_dir = _run(["rev-parse", "--path-format=absolute", "--git-common-dir"])
    if rc == 0 and common_dir:
        common_id = hashlib.sha256(common_dir.lower().encode("utf-8")).hexdigest()[:12]
    else:
        common_id = "non-git-" + hashlib.sha256(str(target).lower().encode("utf-8")).hexdigest()[:8]

    rc_sym, branch = _run(["symbolic-ref", "-q", "--short", "HEAD"])
    if rc_sym == 0 and branch:
        rc_head, _ = _run(["rev-parse", "--verify", "HEAD"])
        branch_state = branch if rc_head == 0 else f"unborn:{branch}"
    else:
        rc_sha, sha = _run(["rev-parse", "--short", "HEAD"])
        branch_state = f"detached:{sha}" if rc_sha == 0 and sha else "unborn:main"

    return common_id, branch_state


def audit_gitignore(target: Path, *, update: bool = False) -> list[str]:
    """Return missing secret exclusions in <target>/.gitignore, optionally appending them."""
    gi_path = resolve_within_root(target, ".gitignore")
    existing = gi_path.read_text(encoding="utf-8", errors="replace") if gi_path.is_file() else ""
    lines = {ln.strip() for ln in existing.splitlines() if ln.strip() and not ln.strip().startswith("#")}
    missing = [item for item in RECOMMENDED_GITIGNORE if item not in lines]
    if update and missing:
        addition = "\n# Added by e-ai-accelerator secret hygiene audit\n" + "\n".join(missing) + "\n"
        new_text = (existing.rstrip() + "\n" + addition) if existing.strip() else addition.lstrip()
        gi_path.write_text(new_text, encoding="utf-8")
    return missing


def init_project(
    target_dir: Path,
    *,
    accelerator_root: Path = ACCELERATOR_ROOT,
    force_handoff: bool = False,
    update_gitignore: bool = False,
    with_context_registry: bool = False,
) -> dict[str, object]:
    """Initialize AGENTS.md (merged) and SESSION-CONTEXT.md inside target_dir."""
    target = target_dir.resolve()
    if not target.is_dir():
        raise FileNotFoundError(f"Target directory does not exist: {target}")

    acc_root = accelerator_root.resolve()
    project_name = target.name
    today = date.today().isoformat()
    common_id, branch_state = _git_metadata(target)

    agents_tmpl = (TEMPLATES_DIR / "AGENTS.md.template").read_text(encoding="utf-8")
    agents_rendered = (
        agents_tmpl.replace("{{PROJECT_NAME}}", project_name)
        .replace("{{ACCELERATOR_ROOT}}", str(acc_root))
    )
    agents_path = resolve_within_root(target, "AGENTS.md")
    existing_agents = agents_path.read_text(encoding="utf-8") if agents_path.is_file() else ""
    merged_agents = merge_managed_block(existing_agents, agents_rendered)
    agents_path.write_text(merged_agents, encoding="utf-8")

    handoff_path = resolve_within_root(target, "SESSION-CONTEXT.md")
    handoff_action = "preserved_existing"
    if force_handoff or not handoff_path.exists():
        handoff_tmpl = (TEMPLATES_DIR / "SESSION-CONTEXT.md.template").read_text(encoding="utf-8")
        handoff_rendered = (
            handoff_tmpl.replace("{{PROJECT_NAME}}", project_name)
            .replace("{{SESSION_ID}}", f"init-{today}")
            .replace("{{REPO_COMMON_ID}}", common_id)
            .replace("{{WORKTREE_PATH}}", str(target))
            .replace("{{BRANCH_STATE}}", branch_state)
            .replace("{{UPDATED_AT}}", today)
        )
        handoff_path.write_text(handoff_rendered, encoding="utf-8")
        handoff_action = "overwritten" if force_handoff and handoff_path.exists() else "created"

    decisions_path = resolve_within_root(target, "docs/context/decisions.json")
    decisions_action = "skipped"
    if with_context_registry:
        if decisions_path.exists():
            decisions_action = "preserved_existing"
        else:
            decisions_path.parent.mkdir(parents=True, exist_ok=True)
            registry_payload: dict[str, object] = {
                "schema_version": 1,
                "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "decisions": [],
            }
            if re.fullmatch(r"[A-Za-z0-9._-]+", project_name) and len(project_name) <= 128:
                registry_payload["project_id"] = project_name
            decisions_path.write_text(
                json.dumps(registry_payload, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            decisions_action = "created"

    missing_gitignore = audit_gitignore(target, update=update_gitignore)
    return {
        "target": str(target),
        "agents_path": str(agents_path),
        "handoff_path": str(handoff_path),
        "handoff_action": handoff_action,
        "decisions_path": str(decisions_path),
        "decisions_action": decisions_action,
        "missing_gitignore": missing_gitignore,
        "gitignore_updated": bool(update_gitignore and missing_gitignore),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bootstrap a project for e-ai-accelerator")
    parser.add_argument("--target", required=True, help="Path to target project repository")
    parser.add_argument("--root", default=str(ACCELERATOR_ROOT), help="Path to e-ai-accelerator checkout")
    parser.add_argument("--force", action="store_true", help="Overwrite existing SESSION-CONTEXT.md")
    parser.add_argument("--update-gitignore", action="store_true", help="Append missing secret rules to .gitignore")
    parser.add_argument(
        "--with-context-registry",
        action="store_true",
        help="Opt-in: create docs/context/decisions.json if absent",
    )
    args = parser.parse_args(argv)

    result = init_project(
        Path(args.target),
        accelerator_root=Path(args.root),
        force_handoff=args.force,
        update_gitignore=args.update_gitignore,
        with_context_registry=args.with_context_registry,
    )
    print(f"Bootstrapped project: {result['target']}")
    print(f"  AGENTS.md        : {result['agents_path']} (managed block merged)")
    print(f"  SESSION-CONTEXT  : {result['handoff_path']} ({result['handoff_action']})")
    if result["decisions_action"] != "skipped":
        print(f"  decisions.json   : {result['decisions_path']} ({result['decisions_action']})")
    missing = result["missing_gitignore"]
    if missing and not result["gitignore_updated"]:
        print(f"  WARNING          : .gitignore missing secret entries: {', '.join(missing)}")
    elif result["gitignore_updated"]:
        print("  .gitignore       : appended missing secret hygiene entries")
    else:
        print("  .gitignore       : secret hygiene rules look good")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

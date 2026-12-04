#!/usr/bin/env python3
"""Cross-platform non-destructive installer, updater, doctor, and restorer for e-ai-accelerator."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_ROOT = Path(__file__).resolve().parents[1]

BEGIN_MARKER = "<!-- BEGIN E-AI-ACCELERATOR MANAGED -->"
END_MARKER = "<!-- END E-AI-ACCELERATOR MANAGED -->"


class ConflictError(RuntimeError):
    """Raised when modifying or restoring hooks would overwrite or shift unrelated user entries."""


def ps_single_quote_escape(value: str) -> str:
    """Escape apostrophes for PowerShell single-quoted literals."""
    return value.replace("'", "''")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def canonical_json_hash(obj: Any) -> str:
    encoded = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return sha256_bytes(encoded)


def _merge_managed_block(existing: str, block_body: str) -> str:
    wrapped = f"{BEGIN_MARKER}\n{block_body.strip()}\n{END_MARKER}"
    if BEGIN_MARKER in existing and END_MARKER in existing:
        start = existing.index(BEGIN_MARKER)
        end = existing.index(END_MARKER) + len(END_MARKER)
        before = existing[:start].rstrip()
        after = existing[end:].lstrip()
        parts = [p for p in (before, wrapped, after) if p]
        return "\n\n".join(parts) + "\n"
    if not existing.strip():
        return wrapped + "\n"
    return existing.rstrip() + "\n\n" + wrapped + "\n"


def _strip_managed_block(existing: str) -> str:
    if BEGIN_MARKER not in existing or END_MARKER not in existing:
        return existing
    start = existing.index(BEGIN_MARKER)
    end = existing.index(END_MARKER) + len(END_MARKER)
    before = existing[:start].rstrip()
    after = existing[end:].lstrip()
    parts = [p for p in (before, after) if p]
    return ("\n\n".join(parts) + "\n") if parts else ""


def _build_rendered_agy_hooks(acc_root: Path, python_exe: str) -> dict[str, Any]:
    hook_script = acc_root / "agy" / "hooks" / "run_hook.py"
    def _cmd(event: str) -> str:
        return f'"{python_exe}" "{hook_script}" {event}'

    raw = (acc_root / "agy" / "plugin" / "hooks.json.template").read_text(encoding="utf-8")
    rendered = (
        raw.replace("{{AGY_HOOK_CMD_SESSION_START}}", _cmd("SessionStart").replace("\\", "\\\\").replace('"', '\\"'))
        .replace("{{AGY_HOOK_CMD_PRE_TOOL_USE}}", _cmd("PreToolUse").replace("\\", "\\\\").replace('"', '\\"'))
        .replace("{{AGY_HOOK_CMD_STOP}}", _cmd("Stop").replace("\\", "\\\\").replace('"', '\\"'))
    )
    return json.loads(rendered)


def _build_rendered_codex_hooks(acc_root: Path, python_exe: str) -> dict[str, Any]:
    hook_script = acc_root / "codex" / "hooks" / "run_hook.py"
    posix_py = Path(python_exe).as_posix()
    posix_script = hook_script.as_posix()
    win_py = ps_single_quote_escape(str(Path(python_exe)))
    win_script = ps_single_quote_escape(str(hook_script))

    def _posix_cmd(event: str) -> str:
        return f'"{posix_py}" "{posix_script}" {event}'

    def _win_cmd(event: str) -> str:
        return f"& '{win_py}' '{win_script}' {event}; exit $LASTEXITCODE"

    def _json_esc(val: str) -> str:
        return json.dumps(val)[1:-1]

    raw = (acc_root / "codex" / "hooks.json.template").read_text(encoding="utf-8")
    rendered = raw
    for ev_key, ev_name in (
        ("SESSION_START", "SessionStart"),
        ("PRE_TOOL_USE", "PreToolUse"),
        ("STOP", "Stop"),
    ):
        rendered = rendered.replace(f"{{{{CODEX_CMD_POSIX_{ev_key}}}}}", _json_esc(_posix_cmd(ev_name)))
        rendered = rendered.replace(f"{{{{CODEX_CMD_WIN_{ev_key}}}}}", _json_esc(_win_cmd(ev_name)))
    return json.loads(rendered)


def _state_dir(home: Path) -> Path:
    return home / ".e-ai-accelerator"


def _manifest_path(home: Path) -> Path:
    return _state_dir(home) / "manifest.json"


def _load_manifest(home: Path) -> dict[str, Any] | None:
    mp = _manifest_path(home)
    if not mp.is_file():
        return None
    return json.loads(mp.read_text(encoding="utf-8"))


def _create_backup(home: Path, paths: list[Path], dry_run: bool) -> str | None:
    existing = [p for p in paths if p.exists()]
    if not existing:
        return None
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    if dry_run:
        return ts
    bdir = _state_dir(home) / "backups" / ts
    for src in existing:
        try:
            rel = src.relative_to(home)
        except ValueError:
            rel = Path(src.name)
        dst = bdir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    return ts


def _collect_skill_files(src_skills_dir: Path, prefix: str = "") -> tuple[dict[str, bytes], list[str]]:
    """Collect relative POSIX file paths -> raw bytes for all canonical e-ai-* skills."""
    files: dict[str, bytes] = {}
    names: list[str] = []
    for skill_dir in sorted(src_skills_dir.iterdir()):
        if not skill_dir.is_dir() or not skill_dir.name.startswith("e-ai-"):
            continue
        names.append(skill_dir.name)
        for item in sorted(skill_dir.rglob("*")):
            if item.is_file():
                rel = item.relative_to(src_skills_dir).as_posix()
                key = f"{prefix}{rel}" if prefix else rel
                files[key] = item.read_bytes()
    return files, names


def _prune_empty_dirs(root_dir: Path, *, remove_root: bool = False) -> None:
    """Remove empty directories bottom-up without ever deleting non-empty directories."""
    if not root_dir.is_dir():
        return
    for dirpath, _, _ in os.walk(root_dir, topdown=False):
        p = Path(dirpath)
        if p == root_dir and not remove_root:
            continue
        try:
            if not any(p.iterdir()):
                p.rmdir()
        except OSError:
            pass


def _sync_managed_files(
    root_dir: Path,
    desired_files: dict[str, bytes],
    existing_owned: dict[str, str],
    *,
    dry_run: bool,
) -> dict[str, str]:
    """Install/update managed files with strict per-file ownership preflight (no rmtree)."""
    # Preflight: refuse to overwrite unmanaged pre-existing or externally modified files.
    for rel_path in sorted(desired_files):
        target = root_dir / rel_path
        if target.is_symlink():
            raise ConflictError(f"Refusing to overwrite symlink at managed path '{target}'.")
        if target.exists():
            if not target.is_file():
                raise ConflictError(f"Expected file at '{target}', found non-file entry.")
            if rel_path not in existing_owned:
                raise ConflictError(
                    f"Pre-existing unmanaged file blocks install at '{target}'."
                )
            if sha256_file(target) != existing_owned[rel_path]:
                raise ConflictError(
                    f"Managed file '{target}' was modified externally; refusing to overwrite."
                )

    stale_paths = set(existing_owned.keys()) - set(desired_files.keys())
    for rel_path in sorted(stale_paths):
        target = root_dir / rel_path
        if target.is_file() and sha256_file(target) != existing_owned[rel_path]:
            raise ConflictError(
                f"Stale managed file '{target}' was modified externally; refusing to delete."
            )

    new_owned = {rel: sha256_bytes(content) for rel, content in desired_files.items()}
    if dry_run:
        return new_owned

    for rel_path, content in desired_files.items():
        target = root_dir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)

    for rel_path in sorted(stale_paths):
        (root_dir / rel_path).unlink(missing_ok=True)
    _prune_empty_dirs(root_dir, remove_root=False)
    return new_owned


def _remove_managed_files(
    root_dir: Path,
    owned_files: dict[str, str],
    *,
    dry_run: bool,
    remove_root_if_empty: bool = False,
) -> None:
    """Remove only manifest-owned files whose SHA-256 matches, preserving user additions."""
    for rel_path, expected_hash in sorted(owned_files.items()):
        target = root_dir / rel_path
        if target.exists():
            if not target.is_file():
                raise ConflictError(f"Expected file at '{target}', found non-file entry.")
            if sha256_file(target) != expected_hash:
                raise ConflictError(
                    f"Managed file '{target}' was modified externally; refusing to delete."
                )

    if dry_run:
        return

    for rel_path in sorted(owned_files):
        (root_dir / rel_path).unlink(missing_ok=True)
    _prune_empty_dirs(root_dir, remove_root=remove_root_if_empty)


def _load_codex_hooks_file(hooks_path: Path) -> dict[str, Any]:
    if not hooks_path.is_file():
        return {"hooks": {}}
    data = json.loads(hooks_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ConflictError(f"Expected JSON object in {hooks_path}")
    hooks = data.get("hooks")
    if hooks is None:
        data["hooks"] = {}
    elif not isinstance(hooks, dict):
        raise ConflictError(f"Expected 'hooks' object in {hooks_path}")
    return data


def _verify_existing_coordinates(
    hooks_data: dict[str, Any],
    coords: list[dict[str, Any]],
) -> None:
    """Verify every recorded coordinate still matches its manifest definition hash."""
    hooks_map = hooks_data.get("hooks", {})
    for coord in coords:
        ev = coord["event"]
        g_idx = coord["group_index"]
        h_idx = coord["handler_index"]
        groups = hooks_map.get(ev)
        if not isinstance(groups, list) or g_idx >= len(groups):
            raise ConflictError(
                f"Manifest coordinate {ev}[{g_idx}].hooks[{h_idx}] is missing in hooks.json."
            )
        group = groups[g_idx]
        handlers = group.get("hooks") if isinstance(group, dict) else None
        if not isinstance(handlers, list) or h_idx >= len(handlers):
            raise ConflictError(
                f"Manifest handler coordinate {ev}[{g_idx}].hooks[{h_idx}] is missing in hooks.json."
            )
        entry_payload = {
            "matcher": group.get("matcher"),
            "handler": handlers[h_idx],
        }
        actual_hash = canonical_json_hash(entry_payload)
        if actual_hash != coord["definition_sha256"]:
            raise ConflictError(
                f"Coordinate {ev}[{g_idx}].hooks[{h_idx}] was modified externally "
                f"(expected {coord['definition_sha256'][:12]}, got {actual_hash[:12]})."
            )


def _merge_codex_hooks(
    hooks_data: dict[str, Any],
    rendered_hooks: dict[str, Any],
    existing_coords: list[dict[str, Any]] | None,
    hook_script: Path,
) -> tuple[dict[str, Any], list[dict[str, Any]], bool]:
    """Install (tail-append) or update (in-place) managed Codex hooks without custom tags."""
    hooks_map = hooks_data.setdefault("hooks", {})
    if "description" not in hooks_data and "description" in rendered_hooks:
        hooks_data["description"] = rendered_hooks["description"]

    script_hash = sha256_file(hook_script)
    new_coords: list[dict[str, Any]] = []
    definitions_changed = False

    if existing_coords:
        _verify_existing_coordinates(hooks_data, existing_coords)
        coord_by_event = {c["event"]: c for c in existing_coords}
    else:
        coord_by_event = {}

    for ev, desired_groups in rendered_hooks.get("hooks", {}).items():
        desired_group = desired_groups[0]
        desired_handler = desired_group["hooks"][0]
        desired_matcher = desired_group.get("matcher")
        entry_payload = {"matcher": desired_matcher, "handler": desired_handler}
        new_def_hash = canonical_json_hash(entry_payload)

        ev_list = hooks_map.setdefault(ev, [])
        if not isinstance(ev_list, list):
            raise ConflictError(f"Expected list under hooks.{ev}")

        if ev in coord_by_event:
            c = coord_by_event[ev]
            g_idx = c["group_index"]
            h_idx = c["handler_index"]
            if new_def_hash != c["definition_sha256"]:
                definitions_changed = True
            target_group = ev_list[g_idx]
            if desired_matcher is None:
                target_group.pop("matcher", None)
            else:
                target_group["matcher"] = desired_matcher
            target_group["hooks"][h_idx] = desired_handler
        else:
            g_idx = len(ev_list)
            h_idx = 0
            ev_list.append(desired_group)
            definitions_changed = True

        new_coords.append(
            {
                "event": ev,
                "group_index": g_idx,
                "handler_index": h_idx,
                "definition_sha256": new_def_hash,
                "script_path": str(hook_script),
                "script_sha256": script_hash,
            }
        )

    return hooks_data, new_coords, definitions_changed


def _remove_codex_hooks(
    hooks_data: dict[str, Any],
    coords: list[dict[str, Any]],
    *,
    force_reindex: bool = False,
) -> dict[str, Any]:
    """Remove only manifest-owned handlers/groups, preserving sibling & user hook indices."""
    _verify_existing_coordinates(hooks_data, coords)
    hooks_map = hooks_data.get("hooks", {})

    # Group coordinates by (event, group_index)
    by_group: dict[tuple[str, int], list[dict[str, Any]]] = {}
    for c in coords:
        by_group.setdefault((c["event"], c["group_index"]), []).append(c)

    for (ev, g_idx), group_coords in sorted(by_group.items(), key=lambda kv: (kv[0][0], -kv[0][1])):
        ev_list = hooks_map.get(ev, [])
        group = ev_list[g_idx]
        handlers = group.get("hooks", [])
        managed_indices = {c["handler_index"] for c in group_coords}
        all_handlers_managed = managed_indices == set(range(len(handlers)))

        if all_handlers_managed:
            trailing_user_groups = g_idx < (len(ev_list) - 1)
            if trailing_user_groups and not force_reindex:
                raise ConflictError(
                    f"Cannot remove managed group {ev}[{g_idx}] without shifting subsequent "
                    f"user hook indices (use --force-reindex to override)."
                )
            ev_list.pop(g_idx)
            if not ev_list:
                hooks_map.pop(ev, None)
        else:
            # User added sibling handler(s) inside this group: never delete user siblings.
            for h_idx in sorted(managed_indices, reverse=True):
                if h_idx < (len(handlers) - 1) and not force_reindex:
                    raise ConflictError(
                        f"Cannot remove managed handler {ev}[{g_idx}].hooks[{h_idx}] because user-added "
                        f"sibling handler(s) follow it (use --force-reindex to override)."
                    )
                handlers.pop(h_idx)

    return hooks_data


def install_or_update(
    *,
    acc_root: Path,
    home: Path,
    targets: set[str],
    python_exe: str,
    dry_run: bool,
    mode: str,
) -> dict[str, Any]:
    """Execute install or update cleanly without touching config.toml or mcp_config.json."""
    acc_root = acc_root.resolve()
    home = home.resolve()
    existing_manifest = _load_manifest(home)
    if mode == "update" and existing_manifest is None:
        raise FileNotFoundError("No e-ai-accelerator manifest found; run install first.")

    skills_src = acc_root / "skills"
    agy_plugin_dir = home / ".gemini" / "config" / "plugins" / "e-ai-accelerator"
    codex_agents_path = home / ".codex" / "AGENTS.md"
    codex_hooks_path = home / ".codex" / "hooks.json"
    codex_skills_dir = home / ".agents" / "skills"

    backup_candidates: list[Path] = []
    if "agy" in targets and agy_plugin_dir.exists():
        backup_candidates.extend(
            p for p in (agy_plugin_dir / "plugin.json", agy_plugin_dir / "hooks.json", agy_plugin_dir / "rules" / "AGENTS.md") if p.exists()
        )
    if "codex" in targets:
        backup_candidates.extend([codex_agents_path, codex_hooks_path])

    backup_id = _create_backup(home, backup_candidates, dry_run=dry_run)

    manifest: dict[str, Any] = dict(existing_manifest or {})
    now = datetime.now(timezone.utc).isoformat()
    manifest.setdefault("installed_at", now)
    manifest["updated_at"] = now
    manifest["accelerator_root"] = str(acc_root)
    manifest["targets"] = sorted(set(manifest.get("targets", [])) | targets)
    retrust_required = False

    if "agy" in targets:
        plugin_json = (acc_root / "agy" / "plugin" / "plugin.json").read_bytes()
        agy_rules = (
            (acc_root / "agy" / "plugin" / "rules" / "AGENTS.md.template")
            .read_text(encoding="utf-8")
            .replace("{{ACCELERATOR_ROOT}}", str(acc_root))
            .encode("utf-8")
        )
        agy_hooks_bytes = (json.dumps(_build_rendered_agy_hooks(acc_root, python_exe), indent=2) + "\n").encode("utf-8")
        desired_agy_files, agy_skills = _collect_skill_files(skills_src, prefix="skills/")
        desired_agy_files["plugin.json"] = plugin_json
        desired_agy_files["rules/AGENTS.md"] = agy_rules
        desired_agy_files["hooks.json"] = agy_hooks_bytes

        existing_agy_owned = (manifest.get("agy") or {}).get("managed_files") or {}
        agy_owned = _sync_managed_files(
            agy_plugin_dir,
            desired_agy_files,
            existing_agy_owned,
            dry_run=dry_run,
        )
        manifest["agy"] = {
            "plugin_dir": str(agy_plugin_dir),
            "skills": agy_skills,
            "managed_files": agy_owned,
        }

    if "codex" in targets:
        codex_rules_body = (
            (acc_root / "codex" / "AGENTS.md.template")
            .read_text(encoding="utf-8")
            .replace("{{ACCELERATOR_ROOT}}", str(acc_root))
        )
        had_codex_agents = codex_agents_path.is_file()
        existing_agents = codex_agents_path.read_text(encoding="utf-8") if had_codex_agents else ""
        merged_agents = _merge_managed_block(existing_agents, codex_rules_body)

        hooks_data = _load_codex_hooks_file(codex_hooks_path)
        rendered_codex_hooks = _build_rendered_codex_hooks(acc_root, python_exe)
        existing_coords = (manifest.get("codex") or {}).get("hooks_coordinates")
        updated_hooks, new_coords, defs_changed = _merge_codex_hooks(
            hooks_data,
            rendered_codex_hooks,
            existing_coords,
            acc_root / "codex" / "hooks" / "run_hook.py",
        )
        retrust_required = defs_changed
        had_codex_hooks = codex_hooks_path.is_file()

        desired_codex_skills, codex_skills = _collect_skill_files(skills_src)
        existing_codex_owned = (manifest.get("codex") or {}).get("managed_skill_files") or {}
        codex_skill_owned = _sync_managed_files(
            codex_skills_dir,
            desired_codex_skills,
            existing_codex_owned,
            dry_run=dry_run,
        )
        if not dry_run:
            codex_agents_path.parent.mkdir(parents=True, exist_ok=True)
            codex_agents_path.write_text(merged_agents, encoding="utf-8")
            codex_hooks_path.parent.mkdir(parents=True, exist_ok=True)
            codex_hooks_path.write_text(json.dumps(updated_hooks, indent=2) + "\n", encoding="utf-8")

        prev_codex = manifest.get("codex") or {}
        manifest["codex"] = {
            "agents_path": str(codex_agents_path),
            "created_agents_file": prev_codex.get("created_agents_file", not had_codex_agents),
            "created_hooks_file": prev_codex.get("created_hooks_file", not had_codex_hooks),
            "skills_dir": str(codex_skills_dir),
            "skills": codex_skills,
            "managed_skill_files": codex_skill_owned,
            "hooks_path": str(codex_hooks_path),
            "hooks_coordinates": new_coords,
        }

    if not dry_run:
        _state_dir(home).mkdir(parents=True, exist_ok=True)
        _manifest_path(home).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    return {
        "mode": mode,
        "dry_run": dry_run,
        "backup_id": backup_id,
        "targets": sorted(targets),
        "retrust_required": retrust_required,
        "manifest_path": str(_manifest_path(home)),
    }


def restore_installation(*, home: Path, dry_run: bool, force_reindex: bool) -> dict[str, Any]:
    """Rollback manifest-tracked artifacts while preserving user files and hook trust indices."""
    home = home.resolve()
    manifest = _load_manifest(home)
    if manifest is None:
        return {"restored": False, "reason": "No manifest found; nothing to restore."}

    codex_info = manifest.get("codex") or {}
    if codex_info:
        hooks_path = Path(codex_info["hooks_path"])
        coords = codex_info.get("hooks_coordinates") or []
        if hooks_path.is_file() and coords:
            hooks_data = _load_codex_hooks_file(hooks_path)
            cleaned_hooks = _remove_codex_hooks(hooks_data, coords, force_reindex=force_reindex)
            if not dry_run:
                if not cleaned_hooks.get("hooks") and codex_info.get("created_hooks_file"):
                    hooks_path.unlink(missing_ok=True)
                else:
                    hooks_path.write_text(json.dumps(cleaned_hooks, indent=2) + "\n", encoding="utf-8")

        skills_dir = Path(codex_info["skills_dir"])
        owned_skill_files = codex_info.get("managed_skill_files") or {}
        if owned_skill_files:
            _remove_managed_files(skills_dir, owned_skill_files, dry_run=dry_run, remove_root_if_empty=False)

        agents_path = Path(codex_info["agents_path"])
        if agents_path.is_file():
            stripped = _strip_managed_block(agents_path.read_text(encoding="utf-8"))
            if not dry_run:
                if not stripped.strip() and codex_info.get("created_agents_file"):
                    agents_path.unlink(missing_ok=True)
                else:
                    agents_path.write_text(stripped, encoding="utf-8")

    agy_info = manifest.get("agy") or {}
    if agy_info:
        plugin_dir = Path(agy_info["plugin_dir"])
        owned_agy_files = agy_info.get("managed_files") or {}
        if owned_agy_files and plugin_dir.exists():
            _remove_managed_files(plugin_dir, owned_agy_files, dry_run=dry_run, remove_root_if_empty=True)

    if not dry_run:
        _manifest_path(home).unlink(missing_ok=True)

    return {"restored": True, "dry_run": dry_run}


def _tool_version(cmd: list[str]) -> str:
    if not shutil.which(cmd[0]):
        return "NOT FOUND"
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=5, check=False)
        out = (proc.stdout or proc.stderr).strip().splitlines()
        return out[0] if out else "installed"
    except (OSError, subprocess.SubprocessError):
        return "ERROR"


def run_doctor(*, acc_root: Path, home: Path, report: bool) -> int:
    """Inspect local prerequisites, manifest integrity, shell safety, and guardrail smoke check."""
    acc_root = acc_root.resolve()
    home = home.resolve()
    if str(acc_root) not in sys.path:
        sys.path.insert(0, str(acc_root))

    from guardrails.core import evaluate_command, load_policy

    manifest = _load_manifest(home)
    policy = load_policy(acc_root / "guardrails" / "policy.json")
    smoke = evaluate_command("git push origin main", str(acc_root), policy)
    repo_agents_bytes = (acc_root / "AGENTS.md").stat().st_size if (acc_root / "AGENTS.md").is_file() else 0

    comspec = os.environ.get("COMSPEC", "")
    ps_bin = shutil.which("pwsh") or shutil.which("powershell")
    shell_status = f"powershell={ps_bin or 'missing'} comspec={Path(comspec).name if comspec else 'unset'}"

    script_integrity = "not_installed"
    if manifest and (manifest.get("codex") or {}).get("hooks_coordinates"):
        mismatches = 0
        for coord in manifest["codex"]["hooks_coordinates"]:
            sp = Path(coord["script_path"])
            if not sp.is_file() or sha256_file(sp) != coord["script_sha256"]:
                mismatches += 1
        script_integrity = "ok" if mismatches == 0 else f"MISMATCH ({mismatches})"

    info = {
        "os": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "python": platform.python_version(),
        "git": _tool_version(["git", "--version"]),
        "agy": _tool_version(["agy", "--version"]),
        "codex": _tool_version(["codex", "--version"]),
        "accelerator_root": str(acc_root),
        "repo_agents_bytes": repo_agents_bytes,
        "installed_manifest": str(_manifest_path(home)) if manifest else "none",
        "hook_script_integrity": script_integrity,
        "guardrail_smoke_push_origin": f"{smoke.action}:{smoke.rule_id}",
        "windows_shell": shell_status,
        "codex_hooks_trust_note": "Interactive /hooks trust required in Codex; Phase 2 app-server + Windows capability qualification separate.",
    }

    if report:
        print("=== e-ai-accelerator Redacted Doctor Report ===")
        for k, v in info.items():
            print(f"{k:28s}: {v}")
    else:
        print(json.dumps(info, indent=2))
    return 0 if smoke.action == "deny" else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="e-ai-accelerator cross-platform installer")
    parser.add_argument("action", choices=["install", "update", "restore", "status", "doctor"])
    parser.add_argument("--root", default=str(DEFAULT_ROOT), help="Path to e-ai-accelerator checkout")
    parser.add_argument("--home", default=str(Path.home()), help="Override user home directory (for testing)")
    parser.add_argument("--targets", default="agy,codex", help="Comma-separated targets: agy,codex")
    parser.add_argument("--dry-run", action="store_true", help="Preview changes without modifying files")
    parser.add_argument("--backup-id", default="", help="Optional backup id tag")
    parser.add_argument("--force-reindex", action="store_true", help="Allow restore even if user hook indices shift")
    parser.add_argument("--report", action="store_true", help="Print redacted human-readable doctor report")
    parser.add_argument("--verify-windows-dispatch", action="store_true",
                        help="Run disposable app-server and Windows sandbox probes")
    args = parser.parse_args(argv)
    if args.verify_windows_dispatch and args.action != "doctor":
        parser.error("--verify-windows-dispatch requires doctor")
    if args.verify_windows_dispatch and args.dry_run:
        parser.error("--verify-windows-dispatch runs live probes and writes a capability report")

    acc_root = Path(args.root).resolve()
    home = Path(args.home).resolve()
    targets = {t.strip().lower() for t in args.targets.split(",") if t.strip()}
    unknown = targets - {"agy", "codex"}
    if unknown:
        parser.error(f"Unsupported targets: {', '.join(sorted(unknown))}")

    try:
        if args.action in ("install", "update"):
            res = install_or_update(
                acc_root=acc_root,
                home=home,
                targets=targets,
                python_exe=sys.executable,
                dry_run=args.dry_run,
                mode=args.action,
            )
            print(json.dumps(res, indent=2))
            if res.get("retrust_required"):
                print(
                    "RE-TRUST REQUIRED: Managed Codex hook definitions changed. "
                    "Run /hooks inside Codex CLI to review and trust updated handlers.",
                    file=sys.stderr,
                )
            return 0
        if args.action == "restore":
            res = restore_installation(home=home, dry_run=args.dry_run, force_reindex=args.force_reindex)
            print(json.dumps(res, indent=2))
            return 0
        if args.action == "status":
            manifest = _load_manifest(home)
            print(json.dumps(manifest or {"installed": False}, indent=2))
            return 0
        if args.action == "doctor":
            if args.verify_windows_dispatch:
                if str(acc_root) not in sys.path:
                    sys.path.insert(0, str(acc_root))
                from orchestrator.qualification import qualify_windows
                from orchestrator.store import Conflict

                try:
                    print(json.dumps(qualify_windows(home, acc_root), indent=2))
                except (Conflict, OSError, subprocess.SubprocessError) as error:
                    print(f"ERROR: {error}", file=sys.stderr)
                    return 1
                return 0
            return run_doctor(acc_root=acc_root, home=home, report=args.report)
    except (ConflictError, FileNotFoundError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

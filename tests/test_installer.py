"""Isolated fake-HOME tests for onboarding/installer.py."""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from onboarding.installer import (  # noqa: E402
    ConflictError,
    install_or_update,
    ps_single_quote_escape,
    restore_installation,
)


class InstallerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmp.name)
        self.fake_home = self.tmp_path / "home"
        self.fake_home.mkdir()

        # Pre-seed user files that MUST survive install, update, and restore untouched.
        (self.fake_home / ".gemini" / "config").mkdir(parents=True)
        self.mcp_path = self.fake_home / ".gemini" / "config" / "mcp_config.json"
        self.orig_mcp = json.dumps({"mcpServers": {"github": {"command": "npx"}}}, indent=2)
        self.mcp_path.write_text(self.orig_mcp, encoding="utf-8")

        (self.fake_home / ".codex").mkdir(parents=True)
        self.config_toml_path = self.fake_home / ".codex" / "config.toml"
        self.orig_toml = 'model = "gpt-6.2-sol"\n[features]\nmemories = true\n'
        self.config_toml_path.write_text(self.orig_toml, encoding="utf-8")

        self.codex_agents_path = self.fake_home / ".codex" / "AGENTS.md"
        self.orig_agents = "# My Personal Codex Rules\nKeep diffs small.\n"
        self.codex_agents_path.write_text(self.orig_agents, encoding="utf-8")

        self.user_skill_dir = self.fake_home / ".agents" / "skills" / "my-custom-skill"
        self.user_skill_dir.mkdir(parents=True)
        (self.user_skill_dir / "SKILL.md").write_text("---\nname: my-custom-skill\ndescription: user\n---\n", encoding="utf-8")

        self.codex_hooks_path = self.fake_home / ".codex" / "hooks.json"
        self.orig_user_hook = {
            "hooks": {
                "PreToolUse": [
                    {
                        "matcher": "^Bash$",
                        "hooks": [{"type": "command", "command": "echo user-hook"}],
                    }
                ]
            }
        }
        self.codex_hooks_path.write_text(json.dumps(self.orig_user_hook, indent=2), encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _copy_acc_with_apostrophe(self) -> Path:
        root_copy = self.tmp_path / "O'Brien Test Root"
        for sub in ("agy", "codex", "skills", "guardrails"):
            shutil.copytree(REPO_ROOT / sub, root_copy / sub)
        return root_copy

    def test_install_idempotent_update_and_clean_restore(self) -> None:
        acc_copy = self._copy_acc_with_apostrophe()

        res1 = install_or_update(
            acc_root=acc_copy,
            home=self.fake_home,
            targets={"agy", "codex"},
            python_exe=r"C:\O'Brien\python.exe",
            dry_run=False,
            mode="install",
        )
        self.assertTrue(res1["retrust_required"])
        self.assertEqual(self.mcp_path.read_text(encoding="utf-8"), self.orig_mcp)
        self.assertEqual(self.config_toml_path.read_text(encoding="utf-8"), self.orig_toml)

        # Codex user skills placed in ~/.agents/skills/, NOT ~/.codex/skills/
        self.assertTrue((self.fake_home / ".agents" / "skills" / "e-ai-session-handoff" / "SKILL.md").is_file())
        self.assertFalse((self.fake_home / ".codex" / "skills").exists())

        # Apostrophe escaping in commandWindows
        hooks_data = json.loads(self.codex_hooks_path.read_text(encoding="utf-8"))
        # User PreToolUse remains at index 0; managed PreToolUse tail-appended at index 1
        self.assertEqual(hooks_data["hooks"]["PreToolUse"][0]["hooks"][0]["command"], "echo user-hook")
        win_cmd = hooks_data["hooks"]["PreToolUse"][1]["hooks"][0]["commandWindows"]
        self.assertIn(ps_single_quote_escape("O'Brien"), win_cmd)
        self.assertNotIn("_managed", hooks_data["hooks"]["PreToolUse"][1])

        # Idempotent repeat update preserves indices and does not ask for re-trust
        res2 = install_or_update(
            acc_root=acc_copy,
            home=self.fake_home,
            targets={"agy", "codex"},
            python_exe=r"C:\O'Brien\python.exe",
            dry_run=False,
            mode="update",
        )
        self.assertFalse(res2["retrust_required"])

        # Changed definition triggers retrust_required while preserving index 1
        res3 = install_or_update(
            acc_root=acc_copy,
            home=self.fake_home,
            targets={"agy", "codex"},
            python_exe=r"C:\Python312\python.exe",
            dry_run=False,
            mode="update",
        )
        self.assertTrue(res3["retrust_required"])

        # Clean restore preserves user files and index 0 user hook
        restored = restore_installation(home=self.fake_home, dry_run=False, force_reindex=False)
        self.assertTrue(restored["restored"])
        self.assertEqual(self.mcp_path.read_text(encoding="utf-8"), self.orig_mcp)
        self.assertEqual(self.config_toml_path.read_text(encoding="utf-8"), self.orig_toml)
        self.assertEqual(self.codex_agents_path.read_text(encoding="utf-8").strip(), self.orig_agents.strip())
        self.assertTrue((self.user_skill_dir / "SKILL.md").is_file())
        self.assertFalse((self.fake_home / ".agents" / "skills" / "e-ai-session-handoff").exists())
        self.assertFalse((self.fake_home / ".gemini" / "config" / "plugins" / "e-ai-accelerator").exists())
        restored_hooks = json.loads(self.codex_hooks_path.read_text(encoding="utf-8"))
        self.assertEqual(len(restored_hooks["hooks"]["PreToolUse"]), 1)
        self.assertEqual(restored_hooks["hooks"]["PreToolUse"][0]["hooks"][0]["command"], "echo user-hook")

    def test_restore_preserves_user_sibling_handler_inside_managed_group(self) -> None:
        install_or_update(
            acc_root=REPO_ROOT,
            home=self.fake_home,
            targets={"codex"},
            python_exe=sys.executable,
            dry_run=False,
            mode="install",
        )
        # User prepends a sibling handler inside managed PreToolUse group (so managed shifts or vice versa:
        # user appends at index 1 while managed sits at index 0 -> conflict; or if user prepends before?
        # Here we put user sibling at index 0? No, test tail-managed or conflict:
        # Put user sibling after managed handler inside same group -> must stop on conflict without --force-reindex,
        # OR put managed after user sibling -> removes only managed handler!)
        hooks_data = json.loads(self.codex_hooks_path.read_text(encoding="utf-8"))
        # Append a user sibling after managed handler inside PreToolUse[1].hooks
        hooks_data["hooks"]["PreToolUse"][1]["hooks"].append({"type": "command", "command": "echo user-sibling"})
        self.codex_hooks_path.write_text(json.dumps(hooks_data, indent=2), encoding="utf-8")

        with self.assertRaises(ConflictError):
            restore_installation(home=self.fake_home, dry_run=False, force_reindex=False)

        # With --force-reindex, managed handler is removed while user-added sibling survives!
        restore_installation(home=self.fake_home, dry_run=False, force_reindex=True)
        final_hooks = json.loads(self.codex_hooks_path.read_text(encoding="utf-8"))
        self.assertEqual(len(final_hooks["hooks"]["PreToolUse"]), 2)
        self.assertEqual(final_hooks["hooks"]["PreToolUse"][1]["hooks"][0]["command"], "echo user-sibling")

    def test_update_stops_on_external_coordinate_edit_and_restore_stops_on_trailing_user_group(self) -> None:
        install_or_update(
            acc_root=REPO_ROOT,
            home=self.fake_home,
            targets={"codex"},
            python_exe=sys.executable,
            dry_run=False,
            mode="install",
        )
        # Trailing user group added after managed PreToolUse[1] -> restore refuses without --force-reindex
        hooks_data = json.loads(self.codex_hooks_path.read_text(encoding="utf-8"))
        hooks_data["hooks"]["PreToolUse"].append({"matcher": "^Bash$", "hooks": [{"type": "command", "command": "echo later"}]})
        self.codex_hooks_path.write_text(json.dumps(hooks_data, indent=2), encoding="utf-8")
        with self.assertRaises(ConflictError):
            restore_installation(home=self.fake_home, dry_run=False, force_reindex=False)

        # Modify recorded managed handler externally -> update refuses with ConflictError
        hooks_data["hooks"]["PreToolUse"][1]["hooks"][0]["command"] = "echo tampered"
        self.codex_hooks_path.write_text(json.dumps(hooks_data, indent=2), encoding="utf-8")
        with self.assertRaises(ConflictError):
            install_or_update(
                acc_root=REPO_ROOT,
                home=self.fake_home,
                targets={"codex"},
                python_exe=sys.executable,
                dry_run=False,
                mode="update",
            )

    def test_install_refuses_preexisting_unmanaged_skill_and_plugin_file(self) -> None:
        # Pre-existing unmanaged file inside same-name skill folder -> ConflictError
        existing_skill = self.fake_home / ".agents" / "skills" / "e-ai-session-handoff" / "SKILL.md"
        existing_skill.parent.mkdir(parents=True, exist_ok=True)
        existing_skill.write_text("# User custom skill\n", encoding="utf-8")

        with self.assertRaises(ConflictError):
            install_or_update(
                acc_root=REPO_ROOT,
                home=self.fake_home,
                targets={"codex"},
                python_exe=sys.executable,
                dry_run=False,
                mode="install",
            )
        self.assertEqual(existing_skill.read_text(encoding="utf-8"), "# User custom skill\n")

        # Pre-existing unmanaged AGY plugin.json -> ConflictError
        agy_plugin = self.fake_home / ".gemini" / "config" / "plugins" / "e-ai-accelerator" / "plugin.json"
        agy_plugin.parent.mkdir(parents=True, exist_ok=True)
        agy_plugin.write_text('{"name":"user-owned"}\n', encoding="utf-8")
        with self.assertRaises(ConflictError):
            install_or_update(
                acc_root=REPO_ROOT,
                home=self.fake_home,
                targets={"agy"},
                python_exe=sys.executable,
                dry_run=False,
                mode="install",
            )
        self.assertEqual(agy_plugin.read_text(encoding="utf-8"), '{"name":"user-owned"}\n')

    def test_restore_preserves_user_added_files_inside_plugin_and_skill_dirs(self) -> None:
        install_or_update(
            acc_root=REPO_ROOT,
            home=self.fake_home,
            targets={"agy", "codex"},
            python_exe=sys.executable,
            dry_run=False,
            mode="install",
        )
        user_skill_note = self.fake_home / ".agents" / "skills" / "e-ai-session-handoff" / "notes.md"
        user_plugin_note = self.fake_home / ".gemini" / "config" / "plugins" / "e-ai-accelerator" / "notes.md"
        user_skill_note.write_text("keep my skill notes\n", encoding="utf-8")
        user_plugin_note.write_text("keep my plugin notes\n", encoding="utf-8")

        res = restore_installation(home=self.fake_home, dry_run=False, force_reindex=False)
        self.assertTrue(res["restored"])
        self.assertTrue(user_skill_note.is_file())
        self.assertTrue(user_plugin_note.is_file())
        self.assertFalse((self.fake_home / ".agents" / "skills" / "e-ai-session-handoff" / "SKILL.md").exists())
        self.assertFalse((self.fake_home / ".gemini" / "config" / "plugins" / "e-ai-accelerator" / "plugin.json").exists())

    def test_update_and_restore_refuse_externally_modified_managed_skill(self) -> None:
        install_or_update(
            acc_root=REPO_ROOT,
            home=self.fake_home,
            targets={"codex"},
            python_exe=sys.executable,
            dry_run=False,
            mode="install",
        )
        managed_skill = self.fake_home / ".agents" / "skills" / "e-ai-session-handoff" / "SKILL.md"
        managed_skill.write_text("# User edited managed skill\n", encoding="utf-8")

        with self.assertRaises(ConflictError):
            install_or_update(
                acc_root=REPO_ROOT,
                home=self.fake_home,
                targets={"codex"},
                python_exe=sys.executable,
                dry_run=False,
                mode="update",
            )
        with self.assertRaises(ConflictError):
            restore_installation(home=self.fake_home, dry_run=False, force_reindex=False)
        self.assertEqual(managed_skill.read_text(encoding="utf-8"), "# User edited managed skill\n")


if __name__ == "__main__":
    unittest.main()

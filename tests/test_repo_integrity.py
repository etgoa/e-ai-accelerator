"""Repository integrity tests: skills, AGENTS.md budgets, JSON schemas, and init_project."""

from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.init_project import init_project, resolve_within_root  # noqa: E402


class RepoIntegrityTests(unittest.TestCase):
    def test_skills_have_valid_unique_frontmatter_and_no_repo_duplicates(self) -> None:
        skills_root = REPO_ROOT / "skills"
        skill_dirs = [p for p in skills_root.iterdir() if p.is_dir()]
        self.assertGreaterEqual(len(skill_dirs), 6)

        seen_names: set[str] = set()
        for sdir in skill_dirs:
            self.assertTrue(sdir.name.startswith("e-ai-"), f"Expected e-ai- prefix on {sdir.name}")
            skill_md = sdir / "SKILL.md"
            self.assertTrue(skill_md.is_file(), f"Missing {skill_md}")
            text = skill_md.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("---\n"), f"{skill_md} missing YAML frontmatter")
            match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
            self.assertIsNotNone(match, f"{skill_md} invalid YAML frontmatter block")
            fm = match.group(1)
            name_m = re.search(r"^name:\s*([a-z0-9-]+)\s*$", fm, re.MULTILINE)
            self.assertIsNotNone(name_m, f"{skill_md} missing name field")
            self.assertEqual(name_m.group(1), sdir.name)
            self.assertNotIn(name_m.group(1), seen_names)
            seen_names.add(name_m.group(1))
            self.assertIn("description:", fm)

        # Ensure global skills are not duplicated into repo .agents/skills/
        self.assertFalse((REPO_ROOT / ".agents" / "skills").exists())

    def test_agents_md_and_templates_under_4kb_limit(self) -> None:
        candidates = [
            REPO_ROOT / "AGENTS.md",
            REPO_ROOT / "agy" / "plugin" / "rules" / "AGENTS.md.template",
            REPO_ROOT / "codex" / "AGENTS.md.template",
            REPO_ROOT / "templates" / "project" / "AGENTS.md.template",
        ]
        for path in candidates:
            size = path.stat().st_size
            self.assertLess(size, 4096, f"{path} exceeds 4 KB authoring limit ({size} bytes)")

    def test_static_json_files_parse_cleanly(self) -> None:
        for path in (
            REPO_ROOT / "guardrails" / "policy.json",
            REPO_ROOT / "agy" / "plugin" / "plugin.json",
            REPO_ROOT / "agy" / "plugin" / "hooks.json.template",
            REPO_ROOT / "codex" / "hooks.json.template",
        ):
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertIsInstance(data, dict)

    def test_agy_hooks_template_uses_narrowed_windows_friendly_scope(self) -> None:
        data = json.loads((REPO_ROOT / "agy" / "plugin" / "hooks.json.template").read_text(encoding="utf-8"))
        spec = data["e-ai-accelerator-guardrails"]
        self.assertIs(spec.get("enabled"), False)
        self.assertIn("SessionStart", spec)
        self.assertNotIn("Stop", spec)
        self.assertEqual(spec["PreToolUse"][0]["matcher"], "run_command|write_file|edit_file|mcp_.*")

    def test_init_project_merges_without_clobbering_and_rejects_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / "sample-app"
            proj.mkdir()
            (proj / "AGENTS.md").write_text("# Existing Project Rules\nnpm test\n", encoding="utf-8")
            (proj / "SESSION-CONTEXT.md").write_text("# Custom Handoff\nkeep me\n", encoding="utf-8")

            res = init_project(proj, accelerator_root=REPO_ROOT)
            self.assertEqual(res["handoff_action"], "preserved_existing")
            agents_text = (proj / "AGENTS.md").read_text(encoding="utf-8")
            self.assertIn("# Existing Project Rules", agents_text)
            self.assertIn("BEGIN E-AI-ACCELERATOR PROJECT MANAGED", agents_text)
            self.assertEqual((proj / "SESSION-CONTEXT.md").read_text(encoding="utf-8"), "# Custom Handoff\nkeep me\n")
            self.assertIn(".env", res["missing_gitignore"])

            with self.assertRaises(ValueError):
                resolve_within_root(proj, "../outside-escape")


if __name__ == "__main__":
    unittest.main()

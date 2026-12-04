from dataclasses import dataclass

ROLES = ("architect", "planner", "implementer", "test-lead", "reviewer", "release-approver")
ACTORS = ("agy", "codex", "copilot", "human")
PRESETS = {
    "agy-arch-codex-impl": ("agy", "agy", "codex", "codex", "agy", "human"),
    "codex-arch-agy-impl": ("codex", "codex", "agy", "agy", "codex", "human"),
    "tri-tool": ("agy", "agy", "codex", "copilot", "agy", "human"),
    "solo-agy": ("agy",) * 5 + ("human",),
    "solo-codex": ("codex",) * 5 + ("human",),
}


@dataclass(frozen=True)
class Attempt:
    task_id: int
    id: str
    fence: int


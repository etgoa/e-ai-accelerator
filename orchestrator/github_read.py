"""Increment 6A. Check synthetic REST evidence, never grant lifecycle clearance."""

from datetime import datetime
from typing import Callable

NAME = "synthetic-example/private-fixture"
REPO_ID = 101
NUMBER = 17
TOPIC = "topic"
BASE = "main"
HEAD = "a" * 40
TIP = "b" * 40
PREVIOUS = "c" * 40
MERGE = "d" * 40
ROOT = f"/repos/{NAME}"
SOURCE_REF = f"{ROOT}/git/ref/heads/{TOPIC}"
BASE_REF = f"{ROOT}/git/ref/heads/{BASE}"
COMMIT = f"{ROOT}/commits/{HEAD}"
PULL = f"{ROOT}/pulls/{NUMBER}"
COMPARE = f"{ROOT}/compare/{HEAD}...{TIP}"
ROUTES = (ROOT, SOURCE_REF, BASE_REF, COMMIT, PULL, COMPARE)


class Denied(Exception):
    """Safe diagnostic code only."""


def require(condition: bool, reason: str) -> None:
    if not condition:
        raise Denied(reason)


def repository(data: dict) -> None:
    require(isinstance(data, dict) and type(data.get("id")) is int
            and data["id"] == REPO_ID and data.get("full_name") == NAME
            and data.get("visibility") == "private" and data.get("private") is True
            and all(data.get(flag) is False for flag in ("archived", "disabled", "fork")),
            "repository_denied")


def reference(data: dict, name: str, sha: str) -> None:
    obj = data.get("object")
    require(data.get("ref") == "refs/heads/" + name and isinstance(obj, dict)
            and obj.get("type") == "commit" and obj.get("sha") == sha, "reference_mismatch")


def pull(data: dict) -> None:
    require(type(data.get("number")) is int and data["number"] == NUMBER
            and data.get("merged") is True and data.get("state") == "closed", "pr_unverified")
    try:
        datetime.strptime(data.get("merged_at"), "%Y-%m-%dT%H:%M:%SZ")
    except (ValueError, TypeError):
        raise Denied("merge_time_invalid") from None
    require(data.get("merge_commit_sha") == MERGE, "merge_commit_mismatch")
    for side, name, sha in (("head", TOPIC, HEAD), ("base", BASE, PREVIOUS)):
        branch = data.get(side)
        require(isinstance(branch, dict) and branch.get("ref") == name and branch.get("sha") == sha,
                "pr_branch_mismatch")
        repository(branch.get("repo"))


def verify(get: Callable[[str], dict]) -> None:
    """Match only the fixture's exact repository, tips, commit and merged PR."""
    repository(get(ROOT))
    reference(get(SOURCE_REF), TOPIC, HEAD)
    reference(get(BASE_REF), BASE, TIP)
    require(get(COMMIT).get("sha") == HEAD, "commit_mismatch")
    pull(get(PULL))
    comparison = get(COMPARE)
    require(comparison.get("status") == "ahead" and type(comparison.get("behind_by")) is int
            and comparison["behind_by"] == 0 and type(comparison.get("ahead_by")) is int
            and comparison["ahead_by"] > 0, "history_diverged")
    for key in ("base_commit", "merge_base_commit"):
        item = comparison.get(key)
        require(isinstance(item, dict) and item.get("sha") == HEAD, "ancestry_unverified")
    # One complete synthetic comparison, never infer ancestry from a partial page.
    commits = comparison.get("commits")
    require(isinstance(commits, list) and len(commits) == 3
            and type(comparison.get("total_commits")) is int
            and comparison["total_commits"] == comparison["ahead_by"] == len(commits)
            and all(isinstance(c, dict) for c in commits)
            and [c.get("sha") for c in commits] == [PREVIOUS, MERGE, TIP], "incomplete_history")
    for record, expected in ((commits[1], [PREVIOUS, HEAD]), (commits[2], [MERGE])):
        parents = record.get("parents")
        require(isinstance(parents, list) and all(isinstance(p, dict) for p in parents)
                and [p.get("sha") for p in parents] == expected, "parent_mismatch")
    reference(get(SOURCE_REF), TOPIC, HEAD)
    reference(get(BASE_REF), BASE, TIP)
    repository(get(ROOT))

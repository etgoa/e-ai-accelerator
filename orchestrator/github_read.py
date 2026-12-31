"""Increment 6A. Check synthetic REST evidence, never grant lifecycle clearance."""

from dataclasses import dataclass
from datetime import datetime
import re
from typing import Callable
from urllib.parse import quote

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


INSTALLATION_REPOS = "/installation/repositories?per_page=2"
_OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
_REPO_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_REQUIRED_PERM_KEYS = frozenset({"pull", "push", "admin", "maintain", "triage"})
_FORBIDDEN_BRANCH_SUBSTRINGS = ("..", "@{", "\\", "?", "*", "[", "~", "^", ":", "#", "%", "//")


def parse_repo_name(full_name: str) -> tuple[str, str]:
    require(isinstance(full_name, str) and full_name.count("/") == 1, "invalid_target")
    owner, repo = full_name.split("/")
    require(
        _OWNER_RE.fullmatch(owner) is not None
        and _REPO_RE.fullmatch(repo) is not None
        and repo not in (".", "..")
        and not repo.endswith(".git"),
        "invalid_target",
    )
    return owner, repo


def require_sha(value: object, reason: str) -> str:
    require(isinstance(value, str) and _SHA_RE.fullmatch(value) is not None, reason)
    return value


def validate_branch(branch: object) -> str:
    require(
        isinstance(branch, str)
        and 0 < len(branch) <= 255
        and all(33 <= ord(c) <= 126 for c in branch)
        and not branch.startswith(("/", "."))
        and not branch.endswith(("/", "."))
        and not any(bad in branch for bad in _FORBIDDEN_BRANCH_SUBSTRINGS),
        "invalid_branch",
    )
    for segment in branch.split("/"):
        require(
            segment not in ("", ".", "..")
            and not segment.startswith(".")
            and not segment.endswith(".lock"),
            "invalid_branch",
        )
    return branch


def _encode_branch(branch: str) -> str:
    return "/".join(quote(segment, safe="") for segment in branch.split("/"))


@dataclass(frozen=True)
class TargetSpec:
    owner: str
    repo: str
    repo_id: int
    pr_number: int
    source_branch: str
    base_branch: str
    source_sha: str
    base_tip_sha: str

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.repo}"

    @property
    def repo_route(self) -> str:
        return f"/repos/{self.owner}/{self.repo}"

    @property
    def source_ref_route(self) -> str:
        return f"{self.repo_route}/git/ref/heads/{_encode_branch(self.source_branch)}"

    @property
    def base_ref_route(self) -> str:
        return f"{self.repo_route}/git/ref/heads/{_encode_branch(self.base_branch)}"

    @property
    def commit_route(self) -> str:
        return f"{self.repo_route}/commits/{self.source_sha}"

    @property
    def pull_route(self) -> str:
        return f"{self.repo_route}/pulls/{self.pr_number}"

    @property
    def compare_route(self) -> str:
        return f"{self.repo_route}/compare/{self.source_sha}...{self.base_tip_sha}"

    @property
    def allowed_routes(self) -> tuple[str, ...]:
        return (
            INSTALLATION_REPOS,
            self.repo_route,
            self.source_ref_route,
            self.base_ref_route,
            self.commit_route,
            self.pull_route,
            self.compare_route,
        )


def validate_target(
    repo: str,
    repo_id: int,
    pr_number: int,
    source_branch: str,
    base_branch: str,
    source_sha: str,
    base_tip_sha: str,
) -> TargetSpec:
    owner, name = parse_repo_name(repo)
    require(type(repo_id) is int and repo_id > 0, "invalid_target")
    require(type(pr_number) is int and pr_number > 0, "invalid_target")
    validate_branch(source_branch)
    validate_branch(base_branch)
    require(source_branch != base_branch, "invalid_branch")
    require_sha(source_sha, "invalid_sha")
    require_sha(base_tip_sha, "invalid_sha")
    require(source_sha != base_tip_sha, "unsupported_topology")
    return TargetSpec(
        owner=owner,
        repo=name,
        repo_id=repo_id,
        pr_number=pr_number,
        source_branch=source_branch,
        base_branch=base_branch,
        source_sha=source_sha,
        base_tip_sha=base_tip_sha,
    )


def check_repository(
    data: object,
    expected_name: str,
    expected_id: int,
) -> None:
    require(
        isinstance(data, dict)
        and type(data.get("id")) is int
        and data["id"] == expected_id
        and data.get("full_name") == expected_name
        and data.get("visibility") == "private"
        and data.get("private") is True
        and all(data.get(flag) is False for flag in ("archived", "disabled", "fork")),
        "repository_denied",
    )
def check_installation_scope(data: object, expected_name: str, expected_id: int) -> None:
    require(
        isinstance(data, dict)
        and data.get("repository_selection") == "selected"
        and type(data.get("total_count")) is int
        and data["total_count"] == 1
        and isinstance(data.get("repositories"), list)
        and len(data["repositories"]) == 1,
        "scope_not_single_repo",
    )
    check_repository(data["repositories"][0], expected_name, expected_id)


def check_pull_for_target(data: object, target: TargetSpec) -> tuple[str, str]:
    require(
        isinstance(data, dict)
        and type(data.get("number")) is int
        and data["number"] == target.pr_number
        and data.get("merged") is True
        and data.get("state") == "closed",
        "pr_unverified",
    )
    try:
        datetime.strptime(data.get("merged_at"), "%Y-%m-%dT%H:%M:%SZ")
    except (ValueError, TypeError):
        raise Denied("merge_time_invalid") from None
    merge_sha = require_sha(data.get("merge_commit_sha"), "merge_commit_mismatch")
    head = data.get("head")
    require(
        isinstance(head, dict)
        and head.get("ref") == target.source_branch
        and head.get("sha") == target.source_sha,
        "pr_branch_mismatch",
    )
    check_repository(head.get("repo"), target.full_name, target.repo_id)
    base = data.get("base")
    require(isinstance(base, dict) and base.get("ref") == target.base_branch, "pr_branch_mismatch")
    pr_base_sha = require_sha(base.get("sha"), "pr_branch_mismatch")
    require(pr_base_sha != target.source_sha, "pr_branch_mismatch")
    check_repository(base.get("repo"), target.full_name, target.repo_id)
    return pr_base_sha, merge_sha


def _parent_shas(record: dict) -> list[str]:
    parents = record.get("parents")
    require(isinstance(parents, list) and all(isinstance(p, dict) for p in parents), "parent_mismatch")
    return [require_sha(p.get("sha"), "parent_mismatch") for p in parents]


def check_comparison(
    comparison: object,
    *,
    head_sha: str,
    tip_sha: str,
    pr_base_sha: str,
    merge_sha: str,
) -> str:
    require(
        isinstance(comparison, dict)
        and comparison.get("status") == "ahead"
        and type(comparison.get("behind_by")) is int
        and comparison["behind_by"] == 0
        and type(comparison.get("ahead_by")) is int
        and comparison["ahead_by"] > 0,
        "history_diverged",
    )
    for key in ("base_commit", "merge_base_commit"):
        item = comparison.get(key)
        require(isinstance(item, dict) and item.get("sha") == head_sha, "ancestry_unverified")
    commits = comparison.get("commits")
    require(
        isinstance(commits, list)
        and all(isinstance(c, dict) for c in commits)
        and type(comparison.get("total_commits")) is int
        and comparison["total_commits"] == comparison["ahead_by"] == len(commits),
        "incomplete_history",
    )
    if merge_sha == tip_sha:
        require(
            len({pr_base_sha, head_sha, tip_sha}) == 3 and len(commits) == 1,
            "unsupported_topology",
        )
        require(commits[0].get("sha") == tip_sha, "incomplete_history")
        require(_parent_shas(commits[0]) == [pr_base_sha, head_sha], "parent_mismatch")
        return "merge_at_tip"
    require(
        len({pr_base_sha, head_sha, merge_sha, tip_sha}) == 4 and len(commits) == 3,
        "unsupported_topology",
    )
    require([c.get("sha") for c in commits] == [pr_base_sha, merge_sha, tip_sha], "incomplete_history")
    require(
        _parent_shas(commits[1]) == [pr_base_sha, head_sha]
        and _parent_shas(commits[2]) == [merge_sha],
        "parent_mismatch",
    )
    return "merge_plus_one"


def verify_target(target: TargetSpec, get: Callable[[str], dict]) -> dict:
    """Verify single-repository read-only scope, target PR, ancestry, and recheck against drift."""
    check_installation_scope(get(INSTALLATION_REPOS), target.full_name, target.repo_id)
    check_repository(get(target.repo_route), target.full_name, target.repo_id)
    reference(get(target.source_ref_route), target.source_branch, target.source_sha)
    reference(get(target.base_ref_route), target.base_branch, target.base_tip_sha)
    commit_doc = get(target.commit_route)
    require(isinstance(commit_doc, dict) and commit_doc.get("sha") == target.source_sha, "commit_mismatch")
    pr_base_sha, merge_sha = check_pull_for_target(get(target.pull_route), target)
    topology = check_comparison(
        get(target.compare_route),
        head_sha=target.source_sha,
        tip_sha=target.base_tip_sha,
        pr_base_sha=pr_base_sha,
        merge_sha=merge_sha,
    )
    reference(get(target.source_ref_route), target.source_branch, target.source_sha)
    reference(get(target.base_ref_route), target.base_branch, target.base_tip_sha)
    check_repository(get(target.repo_route), target.full_name, target.repo_id)
    check_installation_scope(get(INSTALLATION_REPOS), target.full_name, target.repo_id)
    return {
        "topology": topology,
        "pr_base_sha": pr_base_sha,
        "merge_commit_sha": merge_sha,
        "verified_reads": 11,
    }

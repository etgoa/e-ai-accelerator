"""Fixed api.github.com read-only transport, external auth, and local Git binding (6A.1)."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import threading
from typing import Callable

from . import github_read as api
from .github_qualification import LIMIT, binary, check_curl, environment, unique_object
from .github_read import Denied, require
from .handoff import Worktree, digest
from .lifecycle import _git, _read, local_worktree

BASE_URL = "https://api.github.com"
API_VERSION = "2022-11-28"
USER_AGENT = "e-ai-accelerator-6a1"
AUTH_ENV_KEY = "E_AI_GITHUB_READ_AUTH"
MAX_AUTH_BYTES = 4096
MAX_TOKEN_TTL_SECONDS = 3600
REQUIRED_PERMISSIONS = {"contents": "read", "metadata": "read", "pull_requests": "read"}
DISALLOWED_PROVIDERS = frozenset(
    {"gh", "gh-cli", "ambient", "env", "connector", "pat", "classic-pat", "oauth"}
)
_ENVELOPE_KEYS = frozenset(
    {"provider", "token", "token_type", "repository", "repository_id", "permissions", "expires_at"}
)
_PROVIDER_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")
_REMOTE_NAME_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_NEXT_LINK_RE = re.compile(rb'rel\s*=\s*"?next"?', re.I)
_REMOTE_PATTERNS = (
    re.compile(r"^https://github\.com/([^/@:?#]+)/([^/@:?#]+)$"),
    re.compile(r"^git@github\.com:([^/@:?#]+)/([^/@:?#]+)$"),
    re.compile(r"^ssh://git@github\.com/([^/@:?#]+)/([^/@:?#]+)$"),
)
WRITE_OUT = (
    "\n%{http_code}\n%{content_type}\n%{num_redirects}\n%header{x-oauth-scopes}\n%header{link}"
)


@dataclass(frozen=True)
class ExternalAuth:
    provider: str
    token: str
    expires_at: datetime

    def __repr__(self) -> str:
        return f"ExternalAuth(provider={self.provider!r}, expires_at={self.expires_at.isoformat()!r})"


@dataclass(frozen=True)
class LocalGitBinding:
    worktree: Worktree
    repo_key: str
    remote: str
    full_name: str
    source_branch: str
    base_branch: str
    source_sha: str
    base_tip_sha: str


def _parse_utc(value: object, reason: str) -> datetime:
    require(isinstance(value, str), reason)
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        raise Denied(reason) from None


def parse_auth_envelope(
    raw: bytes,
    *,
    expected_repo: str,
    expected_repo_id: int,
    now: datetime | None = None,
) -> ExternalAuth:
    """Validate a bounded external GitHub App installation token envelope."""
    require(isinstance(raw, (bytes, bytearray)) and 0 < len(raw) <= MAX_AUTH_BYTES, "auth_invalid")
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
    except (Denied, ValueError, RecursionError):
        raise Denied("auth_invalid") from None
    require(isinstance(data, dict) and set(data.keys()) == _ENVELOPE_KEYS, "auth_invalid")
    provider = data["provider"]
    require(
        isinstance(provider, str)
        and _PROVIDER_RE.fullmatch(provider) is not None
        and provider not in DISALLOWED_PROVIDERS,
        "auth_provider_denied",
    )
    require(data["token_type"] == "installation", "auth_token_type_denied")
    token = data["token"]
    require(
        isinstance(token, str) and 16 <= len(token) <= 512 and all(33 <= ord(c) <= 126 for c in token),
        "auth_token_invalid",
    )
    require(data["repository"] == expected_repo, "auth_scope_mismatch")
    require(
        type(data["repository_id"]) is int and data["repository_id"] == expected_repo_id,
        "auth_scope_mismatch",
    )
    perms = data["permissions"]
    require(isinstance(perms, dict) and perms == REQUIRED_PERMISSIONS, "auth_permissions_denied")
    expires = _parse_utc(data["expires_at"], "auth_expiry_invalid")
    current = now if now is not None else datetime.now(timezone.utc)
    require(expires > current, "auth_expired")
    require(expires <= current + timedelta(seconds=MAX_TOKEN_TTL_SECONDS), "auth_ttl_excessive")
    return ExternalAuth(provider=provider, token=token, expires_at=expires)


def read_auth_stdin(
    stream,
    *,
    expected_repo: str,
    expected_repo_id: int,
    now: datetime | None = None,
) -> ExternalAuth:
    """Read a non-TTY bounded auth envelope from stdin."""
    require(stream is not None and not getattr(stream, "isatty", lambda: False)(), "auth_stdin_required")
    source = stream.buffer if hasattr(stream, "buffer") else stream
    chunk = source.read(MAX_AUTH_BYTES + 1)
    if isinstance(chunk, str):
        try:
            raw = chunk.encode("utf-8")
        except UnicodeEncodeError:
            raise Denied("auth_invalid") from None
    else:
        raw = chunk
    require(isinstance(raw, (bytes, bytearray)) and len(raw) <= MAX_AUTH_BYTES, "auth_invalid")
    return parse_auth_envelope(
        bytes(raw), expected_repo=expected_repo, expected_repo_id=expected_repo_id, now=now
    )


def validate_api_route(route: str, allowed_routes: tuple[str, ...] | set[str]) -> str:
    """Allow only precomputed relative api.github.com routes without traversal or encoding tricks."""
    require(isinstance(route, str) and route in allowed_routes, "invalid_route")
    require(
        route.startswith("/")
        and not route.startswith("//")
        and all(33 <= ord(c) <= 126 for c in route)
        and not any(ch in route for ch in ("#", "@", "\\")),
        "invalid_route",
    )
    path, _, _ = route.partition("?")
    lowered = path.lower()
    segments = path.split("/")
    require(
        "//" not in path
        and not any(seg in (".", "..") for seg in segments)
        and not any(bad in lowered for bad in ("%2e", "%2f", "%5c")),
        "invalid_route",
    )
    return route


def build_curl_argv(route: str) -> list[str]:
    """Build fixed-host curl arguments enforcing TLS, GET, no redirects, and env-expanded auth."""
    return [
        binary("curl"),
        "-q",
        "--silent",
        "--proto",
        "=https",
        "--no-location",
        "--max-redirs",
        "0",
        "--noproxy",
        "*",
        "--retry",
        "0",
        "--request",
        "GET",
        "--max-filesize",
        str(LIMIT),
        "--max-time",
        "10",
        "--connect-timeout",
        "5",
        "--variable",
        "%" + AUTH_ENV_KEY,
        "--expand-header",
        f"Authorization: Bearer {{{{{AUTH_ENV_KEY}}}}}",
        "--header",
        "Accept: application/vnd.github+json",
        "--header",
        f"X-GitHub-Api-Version: {API_VERSION}",
        "--header",
        f"User-Agent: {USER_AGENT}",
        "--write-out",
        WRITE_OUT,
        "--url",
        BASE_URL + route,
    ]


def bounded_curl(
    argv: list[str],
    auth: ExternalAuth,
    cwd: Path,
    *,
    now: Callable[[], datetime] | None = None,
) -> bytes:
    """Run curl in an isolated child environment with bounded stdout and execution timeout."""
    require(isinstance(auth, ExternalAuth) and isinstance(auth.token, str) and bool(auth.token), "auth_invalid")
    current = now() if now is not None else datetime.now(timezone.utc)
    require(current < auth.expires_at, "auth_expired")
    env = environment()
    env[AUTH_ENV_KEY] = auth.token
    with subprocess.Popen(
        argv,
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as proc:
        timer = threading.Timer(15, proc.kill)
        timer.start()
        try:
            raw = proc.stdout.read(LIMIT + 4097)
            require(len(raw) <= LIMIT + 4096, "response_too_large")
            require(proc.wait(timeout=2) == 0, "transport_failed")
            return raw
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()
            timer.join()


def parse_curl_output(
    raw: bytes,
    *,
    forbid_next_page: bool = False,
    pagination_reason: str = "incomplete_pagination",
) -> dict:
    """Validate status, redirect count, content type, scopes, pagination, and JSON uniqueness."""
    parts = raw.rsplit(b"\n", 5)
    require(len(parts) == 6, "unexpected_transfer")
    body, code, content, redirects, oauth_scopes, link = parts
    require(redirects.strip() == b"0", "redirect_denied")
    code = code.strip()
    require(not code.startswith(b"3"), "redirect_denied")
    require(code == b"200", "http_denied")
    require(content.split(b";")[0].strip().lower() == b"application/json", "invalid_content_type")
    require(oauth_scopes.strip() == b"", "broad_token_scope")
    if forbid_next_page:
        require(_NEXT_LINK_RE.search(link) is None, pagination_reason)
    require(len(body) <= LIMIT, "response_too_large")
    try:
        result = json.loads(body.decode("utf-8"), object_pairs_hook=unique_object)
    except (Denied, ValueError, RecursionError):
        raise Denied("invalid_json") from None
    require(isinstance(result, dict), "invalid_json")
    return result


def api_get(
    route: str,
    allowed_routes: tuple[str, ...],
    auth: ExternalAuth,
    *,
    cwd: Path | None = None,
    now: Callable[[], datetime] | None = None,
) -> dict:
    """Perform one fixed-host HTTPS GET against api.github.com."""
    checked = validate_api_route(route, allowed_routes)
    argv = build_curl_argv(checked)
    raw = bounded_curl(argv, auth, cwd or Path(tempfile.gettempdir()), now=now)
    is_scope = checked == api.INSTALLATION_REPOS
    is_compare = "/compare/" in checked
    return parse_curl_output(
        raw,
        forbid_next_page=is_scope or is_compare,
        pagination_reason="scope_not_single_repo" if is_scope else "incomplete_history",
    )


def parse_github_remote(url: str) -> tuple[str, str]:
    """Parse canonical GitHub remote URLs into (owner, repo) without accepting other hosts."""
    require(isinstance(url, str) and bool(url) and url == url.strip(), "remote_mismatch")
    require("\n" not in url and "\r" not in url, "remote_mismatch")
    for pattern in _REMOTE_PATTERNS:
        match = pattern.match(url)
        if match is not None:
            owner, repo = match.group(1), match.group(2)
            if repo.endswith(".git"):
                repo = repo[:-4]
            try:
                return api.parse_repo_name(f"{owner}/{repo}")
            except Denied:
                raise Denied("remote_mismatch") from None
    raise Denied("remote_mismatch")


def _optional_commit(root: Path, ref: str) -> str | None:
    try:
        value = _git(root, "--no-replace-objects", "rev-parse", "--verify", "--quiet", ref + "^{commit}")
    except subprocess.CalledProcessError as exc:
        if exc.returncode == 1:
            return None
        raise
    return api.require_sha(value.decode("ascii").strip(), "local_graph_mismatch")


def bind_local_git(
    project: Path,
    *,
    expected_repo: str,
    source_branch: str,
    base_branch: str,
    remote: str = "origin",
) -> LocalGitBinding:
    """Bind the target repository name and branch tips to a clean, full local checkout."""
    expected_owner, expected_name = api.parse_repo_name(expected_repo)
    api.validate_branch(source_branch)
    api.validate_branch(base_branch)
    require(source_branch != base_branch, "invalid_branch")
    require(isinstance(remote, str) and _REMOTE_NAME_RE.fullmatch(remote) is not None, "remote_mismatch")
    try:
        w = local_worktree(project)
    except (ValueError, OSError, subprocess.SubprocessError):
        raise Denied("local_git_unavailable") from None
    _git(w.root, "check-ref-format", "refs/heads/" + source_branch)
    _git(w.root, "check-ref-format", "refs/heads/" + base_branch)
    require(_read(w.root, "rev-parse", "--is-shallow-repository") == "false", "shallow_repository")
    require(
        not (w.common / "info" / "grafts").exists() and _read(w.root, "for-each-ref", "refs/replace") == "",
        "unverified_history",
    )
    try:
        configured = _read(w.root, "config", "--get-all", f"remote.{remote}.url").splitlines()
        effective = _read(w.root, "remote", "get-url", "--all", remote).splitlines()
    except subprocess.CalledProcessError:
        raise Denied("remote_mismatch") from None
    require(len(configured) == 1 and len(effective) == 1, "remote_mismatch")
    require(
        parse_github_remote(configured[0]) == parse_github_remote(effective[0]) == (expected_owner, expected_name),
        "remote_mismatch",
    )
    local_base = _optional_commit(w.root, f"refs/heads/{base_branch}")
    remote_base = _optional_commit(w.root, f"refs/remotes/{remote}/{base_branch}")
    require(local_base is not None, "local_ref_missing")
    if remote_base is not None:
        require(remote_base == local_base, "local_ref_drift")
    local_source = _optional_commit(w.root, f"refs/heads/{source_branch}")
    remote_source = _optional_commit(w.root, f"refs/remotes/{remote}/{source_branch}")
    require(local_source is not None or remote_source is not None, "local_ref_missing")
    if local_source is not None and remote_source is not None:
        require(local_source == remote_source, "local_ref_drift")
    source_sha = local_source if local_source is not None else remote_source
    require(source_sha != local_base, "unsupported_topology")
    repo_key = digest(os.fsencode(os.path.normcase(str(w.common))))
    return LocalGitBinding(
        worktree=w,
        repo_key=repo_key,
        remote=remote,
        full_name=f"{expected_owner}/{expected_name}",
        source_branch=source_branch,
        base_branch=base_branch,
        source_sha=source_sha,
        base_tip_sha=local_base,
    )


def verify_local_graph(
    binding: LocalGitBinding,
    *,
    project: Path,
    topology: str,
    pr_base_sha: str,
    merge_commit_sha: str,
) -> None:
    """Confirm the local commit graph matches the verified remote merge topology without drift."""
    root = binding.worktree.root
    for sha in (pr_base_sha, merge_commit_sha, binding.source_sha, binding.base_tip_sha):
        require(_optional_commit(root, sha) == sha, "local_graph_mismatch")
    merge_bases = _read(
        root, "--no-replace-objects", "merge-base", "--all", binding.source_sha, binding.base_tip_sha
    ).splitlines()
    require(merge_bases == [binding.source_sha], "local_ancestry_mismatch")
    behind = _read(
        root, "--no-replace-objects", "rev-list", "--count", f"{binding.base_tip_sha}..{binding.source_sha}"
    )
    require(behind == "0", "local_history_diverged")
    lines = _read(
        root, "--no-replace-objects", "rev-list", "--parents", f"{binding.source_sha}..{binding.base_tip_sha}"
    ).splitlines()
    entries = [(parts[0], parts[1:]) for line in lines if (parts := line.split())]
    if topology == "merge_at_tip":
        require(
            merge_commit_sha == binding.base_tip_sha
            and entries == [(binding.base_tip_sha, [pr_base_sha, binding.source_sha])],
            "local_graph_mismatch",
        )
    elif topology == "merge_plus_one":
        by_sha = dict(entries)
        require(
            len(entries) == 3
            and set(by_sha) == {pr_base_sha, merge_commit_sha, binding.base_tip_sha}
            and by_sha[merge_commit_sha] == [pr_base_sha, binding.source_sha]
            and by_sha[binding.base_tip_sha] == [merge_commit_sha],
            "local_graph_mismatch",
        )
    else:
        raise Denied("unsupported_topology")
    current = bind_local_git(
        project,
        expected_repo=binding.full_name,
        source_branch=binding.source_branch,
        base_branch=binding.base_branch,
        remote=binding.remote,
    )
    require(current == binding, "local_drift")


def verify_live(
    project: Path,
    *,
    repo: str,
    repo_id: int,
    pr_number: int,
    source_branch: str,
    base_branch: str,
    remote: str = "origin",
    auth_stream=None,
    fetcher: Callable[[str], dict] | None = None,
    now: Callable[[], datetime] | None = None,
) -> dict:
    """Verify one merged private-repo PR over fixed api.github.com GET with local Git binding."""
    report = dict(
        scope="fixed_api_github_read",
        github_verified=False,
        authorized=False,
        lifecycle_clearance=False,
        bridge_enabled=False,
    )
    try:
        owner, name = api.parse_repo_name(repo)
        full_name = f"{owner}/{name}"
        require(type(repo_id) is int and repo_id > 0, "invalid_target")
        require(type(pr_number) is int and pr_number > 0, "invalid_target")
        api.validate_branch(source_branch)
        api.validate_branch(base_branch)
        require(source_branch != base_branch, "invalid_branch")
        require(isinstance(remote, str) and _REMOTE_NAME_RE.fullmatch(remote) is not None, "remote_mismatch")
        current_now = now() if now is not None else datetime.now(timezone.utc)
        auth = read_auth_stdin(
            auth_stream,
            expected_repo=full_name,
            expected_repo_id=repo_id,
            now=current_now,
        )
        binding = bind_local_git(
            project,
            expected_repo=full_name,
            source_branch=source_branch,
            base_branch=base_branch,
            remote=remote,
        )
        version = check_curl() if fetcher is None else "injected_offline"
        target = api.validate_target(
            binding.full_name,
            repo_id,
            pr_number,
            source_branch,
            base_branch,
            binding.source_sha,
            binding.base_tip_sha,
        )
        get_fn = (
            fetcher
            if fetcher is not None
            else (lambda route: api_get(route, target.allowed_routes, auth, now=now))
        )
        remote_result = api.verify_target(target, get_fn)
        verify_local_graph(
            binding,
            project=project,
            topology=remote_result["topology"],
            pr_base_sha=remote_result["pr_base_sha"],
            merge_commit_sha=remote_result["merge_commit_sha"],
        )
        return dict(
            report,
            status="verified_read_only",
            github_verified=True,
            curl=version,
            provider=auth.provider,
            repository_id=target.repo_id,
            pr_number=target.pr_number,
            topology=remote_result["topology"],
            verified_reads=remote_result["verified_reads"],
            local_git_bound=True,
            single_repo_read_only_verified=True,
        )
    except Denied as exc:
        return dict(report, status="blocked", reason=str(exc))
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError):
        return dict(report, status="blocked", reason="verification_failed")

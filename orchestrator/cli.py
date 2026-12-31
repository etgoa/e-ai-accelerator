"""Command line for worktree-scoped coordination."""

import argparse
import json
import os
import subprocess
import sqlite3
import sys
import time
from pathlib import Path

from .adapters.human import approve, bind, fulfill
from .handoff import Worktree, digest, git, locked, publish, reconcile, target
from .models import ACTORS, PRESETS, ROLES, Attempt
from .router import dispatch
from .store import Conflict, Store


def run(args, store, worktree):
    key = worktree.key
    if args.group == "telemetry":
        from .telemetry import command
        return command(args, store, worktree)
    if args.group == "session":
        row = store.db.execute("SELECT roster FROM sessions WHERE worktree=?", (key,)).fetchone()
        if args.action == "show":
            return json.loads(row["roster"]) if row else {}
        if args.action == "start":
            if row:
                raise Conflict("Session already exists")
            roster = dict(zip(ROLES, PRESETS[args.preset]))
        else:
            if not row:
                raise Conflict("Start a session first")
            if args.role == "release-approver" and args.actor != "human":
                raise Conflict("Release approver must be human")
            roster = json.loads(row["roster"])
            roster[args.role] = args.actor
        with store.write():
            latest = store.db.execute("SELECT roster FROM sessions WHERE worktree=?", (key,)).fetchone()
            if latest != row:
                raise Conflict("Roster changed concurrently")
            if (row and store.db.execute("PRAGMA user_version").fetchone()[0]
                    and store.db.execute("SELECT 1 FROM runs WHERE worktree=?", (key,)).fetchone()):
                if (store.db.execute("SELECT 1 FROM tasks WHERE worktree=? AND status NOT IN "
                                     "('queued','done')", (key,)).fetchone()
                        or store.db.execute("SELECT 1 FROM handoff_sync WHERE worktree=?", (key,)).fetchone()):
                    raise Conflict("Cannot reassign during tracked work or pending sync")
                store.db.execute("UPDATE runs SET roster=? WHERE worktree=? AND state='open'", (json.dumps(roster), key))
            store.db.execute(
                "INSERT INTO sessions VALUES (?,?) ON CONFLICT(worktree) "
                "DO UPDATE SET roster=excluded.roster", (key, json.dumps(roster)),
            )
            store.event(key, "session_" + args.action)
        return roster
    if args.group == "events":
        return [dict(row) for row in store.db.execute(
            "SELECT * FROM events WHERE worktree=? ORDER BY id", (key,)
        )]
    if args.group == "handoff":
        if args.action == "reconcile":
            return {"status": reconcile(store, worktree)}
        if args.action == "sync":
            return {"status": publish(store, worktree, Path(args.source).read_bytes(), args.expected_hash)}
        with locked(worktree):
            path = target(worktree)
            contents = path.read_bytes()
            archive = worktree.root / "docs" / "session-archive"
            from datetime import date

            archive /= date.today().strftime("%Y-%m")
            if not archive.resolve().is_relative_to(worktree.root):
                raise Conflict("Archive path escapes worktree")
            archive.mkdir(parents=True, exist_ok=True)
            copy = archive / (digest(contents) + ".md")
            if not copy.exists():
                with copy.open("xb") as file:
                    file.write(contents)
            return {"archive": str(copy)}
    if args.action == "add":
        return {"id": store.add(key, args.role, args.prompt)}
    if args.action == "list":
        return [dict(row) for row in store.db.execute(
            "SELECT * FROM tasks WHERE worktree=? ORDER BY id", (key,)
        )]
    if args.action == "dispatch":
        return dispatch(store, worktree, args.id, args.mode)
    if args.action == "claim":
        with locked(worktree):
            return vars(store.claim(key, args.id))
    if args.action == "retry-assist":
        with locked(worktree), store.write():
            result = store.db.execute(
                "UPDATE tasks SET status='queued',fence=fence+1 WHERE worktree=? AND id=? "
                "AND status='in_progress' AND expires <= ?", (key, args.id, time.time())
            )
            if result.rowcount != 1:
                raise Conflict("No expired manual assist claim")
            store.event(key, "assist_retry", args.id)
        return {"status": "queued"}
    if args.action == "complete":
        if args.reviewed:
            store.transition(key, args.id, "awaiting_review", "done")
            return {"status": "done"}
        attempt = Attempt(args.id, args.attempt, args.fence)
        if args.external_ref:
            binding = bind("external-git-ref", args.external_ref, args.expected_oid, human_only=True)
            store.finish(key, attempt, "awaiting_human", binding)
            return {"status": "awaiting_human", "binding": binding}
        store.finish(key, attempt, "awaiting_review")
        return {"status": "awaiting_review", "attempt": attempt.id}
    if args.action == "approve":
        approve(store, key, args.id, args.attempt, args.action_hash)
        return {"status": "approved_pending_execution"}
    if args.action == "confirm-human-action":
        def verify(binding):
            if binding["action"] != "external-git-ref" or not binding["destination"].startswith("refs/"):
                return False
            return git(worktree.root, "show-ref", "--verify", "--hash", binding["destination"]) == binding["expected"]
        return {"status": fulfill(store, key, args.id, args.action_hash, verify=verify)}
    if args.action == "execute-approved":
        raise Conflict("No approved-action executor is registered on this host")
    row = store.task(key, args.id)
    if row["status"] not in {"awaiting_review", "awaiting_human", "blocked"}:
        raise Conflict("Task is not eligible for rework")
    store.transition(key, args.id, row["status"], "queued")
    return {"status": "queued"}


def parser():
    root = argparse.ArgumentParser(description=__doc__)
    root.add_argument("--project", type=Path, default=Path.cwd())
    root.add_argument("--home", type=Path, default=Path.home())
    groups = root.add_subparsers(dest="group", required=True)
    github = groups.add_parser("github", help="local qualification and fixed-host read verification")
    github_actions = github.add_subparsers(dest="action", required=True)
    github_actions.add_parser("qualify")
    verify_cmd = github_actions.add_parser("verify", help="fixed api.github.com read-only PR check")
    verify_cmd.add_argument("--repo", required=True)
    verify_cmd.add_argument("--repo-id", type=int, required=True)
    verify_cmd.add_argument("--pr", type=int, required=True)
    verify_cmd.add_argument("--source", required=True)
    verify_cmd.add_argument("--base", required=True)
    verify_cmd.add_argument("--remote", default="origin")
    verify_cmd.add_argument(
        "--auth-stdin",
        action="store_true",
        required=True,
        help="read bounded external provider JSON envelope from stdin",
    )
    worktree = groups.add_parser("worktree", help="read-only temporary worktree evidence")
    reports = worktree.add_subparsers(dest="action", required=True)
    for name in ("identity", "eligibility"):
        check = reports.add_parser(name)
        check.add_argument("--target", type=Path, required=True)
        check.add_argument("--base", required=True, help="expected integration branch")
        if name == "eligibility":
            check.add_argument("--registration", required=True, help="previously recorded identity")
            check.add_argument("--confirm-stopped", action="store_true")
            check.add_argument("--no-pr", action="store_true")
            check.add_argument("--recheck", help="compare against a prior report")
    session = groups.add_parser("session").add_subparsers(dest="action", required=True)
    session.add_parser("start").add_argument("--preset", choices=PRESETS, default="agy-arch-codex-impl")
    session.add_parser("show")
    rescue = session.add_parser("rescue", help="copy only the handoff, never close")
    rescue.add_argument("--apply", action="store_true")
    rescue.add_argument("--confirm", help="exact rescue preview digest")
    close = session.add_parser("close", help="preview or confirm a local session closure")
    close.add_argument("--apply", action="store_true")
    close.add_argument("--confirm", help="exact preview digest")
    close.add_argument("--reconcile", action="store_true", help="resume only after prior owner stopped")
    close.add_argument("--confirm-stopped", action="store_true", help="all clients and prior owner stopped")
    close.add_argument("--no-pr", action="store_true", help="operator confirms no PR applies")
    session.add_parser("inspect", help="offline read-only snapshot")
    context = groups.add_parser("context", help="read-only project context bootstrap, snapshot, and reconciliation")
    context_actions = context.add_subparsers(dest="action", required=True)
    for name in ("bootstrap", "snapshot"):
        sub = context_actions.add_parser(name)
        sub.add_argument("--budget-bytes", type=int, default=8192)
        sub.add_argument(
            "--scope",
            choices=("architecture", "api", "data", "ui", "infra", "process", "product"),
            default=None,
        )
        sub.add_argument("--format", choices=("json", "markdown"), default="json")
    rec = context_actions.add_parser("reconcile")
    rec.add_argument("--expected-snapshot-hash", default=None)
    rec.add_argument("--budget-bytes", type=int, default=8192)
    rec.add_argument(
        "--scope",
        choices=("architecture", "api", "data", "ui", "infra", "process", "product"),
        default=None,
    )
    reassign = session.add_parser("reassign")
    reassign.add_argument("role", choices=ROLES)
    reassign.add_argument("actor", choices=ACTORS)
    tasks = groups.add_parser("task").add_subparsers(dest="action", required=True)
    add = tasks.add_parser("add")
    add.add_argument("role", choices=ROLES)
    add.add_argument("prompt")
    tasks.add_parser("list")
    for action in ("dispatch", "claim", "retry-assist", "complete", "approve", "reject",
                   "confirm-human-action", "execute-approved"):
        task = tasks.add_parser(action)
        task.add_argument("id", type=int)
        if action == "dispatch":
            task.add_argument("--mode", choices=("assist", "exec"), default="assist")
        if action == "complete":
            task.add_argument("--attempt")
            task.add_argument("--fence", type=int)
            task.add_argument("--reviewed", action="store_true")
            task.add_argument("--external-ref")
            task.add_argument("--expected-oid")
        if action == "approve":
            task.add_argument("--attempt", required=True)
        if action in {"approve", "confirm-human-action", "execute-approved"}:
            task.add_argument("--action-hash", required=True)
    handoff = groups.add_parser("handoff").add_subparsers(dest="action", required=True)
    sync = handoff.add_parser("sync")
    sync.add_argument("source")
    sync.add_argument("--expected-hash", required=True)
    handoff.add_parser("reconcile")
    handoff.add_parser("archive")
    groups.add_parser("events")
    telemetry = groups.add_parser("telemetry").add_subparsers(dest="action", required=True)
    enable = telemetry.add_parser("enable", help="adopt this roster and migrate the shared local database")
    enable.add_argument("--confirm-clients-stopped", action="store_true", required=True)
    enable.add_argument("--issue", type=int)
    enable.add_argument("--new-run", action="store_true")
    telemetry.add_parser("list")
    progress = telemetry.add_parser("progress")
    progress.add_argument("id", type=int)
    progress.add_argument("--actor", choices=ACTORS, required=True)
    progress.add_argument("--attempt", required=True)
    progress.add_argument("--fence", type=int, required=True)
    progress.add_argument("--key", required=True, help="stable UUID for retries")
    progress.add_argument("--tests", type=int, nargs=3, metavar=("PASSED","FAILED","SKIPPED"))
    from .github_bridge import SCENARIOS
    bridge = groups.add_parser("bridge", help="synthetic offline exercise only")
    actions = bridge.add_subparsers(dest="action", required=True)
    for name in ("preview", "simulate"):
        action = actions.add_parser(name)
        action.add_argument("--budget", type=int, default=0)
        if name == "simulate":
            action.add_argument("--scenario", choices=SCENARIOS, default="ok")
            action.add_argument("--simulate-approval", help="fixture preview fingerprint only")
    return root


def main(argv=None):
    command = parser()
    args = command.parse_args(argv)
    if args.group == "github":
        if args.action == "qualify":
            from .github_qualification import qualify
            evidence = qualify()
            print(json.dumps(evidence, indent=2))
            return 0 if evidence["status"] == "local_pass" else 3
        from .github_live import verify_live
        auth_stream = getattr(sys.stdin, "buffer", sys.stdin)
        evidence = verify_live(
            args.project,
            repo=args.repo,
            repo_id=args.repo_id,
            pr_number=args.pr,
            source_branch=args.source,
            base_branch=args.base,
            remote=args.remote,
            auth_stream=auth_stream,
        )
        print(json.dumps(evidence, indent=2))
        return 0 if evidence["status"] == "verified_read_only" else 3
    if args.group == "worktree":
        from .eligibility import report as assess
        evidence, code = assess(args)
        print(json.dumps(evidence, indent=2))
        return code
    if args.group == "bridge":
        from .github_bridge import command as simulate
        try:
            print(json.dumps(simulate(args), indent=2))
            return 0
        except ValueError:
            command.error("Invalid simulation or budget (0..100)")
    if args.group == "session" and args.action in ("close", "rescue"):
        from .closure import command as close
        report, code = close(args)
        print(json.dumps(report, indent=2))
        return code
    if args.group == "context":
        from .context_store import command as context_command

        payload, code = context_command(args)
        if isinstance(payload, str):
            print(payload)
        else:
            print(json.dumps(payload, indent=2, ensure_ascii=False))
        return code
    if args.group == "session" and args.action == "inspect":
        from .lifecycle import inspect_session

        report, code = inspect_session(args.project, args.home)
        print(json.dumps(report, indent=2))
        return code
    if args.group == "task" and args.action == "complete" and not args.reviewed:
        if not args.attempt or args.fence is None:
            command.error("task complete requires --attempt and --fence unless --reviewed is used")
    if getattr(args, "external_ref", None) and not args.expected_oid:
        command.error("--external-ref requires --expected-oid")
    try:
        worktree = Worktree.find(args.project)
        repo_key = digest(os.fsencode(os.path.normcase(str(worktree.common))))
        home = args.home
        if args.group == "telemetry":
            from .lifecycle import state_home
            home = state_home(home)
        from .lifecycle import check_home
        check_home(worktree, home)
        path = home / ".e-ai-accelerator" / "runtime" / repo_key / "orchestrator.db"
        if args.group == "telemetry":
            if (not path.is_file() or path.resolve() != path or path.stat().st_nlink != 1
                    or path.is_relative_to(worktree.root)
                    or any((parent / ".git").exists() for parent in path.parents)):
                raise Conflict("Use an existing private state home outside Git")
        store = Store(path)
        try:
            result = run(args, store, worktree)
        finally:
            store.db.close()
        print(json.dumps(result, indent=2))
        return 0
    except sqlite3.Error:
        print("Runtime database operation failed", file=sys.stderr)
        return 1
    except (Conflict, OSError, ValueError, subprocess.SubprocessError) as error:
        if args.group == "telemetry" and not isinstance(error, Conflict):
            print("Invalid local telemetry input or runtime", file=sys.stderr)
            return 1
        print(str(error), file=sys.stderr)
        return 1


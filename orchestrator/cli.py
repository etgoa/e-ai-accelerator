"""Command line for worktree-scoped coordination."""

import argparse
import json
import os
import subprocess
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
    session = groups.add_parser("session").add_subparsers(dest="action", required=True)
    session.add_parser("start").add_argument("--preset", choices=PRESETS, default="agy-arch-codex-impl")
    session.add_parser("show")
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
    return root


def main(argv=None):
    command = parser()
    args = command.parse_args(argv)
    if args.group == "task" and args.action == "complete" and not args.reviewed:
        if not args.attempt or args.fence is None:
            command.error("task complete requires --attempt and --fence unless --reviewed is used")
    if getattr(args, "external_ref", None) and not args.expected_oid:
        command.error("--external-ref requires --expected-oid")
    try:
        worktree = Worktree.find(args.project)
        repo_key = digest(os.fsencode(os.path.normcase(str(worktree.common))))
        store = Store(args.home / ".e-ai-accelerator" / "runtime" / repo_key / "orchestrator.db")
        try:
            result = run(args, store, worktree)
        finally:
            store.db.close()
        print(json.dumps(result, indent=2))
        return 0
    except (Conflict, OSError, ValueError, subprocess.SubprocessError) as error:
        print(str(error), file=sys.stderr)
        return 1


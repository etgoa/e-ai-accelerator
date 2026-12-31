"""Worktree identity and recoverable publication of a handoff revision."""

import hashlib
import os
import subprocess
import tempfile
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from .store import Conflict


def digest(data):
    return hashlib.sha256(data).hexdigest()


def git(path, *args):
    return subprocess.run(
        ["git", "-C", str(path), *args], check=True, capture_output=True,
        encoding="utf-8", timeout=15,
    ).stdout.strip()


@dataclass(frozen=True)
class Worktree:
    root: Path
    common: Path
    private: Path
    head: str

    @property
    def key(self):
        return digest(os.fsencode(os.path.normcase(str(self.private))) + b"\0"
                      + os.fsencode(os.path.normcase(str(self.root))))

    @classmethod
    def find(cls, path, *, reader=None):
        read = git if reader is None else reader
        root, common, private = (
            Path(line).resolve() for line in read(
                path, "rev-parse", "--path-format=absolute", "--show-toplevel",
                "--git-common-dir", "--git-dir",
            ).splitlines()
        )
        try:
            branch = read(root, "symbolic-ref", "-q", "--short", "HEAD")
        except subprocess.CalledProcessError as error:
            if error.returncode != 1:
                raise
            head = "detached:" + read(root, "rev-parse", "HEAD")
        else:
            try:
                read(root, "rev-parse", "--verify", "HEAD")
            except subprocess.CalledProcessError:
                head = "unborn:" + branch
            else:
                head = branch
        return cls(root, common, private, head)


@contextmanager
def locked(worktree):
    path = worktree.private / "e-ai-handoff.lock"
    if path.resolve() != path:
        raise Conflict("Unsafe handoff lock path")
    with path.open("a+b") as handle:
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise Conflict("worktree_busy") from error
        yield


def target(worktree):
    path = worktree.root / "SESSION-CONTEXT.md"
    if path.resolve() != path or Worktree.find(worktree.root) != worktree:
        raise Conflict("Handoff target or worktree identity changed")
    return path


def replace(path, payload, expected):
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".handoff-")
    temp = Path(name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        for retry in range(5):
            if path.resolve() != path or digest(path.read_bytes()) != expected:
                raise Conflict("Handoff changed during publication")
            try:
                os.replace(temp, path)
                return
            except OSError as error:
                if getattr(error, "winerror", None) not in {5, 32} or retry == 4:
                    raise
                time.sleep(0.05 * (retry + 1))
    finally:
        temp.unlink(missing_ok=True)


def reconcile_locked(store, worktree):
    path = target(worktree)
    row = store.db.execute(
        "SELECT * FROM handoff_sync WHERE worktree=?", (worktree.key,)
    ).fetchone()
    if row is None:
        return "clean"
    if row["status"] != "pending":
        return row["status"]
    owner = uuid.uuid4().hex
    fence = row["recovery_fence"] + 1
    with store.write():
        result = store.db.execute(
            "UPDATE handoff_sync SET recovery_fence=?,recovery_owner=? "
            "WHERE sync_id=? AND recovery_fence=? AND status='pending'",
            (fence, owner, row["sync_id"], row["recovery_fence"]),
        )
        if result.rowcount != 1:
            raise Conflict("Recovery claim changed")
    actual = digest(path.read_bytes())
    status = "conflict"
    if row["head"] == worktree.head and digest(row["payload"]) == row["new_hash"]:
        if actual == row["old_hash"]:
            replace(path, row["payload"], row["old_hash"])
            status = "published"
        elif actual == row["new_hash"]:
            status = "already_published"
    with store.write():
        condition = " WHERE sync_id=? AND recovery_fence=? AND recovery_owner=? AND status='pending'"
        statement = ("UPDATE handoff_sync SET status='conflict'" if status == "conflict"
                     else "DELETE FROM handoff_sync")
        if store.db.execute(statement + condition, (row["sync_id"], fence, owner)).rowcount != 1:
            raise Conflict("Recovery claim changed during publication")
        store.event(worktree.key, "handoff_" + status)
    return status


def reconcile(store, worktree):
    with locked(worktree):
        return reconcile_locked(store, worktree)


def publish(store, worktree, payload, expected):
    with locked(worktree):
        path = target(worktree)
        if digest(path.read_bytes()) != expected:
            raise Conflict("Handoff revision changed")
        with store.write():
            if store.db.execute(
                "SELECT 1 FROM handoff_sync WHERE worktree=?", (worktree.key,)
            ).fetchone():
                raise Conflict("Reconcile pending handoff first")
            store.db.execute(
                "INSERT INTO handoff_sync(worktree,sync_id,head,old_hash,new_hash,payload) "
                "VALUES(?,?,?,?,?,?)",
                (worktree.key, uuid.uuid4().hex, worktree.head, expected, digest(payload), payload),
            )
        return reconcile_locked(store, worktree)


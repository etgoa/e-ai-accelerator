"""Bindings and single-use fulfillment for reviewed actions."""

import hashlib
import json

from ..store import Conflict


def bind(action, destination, expected, *, human_only):
    payload = {"action": action, "destination": destination, "expected": expected,
               "human_only": human_only}
    payload["hash"] = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return payload


def approve(store, worktree, task_id, attempt_id, action_hash):
    with store.write():
        row = store.task(worktree, task_id)
        binding = json.loads(row["binding"] or "null")
        if (row["status"] != "awaiting_human" or row["attempt"] != attempt_id
                or binding is None or binding["hash"] != action_hash):
            raise Conflict("Approval does not match the pending action")
        store.db.execute("UPDATE tasks SET status='approved_pending_execution' WHERE id=?", (task_id,))
        store.event(worktree, "approved_pending_execution", task_id)


def fulfill(store, worktree, task_id, action_hash, *, verify, execute=None):
    """Consume one exact approval. Unknown or ambiguous external effects require review."""
    with store.write():
        row = store.task(worktree, task_id)
        binding = json.loads(row["binding"] or "null")
        if (row["status"] != "approved_pending_execution" or binding is None
                or binding["hash"] != action_hash):
            raise Conflict("No matching unconsumed approval")
        if execute is not None and (binding["human_only"] or binding["action"] != "local-migration"):
            raise Conflict("Action requires external human fulfillment")
        store.db.execute("UPDATE tasks SET status='verifying_execution' WHERE id=?", (task_id,))
        store.event(worktree, "approval_consumed", task_id)
    status = "blocked"
    try:
        if (execute is None or execute(binding) is True) and verify(binding) is True:
            status = "done"
    finally:
        store.transition(worktree, task_id, "verifying_execution", status)
    return status


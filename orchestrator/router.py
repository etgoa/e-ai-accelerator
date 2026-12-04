"""Choose assist unless a production-context dispatcher is qualified."""

from .store import Conflict


def dispatch(store, worktree, task_id, mode):
    row = store.task(worktree.key, task_id)
    context = store.db.execute(
        "SELECT roster FROM sessions WHERE worktree=?", (worktree.key,)
    ).fetchone()
    if context is None:
        raise Conflict("Start a session and assign roles first")
    if mode == "exec":
        return {
            "mode": "assist", "requested_mode": "exec",
            "reason": "No managed adapter has passed production-context qualification.",
            "task": dict(row),
        }
    return {"mode": "assist", "task": dict(row), "roster": context["roster"]}


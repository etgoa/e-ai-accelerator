"""Closed local event contract. Never serialize task prompts or action bindings."""

import hashlib
import json
import re
import sqlite3
import time
import uuid
from datetime import datetime, timezone

from .models import ACTORS, ROLES
from .store import Conflict
from .telemetry_db import roster_for, version

STATUS = {
    "session.started": "open", "session.progress": "in_progress",
    "task.completed": "done", "handoff.requested": "awaiting_review",
    "review.completed": "review_complete", "session.blocked": "blocked",
    "human.approval_required": "awaiting_human", "session.completed": "done",
    "session.archived": "archived",
}
ACTIONS = {"handoff.requested": "review", "human.approval_required": "await_human",
           "session.blocked": "investigate"}
BLOCKERS = ("task_blocked", "handoff_conflict")
COUNTS = ("passed", "failed", "skipped")


def contract() -> dict:
    """Return the portable JSON Schema. The producer also enforces the byte limit."""
    uid = {"type": "string", "format": "uuid",
           "pattern": "^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"}
    positive = {"type": "integer", "minimum": 1, "maximum": 2**63 - 1}
    props = {
        "schema_version": {"const": 1}, "event_id": uid, "session_id": uid, "repository": uid,
        "timestamp": {"type": "string", "format": "date-time",
                      "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$"},
        "seq": positive, "type": {"enum": list(STATUS)}, "actor": {"enum": list(ACTORS)},
        "role": {"enum": list(ROLES)}, "status": {"enum": sorted(set(STATUS.values()) | {"changes_requested"})},
    }
    required = list(props)
    props.update(
        issue_id=positive, commit_sha={"type": "string", "pattern": "^[0-9a-f]{40}([0-9a-f]{24})?$"},
        review_verdict={"enum": ["approved", "changes_requested"]},
        test_summary={"type": "object", "additionalProperties": False, "required": list(COUNTS),
                      "properties": {k: {"type": "integer", "minimum": 0, "maximum": 2**31-1} for k in COUNTS}},
        blockers={"type": "array", "minItems": 1, "maxItems": 8, "uniqueItems": True,
                  "items": {"enum": list(BLOCKERS)}}, next_action={"enum": list(ACTIONS.values())})
    cases = []
    for kind, status in STATUS.items():
        fields = {"type": {"const": kind}, "status": {"const": status}}
        extra = []
        if kind in ACTIONS:
            fields["next_action"] = {"const": ACTIONS[kind]}
            extra.append("next_action")
        else:
            fields["next_action"] = False
        if kind == "session.blocked":
            extra.append("blockers")
        else:
            fields["blockers"] = False
        if kind == "review.completed":
            for verdict in ("approved", "changes_requested"):
                cases.append({"properties": {**fields, "review_verdict": {"const": verdict},
                              "status": {"const": status if verdict == "approved" else verdict}},
                              "required": ["review_verdict"]})
        else:
            fields["review_verdict"] = False
            cases.append({"properties": fields, "required": extra})
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", "type": "object",
            "additionalProperties": False, "properties": props, "required": required, "oneOf": cases}


SCHEMA = contract()


def validate(event: dict) -> str:
    """Check the v1 allowlist without loading a network schema or external dependency."""
    def check(rule, value):
        if rule is False:
            return False
        if "const" in rule:
            return type(value) is type(rule["const"]) and value == rule["const"]
        if "enum" in rule:
            return value in rule["enum"]
        if rule["type"] == "string":
            return isinstance(value, str) and re.fullmatch(rule["pattern"], value)
        if rule["type"] == "integer":
            return type(value) is int and rule["minimum"] <= value <= rule["maximum"]
        if rule["type"] == "array":
            return (isinstance(value, list) and 1 <= len(value) <= 8
                    and all(check(rule["items"], v) for v in value) and len(set(value)) == len(value))
        return (isinstance(value, dict) and set(rule["required"]) <= value.keys() <= rule["properties"].keys()
                and all(check(rule["properties"][k], v) for k, v in value.items()))

    raw = json.dumps(event, sort_keys=True, separators=(",", ":"), allow_nan=False)
    if len(raw.encode()) > 4096 or not check(SCHEMA, event):
        raise ValueError("Invalid event")
    datetime.strptime(event["timestamp"], "%Y-%m-%dT%H:%M:%SZ")
    for case in SCHEMA["oneOf"]:
        if (set(case["required"]) <= event.keys()
                and all(k not in event or check(rule, event[k]) for k, rule in case["properties"].items())):
            return raw
    raise ValueError("Invalid event state")


def append(db: sqlite3.Connection, run, key: str, kind: str, role: str, actor: str,
           sha: str | None = None, **details) -> str:
    if not db.in_transaction:
        raise Conflict("Invalid telemetry transition")
    if kind in ("session.completed", "session.archived") and not (
            run["state"] == "closing" and role == "release-approver" and actor == "human"
            and db.execute("SELECT 1 FROM receipts WHERE run_id=? AND generation=?",
                           (run["id"], run["generation"])).fetchone()):
        raise Conflict("Invalid telemetry transition")
    seq = db.execute("SELECT coalesce(max(seq),0)+1 FROM facts WHERE run_id=?", (run["id"],)).fetchone()[0]
    event = dict(schema_version=1, event_id=str(uuid.uuid4()), session_id=run["id"],
                 repository=run["repository"], seq=seq, type=kind, actor=actor, role=role,
                 timestamp=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                 status=STATUS[kind], **details)
    if run["issue_id"]:
        event["issue_id"] = run["issue_id"]
    if sha:
        event["commit_sha"] = sha
    if kind in ACTIONS:
        event["next_action"] = ACTIONS[kind]
    if details.get("review_verdict") == "changes_requested":
        event["status"] = "changes_requested"
    raw = validate(event)
    db.execute("INSERT INTO facts VALUES(?,?,?,?,?)", (event["event_id"], run["id"], seq, key, raw))
    return event["event_id"]


def record(store, key: str, action: str, task: int | None, legacy_id: int) -> None:
    db = store.db
    run = db.execute("SELECT * FROM runs WHERE worktree=? ORDER BY rowid DESC LIMIT 1", (key,)).fetchone()
    if not run or task is None:
        return
    roster = roster_for(db, key)
    row = store.task(key, task)
    role = row["role"]
    identity = f"legacy:{legacy_id}:{action}"
    identity += f":{task}:{row['attempt']}:{row['fence']}"
    if action in ("review_approved", "review_rejected"):
        append(db, run, identity, "review.completed", "reviewer", roster["reviewer"],
               review_verdict="approved" if action == "review_approved" else "changes_requested")
        return
    # The v1 protocol has no queue, approval-consumed or reassignment fact.
    # Leave those transitions in the existing audit log.
    kind = {"in_progress": "session.progress", "done": "task.completed",
            "awaiting_review": "handoff.requested", "awaiting_human": "human.approval_required",
            "blocked": "session.blocked"}.get(action)
    if kind:
        details = {"blockers": ["task_blocked"]} if kind == "session.blocked" else {}
        append(db, run, identity, kind, role, roster[role], **details)
    if row["attempt"] and action in ("in_progress", "assist_retry", "awaiting_review",
                                     "awaiting_human", "blocked"):
        db.execute("INSERT INTO participants VALUES(?,?,?,?,?) ON CONFLICT(run_id,instance) "
                   "DO UPDATE SET heartbeat=excluded.heartbeat, stopped_at=excluded.stopped_at",
                   (run["id"], roster[row["role"]], row["attempt"], time.time(),
                    None if row["status"] == "in_progress" else time.time()))


def quarantine(db, run_id: str, reason: str, key: str) -> None:
    fingerprint = hashlib.sha256(key.encode()).hexdigest()
    db.execute("INSERT INTO quarantine VALUES(?,?,?,?) ON CONFLICT DO NOTHING",
               (run_id, reason, time.time(), fingerprint))


def command(args, store, worktree) -> dict:
    from .telemetry_db import enable

    db = store.db
    if args.action == "enable":
        return enable(store, worktree, args.issue, args.new_run)
    with store.write():
        if not version(db):
            raise Conflict("Telemetry is not enabled")
        run = db.execute("SELECT * FROM runs WHERE worktree=? ORDER BY rowid DESC LIMIT 1", (worktree.key,)).fetchone()
        if not run:
            raise Conflict("Worktree has no telemetry session")
        if args.action == "list":
            events = []
            for row in db.execute("SELECT * FROM facts WHERE run_id=? ORDER BY seq", (run["id"],)):
                try:
                    if len(row["json"]) > 4096:
                        raise ValueError
                    event = json.loads(row["json"])
                    if (validate(event) != row["json"] or event["session_id"] != run["id"]
                            or event["repository"] != run["repository"] or event["event_id"] != row["event_id"]
                            or event["seq"] != row["seq"]):
                        raise ValueError
                    events.append(event)
                except (ValueError, TypeError, RecursionError):
                    quarantine(db, run["id"], "invalid_fact", str(row["seq"]))
            count = db.execute("SELECT count(*) FROM quarantine WHERE run_id=?", (run["id"],)).fetchone()[0]
            return {"events": events, "quarantine_count": count}
        if run["state"] != "open":
            raise Conflict("Session is not open")
        row = store.task(worktree.key, args.id)
        if (row["attempt"] != args.attempt or row["fence"] != args.fence
                or row["status"] != "in_progress" or row["expires"] <= time.time()
                or roster_for(db, worktree.key)[row["role"]] != args.actor):
            raise Conflict("Invalid actor or attempt")
        key = f"progress:{args.id}:{args.attempt}:{args.fence}:{uuid.UUID(args.key)}"
        if args.tests is not None and (len(args.tests) != 3 or any(
                type(n) is not int or not 0 <= n < 2**31 for n in args.tests)):
            raise Conflict("Invalid test counts")
        summary = dict(zip(COUNTS, args.tests)) if args.tests else None
        old = db.execute("SELECT * FROM facts WHERE run_id=? AND transition_key=?",
                         (run["id"], key)).fetchone()
        if old:
            try:
                event = json.loads(old["json"])
                if (validate(event) != old["json"] or event["session_id"] != run["id"]
                        or event["event_id"] != old["event_id"] or event["seq"] != old["seq"]
                        or event["repository"] != run["repository"] or event["type"] != "session.progress"):
                    raise ValueError
                if (event.get("test_summary") == summary and event["actor"] == args.actor
                        and event["role"] == row["role"]):
                    return {"event_id": event["event_id"]}
                quarantine(db, run["id"], "conflicting_replay", key)
            except (ValueError, TypeError, RecursionError):
                quarantine(db, run["id"], "invalid_fact", str(old["seq"]))
        else:
            details = {"test_summary": summary} if summary else {}
            event_id = append(db, run, key, "session.progress", row["role"], args.actor, **details)
            db.execute("UPDATE participants SET heartbeat=? WHERE run_id=? AND instance=?",
                       (time.time(), run["id"], args.attempt))
            return {"event_id": event_id}
    raise Conflict("Conflicting replay quarantined")

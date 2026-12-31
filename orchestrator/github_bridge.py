"""Offline GitHub Issue bridge exercise. No transport, credentials or project access."""

import hashlib
import json
from dataclasses import asdict, dataclass, replace
from threading import Lock

from .telemetry import ACTIONS, STATUS, validate

REPO = "00000000-0000-4000-8000-000000000001"
SESSION = "00000000-0000-4000-8000-000000000002"
AUTHOR = 501
REDIRECTS = ("redirect", "redirect-same-host", "redirect-cross-host")
SCENARIOS = ("ok", "duplicate", "spoof", "pagination", "public", "transfer", *REDIRECTS,
             "forbidden", "rate-limit", "offline", "server-error", "timeout", "crash",
             "unknown", "revoked", "expired", "visibility-change")


@dataclass(frozen=True)
class Target:
    host: str = "github.com"
    repository_id: int = 101
    name: str = "synthetic-example/private-fixture"
    issue: int = 7
    issue_id: int = 202
    issue_repository_id: int = 101
    visibility: str = "PRIVATE"
    open: bool = True
    pull_request: bool = False
    fork: bool = False


TARGET = Target()


@dataclass(frozen=True)
class Message:
    event_id: str
    body: str


@dataclass(frozen=True)
class Batch:
    messages: tuple[Message, ...]
    budget: int
    target: Target = TARGET
    expires: int = 600

    def fingerprint(self) -> str:
        data = json.dumps(asdict(self), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(b"offline-fixture-v1\0" + data.encode()).hexdigest()


def fixtures() -> list[dict]:
    """Deterministic v1 examples including reserved terminal events."""
    result = []
    kinds = ["session.started", "session.progress", "session.progress", "session.blocked",
             "human.approval_required", "handoff.requested", "review.completed",
             "task.completed", "session.completed", "session.archived"]
    for seq, kind in enumerate(kinds, 1):
        event = dict(schema_version=1, repository=REPO, session_id=SESSION, seq=seq,
                     event_id=f"10000000-0000-4000-8000-{seq:012d}", issue_id=TARGET.issue,
                     type=kind, timestamp=f"2026-01-01T12:{seq:02d}:00Z", status=STATUS[kind],
                     actor="codex", role="implementer")
        if kind in ACTIONS:
            event["next_action"] = ACTIONS[kind]
        if kind == "session.started":
            event.update(actor="human", role="release-approver")
        if kind == "review.completed":
            event.update(actor="agy", role="reviewer", review_verdict="approved")
        if kind == "session.progress":
            event["test_summary"] = dict(passed=12, failed=0, skipped=1)
        if kind == "session.blocked":
            event["blockers"] = ["task_blocked"]
        result.append(event)
    return result


def render(event: dict) -> Message:
    """Project only explicitly allowed v1 fields into a fixed comment."""
    validate(event)
    if (event["repository"] != REPO or event["session_id"] != SESSION
            or event.get("issue_id") != TARGET.issue):
        raise ValueError("Outside simulation")
    body = (f"<!-- event_id={event['event_id']} -->\n"
            f"{event['type']} | {event['timestamp']} | {event['role']} | {event['status']}")
    if "review_verdict" in event:
        body += " | verdict=" + event["review_verdict"]
    if "test_summary" in event:
        counts = event["test_summary"]
        body += f" | passed={counts['passed']} failed={counts['failed']} skipped={counts['skipped']}"
    return Message(event["event_id"], body)


def prepare(events: list[dict], budget: int) -> Batch:
    if type(budget) is not int or not 0 <= budget <= 100:
        raise ValueError("Budget must be 0..100")
    messages = []
    seen = {}
    previous = None
    seq = 0
    for event in events:
        message = render(event)
        if message.event_id in seen:
            if seen[message.event_id] != event:
                raise ValueError("Conflicting replay")
            continue
        if event["seq"] <= seq:
            raise ValueError("Invalid sequence")
        seq = event["seq"]
        seen[message.event_id] = event.copy()
        progress = (event["role"], event["actor"], event.get("test_summary"))
        if event["type"] == "session.progress":
            if previous == progress:
                messages.pop()
            previous = progress
        else:
            previous = None
        messages.append(message)
    return Batch(tuple(messages), budget)


@dataclass
class Entry:
    state: str = "pending"
    attempts: int = 0
    due: int = 0
    lease: int = 0
    fence: int = 0
    receipt: int | None = None


class Simulation:
    """Single-session synthetic outbox with a virtual clock and fenced workers."""

    def __init__(self, batch: Batch, approval: str | None, scenario: str):
        if scenario not in SCENARIOS or batch != prepare(fixtures(), batch.budget):
            raise ValueError("Only built-in fixtures are allowed")
        self.batch = batch
        self.approval = approval
        self.scenario = scenario
        self.now = 0
        self.posts = 0
        self.spent = 0
        self.lock = Lock()
        self.queue = {(m.event_id, TARGET.issue_id): Entry() for m in batch.messages}
        self.comments = []
        first = batch.messages[0]
        if scenario in ("duplicate", "spoof"):
            self.comments.append((1, AUTHOR if scenario == "duplicate" else 999, first.body))
        if scenario == "pagination":
            self.comments = [(n, 999, "untrusted") for n in range(1, 502)]

    def _preflight(self) -> tuple[int, Target]:
        if self.scenario in REDIRECTS:
            return (307 if self.scenario == "redirect-same-host" else 308), TARGET
        if self.scenario == "forbidden":
            return 403, TARGET
        if self.scenario == "public" or (self.scenario == "visibility-change" and self.spent):
            return 200, replace(TARGET, visibility="PUBLIC")
        if self.scenario == "transfer":
            return 200, replace(TARGET, issue_repository_id=404)
        return 200, TARGET

    def _eligible(self) -> str | None:
        if self.approval != self.batch.fingerprint():
            return "approval_required"
        if self.now >= self.batch.expires:
            return "expired"
        if self.scenario == "revoked" and self.spent:
            return "revoked"
        code, observed = self._preflight()
        if 300 <= code < 400:
            return "redirect_denied"
        if code != 200:
            return "forbidden"
        if observed != TARGET or self.batch.target != TARGET:
            return "destination_denied"
        if self.spent >= self.batch.budget:
            return "budget_exhausted"
        return None

    def _lookup(self, message: Message) -> tuple[str, int | None]:
        if len(self.comments) > 500:
            return "manual_review", None
        marker = message.body.splitlines()[0]
        matches = [(number, author, body) for number, author, body in self.comments if marker in body]
        if not matches:
            return "absent", None
        number, author, body = matches[0]
        if len(matches) != 1 or author != AUTHOR or body != message.body:
            return "manual_review", None
        return "reconciled", number

    def claim(self) -> tuple[Message, int] | None:
        with self.lock:
            for message in self.batch.messages:
                entry = self.queue[message.event_id, TARGET.issue_id]
                if entry.state in ("simulated", "reconciled"):
                    continue
                if entry.state == "leased" and self.now >= entry.lease:
                    entry.state = "uncertain"
                if entry.state == "uncertain":
                    state, entry.receipt = self._lookup(message)
                    entry.state = "manual_review" if state == "absent" else state
                    if entry.state == "reconciled":
                        continue
                if entry.state != "pending" or self.now < entry.due:
                    return None
                denial = self._eligible()
                if denial:
                    entry.state = denial
                    return None
                entry.fence += 1
                entry.lease = self.now + 15
                entry.state = "leased"
                return message, entry.fence
        return None

    def attempt(self, message: Message, fence: int) -> None:
        with self.lock:
            entry = self.queue[message.event_id, TARGET.issue_id]
            if (entry.state != "leased" or entry.fence != fence or self.now >= entry.lease
                    or message not in self.batch.messages):
                raise ValueError("Stale or invalid worker")
            denial = self._eligible()
            if denial:
                entry.state = denial
                return
            state, receipt = self._lookup(message)
            if state != "absent":
                entry.state, entry.receipt = state, receipt
                return
            self.spent += 1
            entry.attempts += 1
            if self.scenario == "offline" or (self.spent == 1 and self.scenario in
                    ("rate-limit", "revoked", "visibility-change", "expired")):
                if entry.attempts >= 3:
                    entry.state = "exhausted"
                    return
                retry_after = {"rate-limit": 90, "expired": 601}.get(self.scenario, 0)
                jitter = int(message.event_id[-2:], 16) % 5 + 1
                entry.due = self.now + max(retry_after, (30, 120)[entry.attempts-1] + jitter)
                entry.state = "pending"
                return
            self.posts += 1
            if self.scenario in ("unknown", "server-error"):
                entry.state = "uncertain"
                return
            number = len(self.comments) + 1
            self.comments.append((number, AUTHOR, message.body))
            if self.scenario == "crash":
                return
            if self.scenario == "timeout":
                entry.state = "uncertain"
                return
            entry.state, entry.receipt = "simulated", number

    def exercise(self) -> dict:
        """Resolve retries in virtual time. Stop the batch at the first unresolved item."""
        while True:
            claim = self.claim()
            if claim is None:
                break
            self.attempt(*claim)
            entry = self.queue[claim[0].event_id, TARGET.issue_id]
            if entry.state == "pending":
                self.now = entry.due
            elif entry.state == "leased":
                self.now = entry.lease
        return dict(simulation_only=True, scenario=self.scenario, virtual_seconds=self.now,
                    attempts=self.spent, simulated_posts=self.posts,
                    receipts=[dict(event_id=key[0], **asdict(entry)) for key, entry in self.queue.items()])


def command(args) -> dict:
    batch = prepare(fixtures(), args.budget)
    if args.action == "preview":
        return dict(simulation_only=True, fingerprint=batch.fingerprint(), **asdict(batch))
    if args.action != "simulate":
        raise ValueError("Unknown simulation action")
    return Simulation(batch, args.simulate_approval, args.scenario).exercise()

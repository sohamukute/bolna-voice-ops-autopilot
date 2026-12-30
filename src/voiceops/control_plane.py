"""Deterministic control plane primitives:

1. BudgetGovernor — hard caps on agents, steps, tool calls, tokens, dollars, wall clock,
   and SHA-256 no-progress loop detection.
2. SingleWriterLock — SQLite fencing-token lease preventing parallel write conflicts.
3. CheckpointStore — durable step checkpoints supporting zero-re-spend resume.
4. PromptBuilder — enforces stable-to-volatile prefix order with automated cache lint.
5. MASTMonitor — logs canonical MAST taxonomy events caught/resolved by code.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from voiceops.config import BudgetLimits
from voiceops.contracts import MASTFailureMode, mast_category
from voiceops.models import MASTEvent, StepCheckpoint, WriterLease


class BudgetExceededError(RuntimeError):
    """Raised when a run exceeds any hard ceiling or stalls in a no-progress loop."""

    def __init__(self, reason: str, limit_name: str, observed: float | int, cap: float | int) -> None:
        super().__init__(f"Budget cap hit [{limit_name}]: observed={observed}, cap={cap} ({reason})")
        self.reason = reason
        self.limit_name = limit_name
        self.observed = observed
        self.cap = cap


class WriterLockConflict(RuntimeError):
    """Raised when a second writer attempts to mutate an artifact owned by another lease."""


class PromptPrefixViolation(ValueError):
    """Raised when volatile data (timestamps, UUIDs, run IDs) leaks into cacheable prompt prefix."""


def stable_sha256(payload: Any) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def record_mast_event(
    session: Session,
    run_id: str,
    step_key: str,
    agent_name: str,
    mode: MASTFailureMode,
    severity: str,
    detail: str,
    resolution: str,
    caught: bool = True,
) -> MASTEvent:
    code, label = mode.value.split(": ", 1)
    evt = MASTEvent(
        run_id=run_id,
        step_key=step_key,
        agent_name=agent_name,
        mode_code=code,
        mode_label=label,
        category=mast_category(mode),
        severity=severity,
        caught_by_control_plane=caught,
        detail=detail[:800],
        resolution=resolution[:500],
    )
    session.add(evt)
    session.flush()
    return evt


@dataclass
class BudgetGovernor:
    limits: BudgetLimits
    start_monotonic: float = field(default_factory=time.monotonic)
    agents_used: int = 0
    steps_used: int = 0
    tool_calls_used: int = 0
    tokens_used: int = 0
    dollars_used: float = 0.0
    _recent_fingerprints: deque[str] = field(default_factory=deque)

    def _check_wall_clock(self) -> None:
        elapsed = time.monotonic() - self.start_monotonic
        if elapsed > self.limits.wall_clock_seconds:
            raise BudgetExceededError(
                "Wall-clock timeout exceeded",
                "wall_clock_seconds",
                round(elapsed, 2),
                self.limits.wall_clock_seconds,
            )

    def record_agent_spawn(self) -> None:
        self._check_wall_clock()
        self.agents_used += 1
        if self.agents_used > self.limits.max_agents:
            raise BudgetExceededError(
                "Max agent spawns exceeded", "max_agents", self.agents_used, self.limits.max_agents
            )

    def record_step(self, agent_name: str, action: str, output_digest: Any) -> None:
        self._check_wall_clock()
        self.steps_used += 1
        if self.steps_used > self.limits.max_steps:
            raise BudgetExceededError(
                "Max steps exceeded", "max_steps", self.steps_used, self.limits.max_steps
            )
        fp = stable_sha256({"agent": agent_name, "action": action, "digest": output_digest})
        self._recent_fingerprints.append(fp)
        while len(self._recent_fingerprints) > self.limits.no_progress_window:
            self._recent_fingerprints.popleft()
        if (
            len(self._recent_fingerprints) == self.limits.no_progress_window
            and len(set(self._recent_fingerprints)) == 1
        ):
            raise BudgetExceededError(
                f"No-progress loop detected ({self.limits.no_progress_window} identical steps)",
                "no_progress_window",
                self.limits.no_progress_window,
                self.limits.no_progress_window,
            )

    def record_tool_calls(self, count: int = 1) -> None:
        self._check_wall_clock()
        self.tool_calls_used += count
        if self.tool_calls_used > self.limits.max_tool_calls:
            raise BudgetExceededError(
                "Max tool calls exceeded",
                "max_tool_calls",
                self.tool_calls_used,
                self.limits.max_tool_calls,
            )

    def check_token_headroom(self, estimated_next_tokens: int = 0) -> None:
        self._check_wall_clock()
        if self.tokens_used + estimated_next_tokens > self.limits.max_tokens:
            raise BudgetExceededError(
                "Token ceiling would be exceeded",
                "max_tokens",
                self.tokens_used + estimated_next_tokens,
                self.limits.max_tokens,
            )

    def record_usage(self, tokens: int, cost_usd: float) -> None:
        self._check_wall_clock()
        self.tokens_used += tokens
        self.dollars_used = round(self.dollars_used + cost_usd, 6)
        if self.tokens_used > self.limits.max_tokens:
            raise BudgetExceededError(
                "Max tokens exceeded", "max_tokens", self.tokens_used, self.limits.max_tokens
            )
        if self.dollars_used > self.limits.max_dollars:
            raise BudgetExceededError(
                "Max dollar budget exceeded", "max_dollars", self.dollars_used, self.limits.max_dollars
            )

    def snapshot(self) -> dict[str, Any]:
        return {
            "agents_used": self.agents_used,
            "max_agents": self.limits.max_agents,
            "steps_used": self.steps_used,
            "max_steps": self.limits.max_steps,
            "tool_calls_used": self.tool_calls_used,
            "max_tool_calls": self.limits.max_tool_calls,
            "tokens_used": self.tokens_used,
            "max_tokens": self.limits.max_tokens,
            "dollars_used": round(self.dollars_used, 6),
            "max_dollars": self.limits.max_dollars,
            "elapsed_ms": round((time.monotonic() - self.start_monotonic) * 1000.0, 2),
        }


class SingleWriterLock:
    """SQLite-backed fencing-token lease guaranteeing ONE writer per resource."""

    def __init__(self, session: Session, ttl_seconds: float = 30.0) -> None:
        self.session = session
        self.ttl_seconds = ttl_seconds

    def acquire(self, resource_key: str, run_id: str, agent_name: str) -> int:
        now = time.time()
        existing = self.session.get(WriterLease, resource_key)
        if existing is None:
            lease = WriterLease(
                resource_key=resource_key,
                owner_run_id=run_id,
                owner_agent=agent_name,
                fencing_token=1,
                expires_at_epoch=now + self.ttl_seconds,
            )
            self.session.add(lease)
            self.session.flush()
            return 1

        if existing.expires_at_epoch > now and (
            existing.owner_run_id != run_id or existing.owner_agent != agent_name
        ):
            raise WriterLockConflict(
                f"Resource '{resource_key}' locked by {existing.owner_agent} "
                f"(run={existing.owner_run_id}, fence={existing.fencing_token})"
            )

        existing.owner_run_id = run_id
        existing.owner_agent = agent_name
        existing.fencing_token += 1
        existing.expires_at_epoch = now + self.ttl_seconds
        self.session.flush()
        return existing.fencing_token

    def verify_fencing_token(self, resource_key: str, token: int) -> bool:
        existing = self.session.get(WriterLease, resource_key)
        return existing is not None and existing.fencing_token == token

    def release(self, resource_key: str, run_id: str, token: int) -> None:
        existing = self.session.get(WriterLease, resource_key)
        if existing and existing.owner_run_id == run_id and existing.fencing_token == token:
            existing.expires_at_epoch = 0.0
            self.session.flush()


class CheckpointStore:
    """Durable step checkpointing to resume runs without re-spending tokens."""

    def __init__(self, session: Session, run_id: str) -> None:
        self.session = session
        self.run_id = run_id

    def get_completed(self, step_key: str, input_hash: str | None = None) -> dict[str, Any] | None:
        stmt = select(StepCheckpoint).where(
            StepCheckpoint.run_id == self.run_id,
            StepCheckpoint.step_key == step_key,
            StepCheckpoint.status == "completed",
        )
        row = self.session.execute(stmt).scalar_one_or_none()
        if row is None:
            return None
        if input_hash is not None and row.input_hash != input_hash:
            return None
        return json.loads(row.output_json)

    def save(
        self,
        step_key: str,
        agent_name: str,
        status: str,
        input_hash: str,
        output_payload: dict[str, Any],
        attempts: int = 1,
    ) -> None:
        stmt = select(StepCheckpoint).where(
            StepCheckpoint.run_id == self.run_id,
            StepCheckpoint.step_key == step_key,
        )
        row = self.session.execute(stmt).scalar_one_or_none()
        serialized = json.dumps(output_payload, default=str)
        if row is None:
            row = StepCheckpoint(
                run_id=self.run_id,
                step_key=step_key,
                agent_name=agent_name,
                status=status,
                input_hash=input_hash,
                output_json=serialized,
                attempts=attempts,
            )
            self.session.add(row)
        else:
            row.status = status
            row.input_hash = input_hash
            row.output_json = serialized
            row.attempts = attempts
        # Durable commit per checkpoint so mid-run crashes never lose completed steps.
        self.session.commit()


_ISO_TS_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}")
_UUID_RE = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)
_RUN_ID_RE = re.compile(
    r"\brun_(?:[0-9a-f]{6,}|(?:drill|showcase|e2e|single|test)_[a-z0-9_-]+)\b"
)


@dataclass(frozen=True)
class BuiltPrompt:
    stable_prefix: str
    append_history: str
    volatile_tail: str
    prefix_hash: str
    full_text: str


class PromptBuilder:
    """Enforces stable-to-volatile ordering for KV prompt caching.

    Order: [1] system rules -> [2] sorted tool schemas -> [3] canonical examples
           -> [4] append-only history -> [5] current volatile task LAST.
    """

    def __init__(
        self,
        system_rules: str,
        tool_schemas: dict[str, dict[str, Any]],
        canonical_examples: list[dict[str, Any]],
    ) -> None:
        self.system_rules = system_rules.strip()
        # Sort tool names and JSON keys deterministically so prefix hash never churns.
        sorted_tools = [
            {"name": name, "schema": tool_schemas[name]} for name in sorted(tool_schemas.keys())
        ]
        self.tool_block = json.dumps(sorted_tools, sort_keys=True, separators=(",", ":"))
        self.examples_block = json.dumps(canonical_examples, sort_keys=True, separators=(",", ":"))
        self.stable_prefix = (
            f"[SYSTEM_RULES]\n{self.system_rules}\n\n"
            f"[TOOL_SCHEMAS]\n{self.tool_block}\n\n"
            f"[EXAMPLES]\n{self.examples_block}"
        )
        self.lint_prefix_stability(self.stable_prefix)
        self.prefix_hash = hashlib.sha256(self.stable_prefix.encode("utf-8")).hexdigest()[:16]

    @staticmethod
    def lint_prefix_stability(prefix: str) -> None:
        if _ISO_TS_RE.search(prefix):
            raise PromptPrefixViolation("ISO timestamp detected inside cacheable prompt prefix.")
        if _UUID_RE.search(prefix):
            raise PromptPrefixViolation("UUID detected inside cacheable prompt prefix.")
        if _RUN_ID_RE.search(prefix):
            raise PromptPrefixViolation("Volatile run_id detected inside cacheable prompt prefix.")

    def build(self, volatile_task: dict[str, Any], append_history: str = "") -> BuiltPrompt:
        hist_block = f"\n\n[HISTORY]\n{append_history.strip()}" if append_history.strip() else ""
        tail_json = json.dumps(volatile_task, sort_keys=True, separators=(",", ":"), default=str)
        tail_block = f"\n\n[CURRENT_TASK]\n{tail_json}"
        full = f"{self.stable_prefix}{hist_block}{tail_block}"
        return BuiltPrompt(
            stable_prefix=self.stable_prefix,
            append_history=append_history,
            volatile_tail=tail_json,
            prefix_hash=self.prefix_hash,
            full_text=full,
        )

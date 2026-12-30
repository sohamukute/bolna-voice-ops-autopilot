"""SQLAlchemy 2.0 ORM models for durable SQLite WAL storage."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    Float,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow_iso() -> str:
    return datetime.now(UTC).isoformat()


class Base(DeclarativeBase):
    pass


class CallTrace(Base):
    __tablename__ = "calls"

    call_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    split: Mapped[str] = mapped_column(String(16), index=True)  # detect | eval | canary
    campaign_id: Mapped[str] = mapped_column(String(64), index=True)
    customer_archetype: Mapped[str] = mapped_column(String(64))
    workflow_type: Mapped[str] = mapped_column(String(48))
    language: Mapped[str] = mapped_column(String(16))
    switched_to_language: Mapped[str | None] = mapped_column(String(16), nullable=True)
    asr_provider: Mapped[str] = mapped_column(String(48))
    llm_model: Mapped[str] = mapped_column(String(48))
    tts_provider: Mapped[str] = mapped_column(String(48))
    vad_ms: Mapped[float] = mapped_column(Float)
    asr_ms: Mapped[float] = mapped_column(Float)
    llm_ttft_ms: Mapped[float] = mapped_column(Float)
    tool_ms: Mapped[float] = mapped_column(Float)
    tts_ttfb_ms: Mapped[float] = mapped_column(Float)
    total_turn_ms: Mapped[float] = mapped_column(Float)
    provider_error: Mapped[bool] = mapped_column(Boolean, default=False)
    error_code: Mapped[str | None] = mapped_column(String(48), nullable=True)
    repeat_requests: Mapped[int] = mapped_column(Integer, default=0)
    barge_in_false_cuts: Mapped[int] = mapped_column(Integer, default=0)
    short_reply_missed: Mapped[bool] = mapped_column(Boolean, default=False)
    silence_dropoff: Mapped[bool] = mapped_column(Boolean, default=False)
    extraction_expected_json: Mapped[str] = mapped_column(Text)
    extraction_actual_json: Mapped[str] = mapped_column(Text)
    extraction_mismatch: Mapped[bool] = mapped_column(Boolean, default=False)
    vague_promise_booked: Mapped[bool] = mapped_column(Boolean, default=False)
    language_switch_failed: Mapped[bool] = mapped_column(Boolean, default=False)
    outcome: Mapped[str] = mapped_column(String(32))
    cost_usd: Mapped[float] = mapped_column(Float)
    transcript_json: Mapped[str] = mapped_column(Text)
    ground_truth_failure: Mapped[str] = mapped_column(String(48), index=True)
    created_at: Mapped[str] = mapped_column(String(40), index=True)


class WorkflowConfigVersion(Base):
    __tablename__ = "workflow_configs"
    __table_args__ = (UniqueConstraint("campaign_id", "version", name="uq_campaign_version"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    campaign_id: Mapped[str] = mapped_column(String(64), index=True)
    version: Mapped[str] = mapped_column(String(24))
    status: Mapped[str] = mapped_column(String(24))  # published | draft | canary | rolled_back
    config_json: Mapped[str] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[str] = mapped_column(String(40), default=utcnow_iso)


class AutopilotRun(Base):
    __tablename__ = "runs"

    run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    mode: Mapped[str] = mapped_column(String(32))  # multi_agent | single_agent_baseline
    provider_mode: Mapped[str] = mapped_column(String(32))  # mock | gemini | openai | anthropic
    status: Mapped[str] = mapped_column(String(32))  # running | paused | completed | escalated | halted_budget | failed
    inject_fault: Mapped[str | None] = mapped_column(String(64), nullable=True)
    total_agents: Mapped[int] = mapped_column(Integer, default=0)
    total_steps: Mapped[int] = mapped_column(Integer, default=0)
    total_tool_calls: Mapped[int] = mapped_column(Integer, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    wall_clock_ms: Mapped[float] = mapped_column(Float, default=0.0)
    summary_json: Mapped[str] = mapped_column(Text, default="{}")
    started_at: Mapped[str] = mapped_column(String(40), default=utcnow_iso)
    finished_at: Mapped[str | None] = mapped_column(String(40), nullable=True)


class StepCheckpoint(Base):
    __tablename__ = "step_checkpoints"
    __table_args__ = (UniqueConstraint("run_id", "step_key", name="uq_run_step"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(64), index=True)
    step_key: Mapped[str] = mapped_column(String(128))
    agent_name: Mapped[str] = mapped_column(String(48))
    status: Mapped[str] = mapped_column(String(24))  # completed | failed | skipped
    input_hash: Mapped[str] = mapped_column(String(64))
    output_json: Mapped[str] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[str] = mapped_column(String(40), default=utcnow_iso)


class WriterLease(Base):
    __tablename__ = "writer_leases"

    resource_key: Mapped[str] = mapped_column(String(128), primary_key=True)
    owner_run_id: Mapped[str] = mapped_column(String(64))
    owner_agent: Mapped[str] = mapped_column(String(64))
    fencing_token: Mapped[int] = mapped_column(Integer, default=1)
    expires_at_epoch: Mapped[float] = mapped_column(Float)


class IncidentRecord(Base):
    __tablename__ = "incidents"

    incident_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), index=True)
    campaign_id: Mapped[str] = mapped_column(String(64), index=True)
    detector_rule: Mapped[str] = mapped_column(String(64))
    metric_name: Mapped[str] = mapped_column(String(64))
    baseline_value: Mapped[float] = mapped_column(Float)
    observed_value: Mapped[float] = mapped_column(Float)
    z_score: Mapped[float] = mapped_column(Float)
    sample_size: Mapped[int] = mapped_column(Integer)
    detection_time_ms: Mapped[float] = mapped_column(Float)
    is_false_alarm: Mapped[bool] = mapped_column(Boolean, default=False)
    ground_truth_failure: Mapped[str] = mapped_column(String(48))
    evidence_call_ids_json: Mapped[str] = mapped_column(Text)
    digest_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String(40), default=utcnow_iso)


class ClusterRecord(Base):
    __tablename__ = "clusters"

    cluster_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), index=True)
    incident_id: Mapped[str] = mapped_column(String(64), index=True)
    campaign_id: Mapped[str] = mapped_column(String(64), index=True)
    failure_type: Mapped[str] = mapped_column(String(48))
    severity: Mapped[str] = mapped_column(String(16))
    ambiguity_score: Mapped[float] = mapped_column(Float)
    needs_strong_rca: Mapped[bool] = mapped_column(Boolean)
    confidence: Mapped[float] = mapped_column(Float)
    payload_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String(40), default=utcnow_iso)


class RCARecord(Base):
    __tablename__ = "rca_reports"

    rca_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), index=True)
    cluster_id: Mapped[str] = mapped_column(String(64), index=True)
    campaign_id: Mapped[str] = mapped_column(String(64), index=True)
    failure_type: Mapped[str] = mapped_column(String(48))
    used_strong_model: Mapped[bool] = mapped_column(Boolean)
    confidence: Mapped[float] = mapped_column(Float)
    payload_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String(40), default=utcnow_iso)


class FixProposalRecord(Base):
    __tablename__ = "fix_proposals"

    proposal_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), index=True)
    cluster_id: Mapped[str] = mapped_column(String(64), index=True)
    campaign_id: Mapped[str] = mapped_column(String(64), index=True)
    base_version: Mapped[str] = mapped_column(String(24))
    draft_version: Mapped[str] = mapped_column(String(24))
    fencing_token: Mapped[int] = mapped_column(Integer)
    risk_tier: Mapped[str] = mapped_column(String(16))
    requires_human_approval: Mapped[bool] = mapped_column(Boolean)
    title: Mapped[str] = mapped_column(String(200))
    unified_diff: Mapped[str] = mapped_column(Text)
    payload_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String(40), default=utcnow_iso)


class EvalRecord(Base):
    __tablename__ = "eval_reports"

    eval_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), index=True)
    proposal_id: Mapped[str] = mapped_column(String(64), index=True)
    campaign_id: Mapped[str] = mapped_column(String(64), index=True)
    overall_passed: Mapped[bool] = mapped_column(Boolean)
    deterministic_passed: Mapped[bool] = mapped_column(Boolean)
    llm_judge_invoked: Mapped[bool] = mapped_column(Boolean)
    target_metric_delta_pct: Mapped[float] = mapped_column(Float)
    payload_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String(40), default=utcnow_iso)


class ReleaseRecord(Base):
    __tablename__ = "release_decisions"

    release_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(64), index=True)
    proposal_id: Mapped[str] = mapped_column(String(64), index=True)
    campaign_id: Mapped[str] = mapped_column(String(64), index=True)
    decision: Mapped[str] = mapped_column(String(32))
    risk_tier: Mapped[str] = mapped_column(String(16))
    requires_human_approval: Mapped[bool] = mapped_column(Boolean)
    rollback_executed: Mapped[bool] = mapped_column(Boolean, default=False)
    human_status: Mapped[str | None] = mapped_column(String(24), nullable=True)  # pending | approved | rejected
    payload_json: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[str] = mapped_column(String(40), default=utcnow_iso)


class TokenLedgerEntry(Base):
    __tablename__ = "token_ledger"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(64), index=True)
    step_key: Mapped[str] = mapped_column(String(128))
    agent_name: Mapped[str] = mapped_column(String(48), index=True)
    model: Mapped[str] = mapped_column(String(64))
    provider_mode: Mapped[str] = mapped_column(String(32))
    prompt_version: Mapped[str] = mapped_column(String(32))
    prefix_hash: Mapped[str] = mapped_column(String(24))
    input_tokens: Mapped[int] = mapped_column(Integer)
    cached_input_tokens: Mapped[int] = mapped_column(Integer)
    cache_write_tokens: Mapped[int] = mapped_column(Integer)
    output_tokens: Mapped[int] = mapped_column(Integer)
    reasoning_tokens: Mapped[int] = mapped_column(Integer, default=0)
    tool_calls: Mapped[int] = mapped_column(Integer, default=0)
    retries: Mapped[int] = mapped_column(Integer, default=0)
    latency_ms: Mapped[float] = mapped_column(Float, default=0.0)
    success: Mapped[bool] = mapped_column(Boolean, default=True)
    interventions: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    cost_label: Mapped[str] = mapped_column(String(24), default="ESTIMATED")
    created_at: Mapped[str] = mapped_column(String(40), default=utcnow_iso)


class MASTEvent(Base):
    __tablename__ = "mast_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(64), index=True)
    step_key: Mapped[str] = mapped_column(String(128))
    agent_name: Mapped[str] = mapped_column(String(48))
    mode_code: Mapped[str] = mapped_column(String(16), index=True)
    mode_label: Mapped[str] = mapped_column(String(128))
    category: Mapped[str] = mapped_column(String(32))
    severity: Mapped[str] = mapped_column(String(16))
    caught_by_control_plane: Mapped[bool] = mapped_column(Boolean, default=True)
    detail: Mapped[str] = mapped_column(Text)
    resolution: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String(40), default=utcnow_iso)


class InterventionRecord(Base):
    __tablename__ = "interventions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(64), index=True)
    release_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    campaign_id: Mapped[str] = mapped_column(String(64))
    actor: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(48))  # human_gate | override | budget_escalation | fault_review
    decision: Mapped[str] = mapped_column(String(32))  # pending | approved | rejected | escalated
    reason: Mapped[str] = mapped_column(Text)
    review_minutes_est: Mapped[float] = mapped_column(Float, default=4.0)
    created_at: Mapped[str] = mapped_column(String(40), default=utcnow_iso)


class BaselineComparison(Base):
    __tablename__ = "baseline_comparisons"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    multi_run_id: Mapped[str] = mapped_column(String(64), index=True)
    single_run_id: Mapped[str] = mapped_column(String(64))
    equal_token_budget: Mapped[int] = mapped_column(Integer)
    payload_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String(40), default=utcnow_iso)

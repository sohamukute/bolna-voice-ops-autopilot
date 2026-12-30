"""Strict Pydantic v2 typed contracts between agents and MAST failure taxonomy enums."""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class MASTFailureMode(StrEnum):
    """Canonical 14 failure modes from MAST (arXiv:2503.13657v2)."""

    FM_1_1 = "FM-1.1: Disobey task specification"
    FM_1_2 = "FM-1.2: Disobey role specification"
    FM_1_3 = "FM-1.3: Step repetition"
    FM_1_4 = "FM-1.4: Loss of conversation history"
    FM_1_5 = "FM-1.5: Unaware of termination conditions"
    FM_2_1 = "FM-2.1: Conversation reset"
    FM_2_2 = "FM-2.2: Fail to ask for clarification"
    FM_2_3 = "FM-2.3: Task derailment"
    FM_2_4 = "FM-2.4: Information withholding"
    FM_2_5 = "FM-2.5: Ignored other agent's input"
    FM_2_6 = "FM-2.6: Reasoning-action mismatch"
    FM_3_1 = "FM-3.1: Premature termination"
    FM_3_2 = "FM-3.2: No or incomplete verification"
    FM_3_3 = "FM-3.3: Incorrect verification"


def mast_category(mode: MASTFailureMode) -> str:
    code = mode.value.split(":")[0]
    if code.startswith("FM-1"):
        return "system_design"
    if code.startswith("FM-2"):
        return "inter_agent_misalignment"
    return "task_verification"


class FailureType(StrEnum):
    PROVIDER_DEGRADATION = "provider_degradation"
    HINGLISH_SHORT_REPLY_MISS = "hinglish_short_reply_miss"
    BARGE_IN_ENDPOINTING = "barge_in_endpointing"
    TOOL_LATENCY_SILENCE = "tool_latency_silence"
    WRONG_EXTRACTION = "wrong_extraction"
    VAGUE_PROMISE_COMMITMENT = "vague_promise_commitment"
    LANGUAGE_SWITCH_FAILURE = "language_switch_failure"
    UNCERTAIN_AMBIGUOUS = "uncertain_ambiguous"
    ADVERSARIAL_INJECTION = "adversarial_injection"
    CLEAN_CONTROL = "clean_control"


class RiskTier(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class GateDecision(StrEnum):
    AUTO_CANARY = "AUTO_CANARY"
    AWAITING_HUMAN = "AWAITING_HUMAN"
    ESCALATED_UNCERTAIN = "ESCALATED_UNCERTAIN"
    SUPPRESSED_NOISE = "SUPPRESSED_NOISE"
    REJECTED_EVAL_FAILED = "REJECTED_EVAL_FAILED"
    PROMOTED = "PROMOTED"
    ROLLED_BACK = "ROLLED_BACK"
    HUMAN_APPROVED_CANARY = "HUMAN_APPROVED_CANARY"
    HUMAN_REJECTED = "HUMAN_REJECTED"


class AgentContract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    agent_name: str
    role: str
    model_tier: Literal["deterministic", "small", "strong"]
    objective: str
    input_fields: list[str]
    output_schema_name: str
    allowed_tools: list[str]
    token_budget: int
    max_output_tokens: int
    stop_condition: str
    escalation_rule: str
    writer_permission: bool = False


class WorkflowConfig(BaseModel):
    """Versioned Bolna-style voice-agent configuration artifact (draft vs immutable published)."""

    model_config = ConfigDict(extra="forbid")

    campaign_id: str
    version: str
    status: Literal["published", "draft", "canary", "rolled_back"] = "published"
    primary_language: str = "hi-IN"
    asr_provider: str = "deepgram-nova2-hi"
    asr_fallback_provider: str = "sarvam-saaras-v2"
    asr_error_rate_circuit_breaker: float = 0.08
    asr_latency_circuit_breaker_ms: int = 900
    llm_model: str = "gpt-4o-mini"
    tts_provider: str = "cartesia-sonic-hi"
    endpointing_ms: int = 450
    barge_in_min_ms: int = 120
    barge_in_aec_guard: bool = False
    short_reply_allowlist: list[str] = Field(default_factory=list)
    short_reply_contextual_mode: bool = False
    tool_timeout_ms: int = 3500
    tool_filler_enabled: bool = False
    tool_filler_threshold_ms: int = 900
    tool_filler_phrase: str = "Ek second, main abhi check kar raha hoon."
    auto_language_detect: bool = False
    language_switch_mode: Literal["pinned", "dynamic_code_mix"] = "pinned"
    relative_date_parser_mode: Literal["naive", "hinglish_calendar_v2"] = "naive"
    indian_numeral_normalizer: bool = False
    vague_promise_guard_enabled: bool = False
    vague_promise_phrases: list[str] = Field(default_factory=list)
    system_prompt_snippet: str = (
        "You are a polite Bolna voice agent handling Indian enterprise workflows."
    )


class ClusterOutput(BaseModel):
    """Structured JSON returned by read-only Cluster Agent (small model, deduplicates shared faults)."""

    model_config = ConfigDict(extra="forbid")

    incident_id: str
    campaign_id: str
    merged_campaign_ids: list[str] = Field(default_factory=list)
    dedup_signature: str = ""
    failure_type: FailureType
    severity: Literal["low", "medium", "high", "critical"]
    ambiguity_score: float = Field(ge=0.0, le=1.0)
    needs_strong_rca: bool
    summary: str = Field(max_length=500)
    evidence_call_ids: list[str] = Field(min_length=1, max_length=12)
    observed_signals: dict[str, float | int | str]
    injection_flags: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    rejected_hypotheses: list[str] = Field(default_factory=list)
    escalation_reason: str | None = None


class RCAOutput(BaseModel):
    """Structured JSON returned by RCA Agent (strong model ONLY for ambiguous/overlapping/policy cases)."""

    model_config = ConfigDict(extra="forbid")

    cluster_id: str
    campaign_id: str
    failure_type: FailureType
    secondary_failure_type: FailureType | None = None
    root_cause: str = Field(max_length=700)
    config_keys_implicated: list[str] = Field(min_length=1, max_length=8)
    evidence_links: list[str] = Field(min_length=1, max_length=15)
    confidence: float = Field(ge=0.0, le=1.0)
    rejected_hypotheses: list[str] = Field(min_length=1, max_length=8)
    trade_off_warning: str = Field(max_length=400)
    recommended_action_type: Literal[
        "provider_routing_patch",
        "endpointing_patch",
        "prompt_and_allowlist_patch",
        "tool_filler_patch",
        "extraction_parser_patch",
        "policy_guard_patch",
        "language_switch_patch",
        "none_escalate",
    ]
    used_strong_model: bool
    escalation_needed: bool = False
    escalation_reason: str | None = None


class FixProposalOutput(BaseModel):
    """Single-writer Fix-Proposal output containing unified diff against immutable published config."""

    model_config = ConfigDict(extra="forbid")

    cluster_id: str
    campaign_id: str
    base_version: str
    draft_version: str
    title: str = Field(max_length=180)
    rationale: str = Field(max_length=700)
    config_patch: dict[str, Any]
    unified_diff: str
    risk_tier: RiskTier
    blast_radius: str = Field(max_length=300)
    requires_human_approval: bool
    human_gate_reason: str | None = None
    approve_consequence: str = ""
    reject_consequence: str = ""
    rollback_triggers: dict[str, float]
    confidence: float = Field(ge=0.0, le=1.0)
    rejected_alternatives: list[str] = Field(default_factory=list)


class EvalMetricsSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    n_calls: int
    repeat_request_rate: float
    extraction_accuracy: float
    p50_turn_ms: float
    p95_turn_ms: float
    silence_dropoff_rate: float
    provider_error_rate: float
    false_commitment_rate: float
    cost_per_successful_call_usd: float
    success_rate: float


class EvalOutput(BaseModel):
    """Clean-context independent verifier output (leak-free replay FIRST, semantic judge SECOND)."""

    model_config = ConfigDict(extra="forbid")

    proposal_id: str
    campaign_id: str
    clean_context_verified: bool = True
    deterministic_passed: bool
    deterministic_checks: list[dict[str, Any]]
    llm_judge_invoked: bool
    llm_judge_passed: bool | None = None
    llm_judge_note: str | None = None
    uncovered_hedges_found: list[str] = Field(default_factory=list)
    before: EvalMetricsSnapshot
    after: EvalMetricsSnapshot
    target_metric_name: str = ""
    target_metric_before: float = 0.0
    target_metric_after: float = 0.0
    target_metric_delta_pct: float
    clean_control_regression_pct: float
    latency_tradeoff_ms: float
    eval_sample_ci: dict[str, list[float]] = Field(default_factory=dict)
    latency_hist_before: list[dict[str, Any]] = Field(default_factory=list)
    latency_hist_after: list[dict[str, Any]] = Field(default_factory=list)
    overall_passed: bool
    blocking_issues: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)


class ReleaseDecisionOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    proposal_id: str
    campaign_id: str
    decision: GateDecision
    risk_tier: RiskTier
    canary_plan: list[dict[str, Any]]
    canary_series: list[dict[str, Any]] = Field(default_factory=list)
    canary_threshold_metric: str = ""
    canary_threshold_value: float = 0.0
    rollback_triggers: dict[str, float]
    rationale: str = Field(max_length=700)
    requires_human_approval: bool
    approve_consequence: str = ""
    reject_consequence: str = ""
    simulated_canary_outcome: str | None = None
    rollback_executed: bool = False
    rollback_reason: str | None = None


AGENT_CONTRACTS: dict[str, AgentContract] = {
    "detector": AgentContract(
        agent_name="detector",
        role="Deterministic Anomaly Detector",
        model_tier="deterministic",
        objective="Compute dynamic clean-cohort baselines, trailing-window drift, and PII/injection scan with zero LLM spend.",
        input_fields=["calls(split='detect')", "clean_cohort_reference"],
        output_schema_name="list[IncidentRecord]",
        allowed_tools=["sql_aggregate_calls", "scan_prompt_injection"],
        token_budget=0,
        max_output_tokens=0,
        stop_condition="All active campaigns scanned once (full window + trailing drift window).",
        escalation_rule="Emit anomaly incident when absolute threshold & z-score breach; audit against controls.",
        writer_permission=False,
    ),
    "cluster": AgentContract(
        agent_name="cluster",
        role="Read-Only Failure Cluster & Deduplication Agent",
        model_tier="small",
        objective="Classify incidents, deduplicate shared-provider outages across campaigns, and score ambiguity.",
        input_fields=["incident_summary", "sanitized_call_samples", "metric_deltas"],
        output_schema_name="ClusterOutput",
        allowed_tools=["read_incident_digest", "fetch_sanitized_samples"],
        token_budget=4_500,
        max_output_tokens=900,
        stop_condition="Valid ClusterOutput JSON emitted with dedup_signature & evidence call IDs.",
        escalation_rule="Set needs_strong_rca=true only for ambiguous, overlapping, or policy-sensitive cases.",
        writer_permission=False,
    ),
    "rca": AgentContract(
        agent_name="rca",
        role="Ambiguity-Gated RCA Agent",
        model_tier="strong",
        objective="Diagnose root cause (incl. secondary overlapping fault) with diagnostic rejected_hypotheses.",
        input_fields=["cluster_output", "published_config_json", "hop_latency_stats"],
        output_schema_name="RCAOutput",
        allowed_tools=["read_config_version", "read_call_hop_breakdown"],
        token_budget=8_500,
        max_output_tokens=1_400,
        stop_condition="Valid RCAOutput JSON with evidence_links and diagnostic rejected_hypotheses.",
        escalation_rule="If confidence < 0.65, flag escalation_needed=true -> ESCALATED_UNCERTAIN (no auto-fix).",
        writer_permission=False,
    ),
    "fix_proposal": AgentContract(
        agent_name="fix_proposal",
        role="Single-Writer Fix-Proposal Agent",
        model_tier="strong",
        objective="Acquire fencing-token lease and emit minimal unified diff producing draft config vN+1.",
        input_fields=["rca_output", "published_config_json", "risk_policy_rules"],
        output_schema_name="FixProposalOutput",
        allowed_tools=["acquire_writer_lease", "compute_unified_diff"],
        token_budget=9_500,
        max_output_tokens=1_800,
        stop_condition="One valid draft config diff committed under active fencing token.",
        escalation_rule="Route HIGH risk, policy/commitment, or vendor swaps to human approval with blast-radius copy.",
        writer_permission=True,
    ),
    "verifier": AgentContract(
        agent_name="verifier",
        role="Clean-Context Independent Verifier",
        model_tier="small",
        objective="Replay draft on held-out split with ZERO label leakage or RCA history; semantic judge checks subtle hedges.",
        input_fields=["draft_config_json", "published_config_json", "held_out_eval_digest"],
        output_schema_name="EvalOutput",
        allowed_tools=["run_leakfree_replay", "run_semantic_judge_borderline"],
        token_budget=5_500,
        max_output_tokens=1_100,
        stop_condition="Deterministic checks + conditional semantic judge finished with pass/fail + CIs.",
        escalation_rule="Block promotion on regression, <35% improvement, or uncovered semantic hedge.",
        writer_permission=False,
    ),
    "release": AgentContract(
        agent_name="release",
        role="Risk-Tiered Release & Canary Gate",
        model_tier="deterministic",
        objective="Enforce canary rollout monitoring with time-series thresholds, human gates, and auto-rollback.",
        input_fields=["fix_proposal", "eval_output", "canary_telemetry"],
        output_schema_name="ReleaseDecisionOutput",
        allowed_tools=["evaluate_risk_policy", "monitor_canary_window", "execute_rollback"],
        token_budget=0,
        max_output_tokens=0,
        stop_condition="Release decision & canary series persisted; immutable v1.0 preserved on rollback.",
        escalation_rule="Never auto-promote HIGH-risk, policy, vendor, or uncertain (conf < 0.65) changes.",
        writer_permission=True,
    ),
}

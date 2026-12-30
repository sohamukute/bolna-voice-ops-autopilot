"""Configuration, hard budget ceilings, model routing, and transparent pricing table."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class ModelPricing:
    """Reference per-1M-token USD pricing for transparent cost estimation.

    Labeled ESTIMATED in all reports when running in mock mode.
    Source note: approximate published API tiers (checked 2025/2026); actual invoices vary by region/commit.
    """

    model_id: str
    tier: str  # "small" | "strong"
    input_per_1m: float
    cached_input_per_1m: float
    cache_write_per_1m: float
    output_per_1m: float
    reasoning_per_1m: float


PRICING_TABLE: dict[str, ModelPricing] = {
    "gemini-2.5-flash-lite": ModelPricing(
        model_id="gemini-2.5-flash-lite",
        tier="small",
        input_per_1m=0.10,
        cached_input_per_1m=0.025,
        cache_write_per_1m=0.10,
        output_per_1m=0.40,
        reasoning_per_1m=0.40,
    ),
    "gemini-2.5-pro": ModelPricing(
        model_id="gemini-2.5-pro",
        tier="strong",
        input_per_1m=1.25,
        cached_input_per_1m=0.3125,
        cache_write_per_1m=1.25,
        output_per_1m=10.00,
        reasoning_per_1m=10.00,
    ),
    "gemini-3.5-flash-lite": ModelPricing(
        model_id="gemini-3.5-flash-lite",
        tier="small",
        input_per_1m=0.10,
        cached_input_per_1m=0.025,
        cache_write_per_1m=0.10,
        output_per_1m=0.40,
        reasoning_per_1m=0.40,
    ),
    "gemini-3-flash-preview": ModelPricing(
        model_id="gemini-3-flash-preview",
        tier="strong",
        input_per_1m=0.50,
        cached_input_per_1m=0.125,
        cache_write_per_1m=0.50,
        output_per_1m=3.00,
        reasoning_per_1m=3.00,
    ),
    "gpt-4o-mini": ModelPricing(
        model_id="gpt-4o-mini",
        tier="small",
        input_per_1m=0.15,
        cached_input_per_1m=0.075,
        cache_write_per_1m=0.15,
        output_per_1m=0.60,
        reasoning_per_1m=0.60,
    ),
    "gpt-4o": ModelPricing(
        model_id="gpt-4o",
        tier="strong",
        input_per_1m=2.50,
        cached_input_per_1m=1.25,
        cache_write_per_1m=2.50,
        output_per_1m=10.00,
        reasoning_per_1m=10.00,
    ),
    "claude-haiku-4-5": ModelPricing(
        model_id="claude-haiku-4-5",
        tier="small",
        input_per_1m=1.00,
        cached_input_per_1m=0.10,
        cache_write_per_1m=1.25,
        output_per_1m=5.00,
        reasoning_per_1m=5.00,
    ),
    "claude-sonnet-4-5": ModelPricing(
        model_id="claude-sonnet-4-5",
        tier="strong",
        input_per_1m=3.00,
        cached_input_per_1m=0.30,
        cache_write_per_1m=3.75,
        output_per_1m=15.00,
        reasoning_per_1m=15.00,
    ),
}

# Realistic provider KV cache minimum (OpenAI/Gemini implicit caching >= 1024 tokens).
CACHE_MIN_PREFIX_TOKENS = 1024


def compute_cost_usd(
    model_id: str,
    input_tokens: int,
    cached_input_tokens: int,
    cache_write_tokens: int,
    output_tokens: int,
    reasoning_tokens: int = 0,
) -> float:
    pricing = PRICING_TABLE.get(model_id, PRICING_TABLE["gemini-2.5-pro"])
    uncached_input = max(0, input_tokens - cached_input_tokens - cache_write_tokens)
    cost = (
        (uncached_input * pricing.input_per_1m)
        + (cached_input_tokens * pricing.cached_input_per_1m)
        + (cache_write_tokens * pricing.cache_write_per_1m)
        + (output_tokens * pricing.output_per_1m)
        + (reasoning_tokens * pricing.reasoning_per_1m)
    ) / 1_000_000.0
    return round(cost, 6)


def compute_uncached_cost_usd(model_id: str, input_tokens: int, output_tokens: int, reasoning_tokens: int = 0) -> float:
    return compute_cost_usd(model_id, input_tokens, 0, 0, output_tokens, reasoning_tokens)


@dataclass(frozen=True)
class BudgetLimits:
    max_agents: int = 64
    max_steps: int = 110
    max_tool_calls: int = 160
    max_tokens: int = 200_000
    max_dollars: float = 1.50
    wall_clock_seconds: float = 120.0
    no_progress_window: int = 3
    max_subagent_return_tokens: int = 1_600
    max_field_retries: int = 2


@dataclass(frozen=True)
class Settings:
    db_path: Path = field(default_factory=lambda: PROJECT_ROOT / "data" / "autopilot.db")
    artifacts_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "artifacts")
    llm_provider: str = "mock"
    small_model: str = "gemini-2.5-flash-lite"
    strong_model: str = "gemini-2.5-pro"
    budget: BudgetLimits = field(default_factory=BudgetLimits)
    host: str = "127.0.0.1"
    port: int = 8000
    prompt_version: str = "v2.0.0"
    dataset_seed: int = 42

    @classmethod
    def from_env(cls) -> Settings:
        db_raw = os.getenv("VOICEOPS_DB_PATH")
        art_raw = os.getenv("VOICEOPS_ARTIFACTS_DIR")
        db_path = Path(db_raw) if db_raw else PROJECT_ROOT / "data" / "autopilot.db"
        if not db_path.is_absolute():
            db_path = PROJECT_ROOT / db_path
        art_path = Path(art_raw) if art_raw else PROJECT_ROOT / "artifacts"
        if not art_path.is_absolute():
            art_path = PROJECT_ROOT / art_path
        budget = BudgetLimits(
            max_agents=int(os.getenv("VOICEOPS_MAX_AGENTS", "64")),
            max_steps=int(os.getenv("VOICEOPS_MAX_STEPS", "110")),
            max_tool_calls=int(os.getenv("VOICEOPS_MAX_TOOL_CALLS", "160")),
            max_tokens=int(os.getenv("VOICEOPS_MAX_TOKENS", "200000")),
            max_dollars=float(os.getenv("VOICEOPS_MAX_DOLLARS", "1.50")),
            wall_clock_seconds=float(os.getenv("VOICEOPS_WALL_CLOCK_SECONDS", "120")),
            no_progress_window=int(os.getenv("VOICEOPS_NO_PROGRESS_WINDOW", "3")),
        )
        return cls(
            db_path=db_path,
            artifacts_dir=art_path,
            llm_provider=os.getenv("VOICEOPS_LLM_PROVIDER", "mock").strip().lower(),
            small_model=os.getenv("VOICEOPS_SMALL_MODEL", "gemini-2.5-flash-lite").strip(),
            strong_model=os.getenv("VOICEOPS_STRONG_MODEL", "gemini-2.5-pro").strip(),
            budget=budget,
            host=os.getenv("VOICEOPS_HOST", "127.0.0.1"),
            port=int(os.getenv("VOICEOPS_PORT", "8000")),
        )


# Sensitivity scenarios for transparent time-saved estimate (NOT one magic constant).
TIME_SAVED_ASSUMPTIONS: dict[str, dict[str, float]] = {
    "conservative": {"manual_min_per_incident": 18.0, "human_review_min_per_gate": 6.0, "false_alarm_triage_min": 10.0},
    "base": {"manual_min_per_incident": 30.0, "human_review_min_per_gate": 5.0, "false_alarm_triage_min": 8.0},
    "high_complexity": {"manual_min_per_incident": 45.0, "human_review_min_per_gate": 5.0, "false_alarm_triage_min": 12.0},
}
BUILD_AND_MAINTAIN_HOURS_EST = 20.0  # One-time build + ongoing threshold tuning amortized note
MANUAL_TRIAGE_MINUTES_PER_INCIDENT = 30.0
HUMAN_GATE_REVIEW_MINUTES = 5.0

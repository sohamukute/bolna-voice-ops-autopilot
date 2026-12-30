"""Tests for leak-free simulator, semantic judge catch, canary series, and redaction (v2)."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import select

from voiceops.agents import load_published_config, run_clean_context_verifier, run_release_gate
from voiceops.config import PROJECT_ROOT, BudgetLimits
from voiceops.contracts import FailureType, FixProposalOutput, GateDecision, RiskTier
from voiceops.control_plane import BudgetGovernor
from voiceops.db import create_db_engine, init_db, session_scope
from voiceops.llm import LLMProvider
from voiceops.models import CallTrace
from voiceops.reporting import redact_text
from voiceops.simulator import simulate_config_on_calls
from voiceops.synth import seed_synthetic_dataset


def test_simulator_has_zero_ground_truth_label_leakage() -> None:
    sim_src = (PROJECT_ROOT / "src" / "voiceops" / "simulator.py").read_text(encoding="utf-8")
    code_only = "\n".join(line for line in sim_src.splitlines() if not line.strip().startswith("#") and not line.strip().startswith('"""') and "NEVER inspects" not in line)
    assert "c.ground_truth_failure" not in code_only


def test_endpointing_fix_reduces_repeats_with_real_latency_tradeoff(tmp_path: Path) -> None:
    engine = create_db_engine(tmp_path / "sim.db")
    factory = init_db(engine)
    with session_scope(factory) as session:
        seed_synthetic_dataset(session, seed=42)
        base_cfg = load_published_config(session, "cmp_usedcar_inspect")
        calls = list(
            session.execute(
                select(CallTrace).where(CallTrace.split == "eval", CallTrace.campaign_id == "cmp_usedcar_inspect")
            ).scalars().all()
        )
        draft_cfg = base_cfg.model_copy(
            update={"endpointing_ms": 780, "barge_in_min_ms": 240, "barge_in_aec_guard": True, "version": "v1.1-draft", "status": "draft"}
        )
        before, hb = simulate_config_on_calls(base_cfg, calls, is_baseline=True, seed=202)
        after, ha = simulate_config_on_calls(draft_cfg, calls, is_baseline=False, seed=202)
        assert after.repeat_request_rate < before.repeat_request_rate * 0.50
        assert after.p95_turn_ms > before.p95_turn_ms
        assert len(hb) == len(ha) and len(hb) > 0


def test_semantic_judge_catches_uncovered_subtle_hinglish_hedges(tmp_path: Path) -> None:
    engine = create_db_engine(tmp_path / "judge.db")
    factory = init_db(engine)
    with session_scope(factory) as session:
        seed_synthetic_dataset(session, seed=42)
        base_cfg = load_published_config(session, "cmp_bfsi_collections")
        gov = BudgetGovernor(BudgetLimits())
        llm = LLMProvider("mock", session, "run_j", "v2.0.0", gov)

        draft_cfg = base_cfg.model_copy(
            update={
                "version": "v1.1-draft",
                "status": "draft",
                "vague_promise_guard_enabled": True,
                "vague_promise_phrases": ["dekhte hain", "try karunga", "shayad", "let me check"],
            }
        )
        ev = run_clean_context_verifier(
            session, llm, gov, "prp_bfsi", FailureType.VAGUE_PROMISE_COMMITMENT, base_cfg, draft_cfg, "gemini-2.5-flash-lite"
        )
        assert ev.llm_judge_invoked is True
        assert ev.uncovered_hedges_found
        assert ev.llm_judge_passed is False
        assert not ev.overall_passed


def test_verifier_and_canary_series_rollback(tmp_path: Path) -> None:
    engine = create_db_engine(tmp_path / "ver.db")
    factory = init_db(engine)
    with session_scope(factory) as session:
        seed_synthetic_dataset(session, seed=42)
        base_cfg = load_published_config(session, "cmp_cod_north")
        gov = BudgetGovernor(BudgetLimits())
        llm = LLMProvider("mock", session, "run_ver", "v2.0.0", gov)

        good_draft = base_cfg.model_copy(
            update={
                "version": "v1.1-draft",
                "status": "draft",
                "short_reply_contextual_mode": True,
                "short_reply_allowlist": ["haan", "ji", "theek hai", "sahi hai", "accha"],
            }
        )
        ev_good = run_clean_context_verifier(
            session, llm, gov, "prp_good", FailureType.HINGLISH_SHORT_REPLY_MISS, base_cfg, good_draft, "gemini-2.5-flash-lite"
        )
        assert ev_good.overall_passed
        prop = FixProposalOutput(
            cluster_id="clu_1",
            campaign_id="cmp_cod_north",
            base_version="v1.0",
            draft_version="v1.1-draft",
            title="Allowlist",
            rationale="Fix",
            config_patch={"short_reply_contextual_mode": True},
            unified_diff="--- a\n+++ b\n",
            risk_tier=RiskTier.LOW,
            blast_radius="1 campaign",
            requires_human_approval=False,
            rollback_triggers={"repeat_request_rate_gt": 0.16},
            confidence=0.9,
        )
        rel = run_release_gate(
            session, "prp_good", prop, ev_good, FailureType.HINGLISH_SHORT_REPLY_MISS, base_cfg, good_draft, simulate_canary_regression=True
        )
        assert rel.decision == GateDecision.ROLLED_BACK
        assert rel.rollback_executed is True
        assert len(rel.canary_series) == 10


def test_redactor_masks_keys_phones_emails_pan_aadhaar() -> None:
    sample = "Key AIzaSyFakeKeyValue12345678901234 phone +91 9876543210 email ops@example.com PAN ABCDE1234F UID 4567 8912 3456"
    red = redact_text(sample)
    assert "AIzaSy" not in red
    assert "9876543210" not in red
    assert "ops@example.com" not in red
    assert "ABCDE1234F" not in red
    assert "4567 8912 3456" not in red
    assert "[REDACTED_API_KEY]" in red
    assert "[REDACTED_PHONE]" in red
    assert "[REDACTED_EMAIL]" in red
    assert "[REDACTED_PAN]" in red
    assert "[REDACTED_AADHAAR]" in red

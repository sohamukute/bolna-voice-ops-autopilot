"""Tests for strict Pydantic contracts and stable-to-volatile PromptBuilder cache lint."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from voiceops.contracts import AGENT_CONTRACTS, ClusterOutput, FailureType
from voiceops.control_plane import PromptBuilder, PromptPrefixViolation


def test_cluster_output_rejects_extra_fields_and_bad_bounds() -> None:
    with pytest.raises(ValidationError):
        ClusterOutput(
            incident_id="inc_1",
            campaign_id="cmp_1",
            failure_type=FailureType.WRONG_EXTRACTION,
            severity="medium",
            ambiguity_score=1.5,  # invalid > 1.0
            needs_strong_rca=False,
            summary="bad",
            evidence_call_ids=["c1"],
            observed_signals={"x": 1},
            confidence=0.9,
        )

    with pytest.raises(ValidationError):
        ClusterOutput.model_validate(
            {
                "incident_id": "inc_1",
                "campaign_id": "cmp_1",
                "failure_type": "wrong_extraction",
                "severity": "medium",
                "ambiguity_score": 0.2,
                "needs_strong_rca": False,
                "summary": "ok",
                "evidence_call_ids": ["c1"],
                "observed_signals": {"x": 1},
                "confidence": 0.9,
                "unexpected_freeform_key": "nope",
            }
        )


def test_prompt_builder_prefix_hash_stable_across_tool_dict_order() -> None:
    pb1 = PromptBuilder(
        system_rules="You are a careful analyst.",
        tool_schemas={"z_tool": {"b": 1, "a": 2}, "a_tool": {"x": 3}},
        canonical_examples=[{"in": 1, "out": 2}],
    )
    pb2 = PromptBuilder(
        system_rules="You are a careful analyst.",
        tool_schemas={"a_tool": {"x": 3}, "z_tool": {"a": 2, "b": 1}},
        canonical_examples=[{"in": 1, "out": 2}],
    )
    assert pb1.prefix_hash == pb2.prefix_hash
    p_a = pb1.build({"task": "A", "timestamp": "2026-12-30T10:00:00Z"})
    p_b = pb1.build({"task": "B", "timestamp": "2026-12-30T11:00:00Z"})
    assert p_a.stable_prefix == p_b.stable_prefix
    assert p_a.full_text.endswith('{"task":"A","timestamp":"2026-12-30T10:00:00Z"}')


@pytest.mark.parametrize(
    "bad_rules",
    [
        "Timestamp: 2026-12-30T22:15:00Z always run",
        "Session 550e8400-e29b-41d4-a716-446655440000 rules",
        "Trace run_abc12345 rules",
    ],
)
def test_prompt_builder_rejects_volatile_prefix(bad_rules: str) -> None:
    with pytest.raises(PromptPrefixViolation):
        PromptBuilder(system_rules=bad_rules, tool_schemas={}, canonical_examples=[])


def test_only_fix_proposal_and_release_have_writer_permission() -> None:
    writers = {k for k, v in AGENT_CONTRACTS.items() if v.writer_permission}
    assert writers == {"fix_proposal", "release"}

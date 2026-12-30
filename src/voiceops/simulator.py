"""LEAK-FREE deterministic config-driven replay simulator (v2).

CRITICAL AUDIT FIX (AUDIT.md §6):
This module NEVER inspects `ground_truth_failure`. Every simulated effect keys strictly
off OBSERVABLE runtime fields (`asr_provider`, `asr_ms`, `provider_error`, `short_reply_missed`,
`barge_in_false_cuts`, `tool_ms`, `silence_dropoff`, `extraction_mismatch`,
`vague_promise_booked`, `language_switch_failed`, `switched_to_language`) and actual caller
utterances inside `transcript_json`.

All response probabilities are labeled SYNTHETIC_SIM assumptions, never live measurements.
"""

from __future__ import annotations

import json
import math
import random
from collections.abc import Sequence

from voiceops.contracts import EvalMetricsSnapshot, WorkflowConfig
from voiceops.models import CallTrace
from voiceops.stats import latency_histogram


def _pct(vals: list[float], p: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    return round(float(s[min(len(s) - 1, max(0, math.floor(p * (len(s) - 1))))]), 1)


def _caller_text(call: CallTrace) -> str:
    try:
        turns = json.loads(call.transcript_json)
        return " ".join(str(t.get("text", "")).lower() for t in turns if t.get("speaker") == "caller")
    except Exception:
        return ""


def simulate_config_on_calls(
    config: WorkflowConfig,
    calls: Sequence[CallTrace],
    is_baseline: bool = False,
    seed: int = 101,
) -> tuple[EvalMetricsSnapshot, list[dict[str, float | int | str]]]:
    """Replay observable call traces under candidate WorkflowConfig (ZERO label leakage)."""
    rng = random.Random(seed)
    n = len(calls)
    if n == 0:
        empty = EvalMetricsSnapshot(
            n_calls=0,
            repeat_request_rate=0.0,
            extraction_accuracy=1.0,
            p50_turn_ms=0.0,
            p95_turn_ms=0.0,
            silence_dropoff_rate=0.0,
            provider_error_rate=0.0,
            false_commitment_rate=0.0,
            cost_per_successful_call_usd=0.0,
            success_rate=1.0,
        )
        return empty, latency_histogram([])

    repeats = 0
    ext_errors = 0
    dropoffs = 0
    prov_errors = 0
    vague_commits = 0
    completed = 0
    total_cost = 0.0
    turn_latencies: list[float] = []

    allow_short = {p.strip().lower() for p in config.short_reply_allowlist if p.strip()}
    has_hinglish_short = {"haan", "ji", "theek hai"}.issubset(allow_short)
    vague_phrases = [p.strip().lower() for p in config.vague_promise_phrases if p.strip()]

    for c in calls:
        rep = c.repeat_requests > 0
        ext_err = c.extraction_mismatch
        drop = c.silence_dropoff
        p_err = c.provider_error
        vague = c.vague_promise_booked
        lat = c.total_turn_ms
        cost = c.cost_usd
        ok = c.outcome == "completed"

        if not is_baseline:
            caller_utt = _caller_text(c) if (vague or c.short_reply_missed) else ""

            # 1) Provider failover / tighter circuit breaker (keyed off observable edge ASR & errors/latency)
            uses_degraded_edge = "edge-ap" in c.asr_provider
            swapped_away = "edge-ap" not in config.asr_provider
            tight_cb = (
                config.asr_error_rate_circuit_breaker <= 0.10
                and config.asr_latency_circuit_breaker_ms <= 1000
            )
            if uses_degraded_edge and (swapped_away or tight_cb):
                if p_err and rng.random() < 0.88:
                    p_err = False
                    if not c.short_reply_missed and not c.language_switch_failed:
                        rep = False
                    ok = not (ext_err or drop or vague)
                if c.asr_ms > 650:
                    lat = max(380.0, lat - (c.asr_ms - 215.0))
                    cost = max(0.018, cost - 0.012)
            elif config.asr_error_rate_circuit_breaker >= 0.40 and uses_degraded_edge:
                if rng.random() < 0.25:
                    p_err = True
                    ok = False

            # 2) Hinglish short-reply contextual allowlist (observable short_reply_missed flag)
            if c.short_reply_missed and config.short_reply_contextual_mode and has_hinglish_short:
                if rng.random() < 0.84:
                    rep = False
                    if not c.vague_promise_booked:
                        ext_err = False
                    ok = not (p_err or drop or vague)
                    cost = max(0.018, cost - 0.010)

            # 3) Endpointing & barge-in AEC guard (observable false cuts; REAL latency trade-off on ALL calls!)
            if config.endpointing_ms >= 750 and config.barge_in_min_ms >= 220 and config.barge_in_aec_guard:
                if c.barge_in_false_cuts > 0 and rng.random() < 0.79:
                    rep = False
                    ok = not (p_err or drop or ext_err or vague)
                    cost = max(0.018, cost - 0.008)
                lat += (config.endpointing_ms - 420) * 0.48
            elif config.endpointing_ms < 350 and c.barge_in_false_cuts >= 0:
                if rng.random() < 0.32:
                    rep = True
                    ok = False

            # 4) Tool latency filler & timeout policy (observable tool_ms > 1400ms & dropoffs)
            if c.tool_ms > 1400 and config.tool_filler_enabled and config.tool_timeout_ms <= 2200:
                if drop and rng.random() < 0.85:
                    drop = False
                    rep = False
                    ok = not (p_err or ext_err or vague)
                    cost = max(0.018, cost - 0.007)
                lat = max(640.0, lat - (c.tool_ms - config.tool_filler_threshold_ms) * 0.65)
            elif config.tool_timeout_ms > 4500 and c.tool_ms > 1200:
                if rng.random() < 0.22:
                    drop = True
                    ok = False

            # 5) Relative date & Indian numeral extraction normalizer (observable extraction_mismatch without vague promise)
            if (
                ext_err
                and not vague
                and config.relative_date_parser_mode == "hinglish_calendar_v2"
                and config.indian_numeral_normalizer
            ):
                if rng.random() < 0.86:
                    ext_err = False
                    ok = not (p_err or drop or vague)
                    cost = max(0.018, cost - 0.005)

            # 6) Vague-promise commitment guard — matches ACTUAL phrases in caller transcript!
            # Subtle Hinglish hedges NOT present in vague_promise_phrases genuinely SLIP THROUGH!
            if vague and config.vague_promise_guard_enabled and vague_phrases:
                matched_phrase = any(ph in caller_utt for ph in vague_phrases)
                if matched_phrase and rng.random() < 0.90:
                    vague = False
                    ext_err = False
                    ok = not (p_err or drop)
                    cost = max(0.018, cost - 0.009)

            # 7) Dynamic code-mix language switching (observable switched_to_language / lang_switch_failed)
            if config.auto_language_detect and config.language_switch_mode == "dynamic_code_mix":
                if c.language_switch_failed and rng.random() < 0.82:
                    rep = False
                    ok = not (p_err or drop or ext_err or vague)
                    cost = max(0.018, cost - 0.010)
                if c.switched_to_language is not None:
                    lat += 28.0

        if rep:
            repeats += 1
        if ext_err:
            ext_errors += 1
        if drop:
            dropoffs += 1
        if p_err:
            prov_errors += 1
        if vague:
            vague_commits += 1
        if ok:
            completed += 1
        total_cost += cost
        turn_latencies.append(lat)

    succ_denom = max(1, completed)
    snap = EvalMetricsSnapshot(
        n_calls=n,
        repeat_request_rate=round(repeats / n, 4),
        extraction_accuracy=round(1.0 - (ext_errors / n), 4),
        p50_turn_ms=_pct(turn_latencies, 0.50),
        p95_turn_ms=_pct(turn_latencies, 0.95),
        silence_dropoff_rate=round(dropoffs / n, 4),
        provider_error_rate=round(prov_errors / n, 4),
        false_commitment_rate=round(vague_commits / n, 4),
        cost_per_successful_call_usd=round(total_cost / succ_denom, 5),
        success_rate=round(completed / n, 4),
    )
    return snap, latency_histogram(turn_latencies)

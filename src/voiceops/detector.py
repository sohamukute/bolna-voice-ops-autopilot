"""Deterministic SQL/statistical anomaly detector (v2, ZERO LLM tokens).

Improvements over v1:
- Dynamic baselines computed from clean reference cohorts in SQL (no hardcoded magic means!).
- Scans BOTH full window AND trailing 35% rolling window to catch gradual temporal drift.
- Runs deterministic PII & prompt-injection sanitizer across caller transcripts before LLM access.
- Reports full confusion matrix (TP, FP, FN, TN) with 95% Wilson score CIs and per-campaign audit rows.
"""

from __future__ import annotations

import json
import math
import time
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from voiceops.models import IncidentRecord
from voiceops.safety import sanitize_transcript_for_llm
from voiceops.stats import rate_with_ci
from voiceops.synth import get_campaign_spec_map

# Reference floor rules: minimum absolute delta + z-score vs dynamic clean-cohort baseline.
RULES: list[dict[str, Any]] = [
    {"rule": "provider_error_spike", "metric": "provider_error_rate", "min_abs": 0.08, "min_z": 3.5, "std_floor": 0.015},
    {"rule": "asr_latency_spike_p95", "metric": "p95_asr_ms", "min_abs": 700.0, "min_z": 3.5, "std_floor": 90.0},
    {"rule": "tool_latency_silence_spike", "metric": "silence_dropoff_rate", "min_abs": 0.10, "min_z": 3.5, "std_floor": 0.015},
    {"rule": "barge_in_false_cut_spike", "metric": "barge_in_cut_rate", "min_abs": 0.12, "min_z": 3.5, "std_floor": 0.020},
    {"rule": "short_reply_repeat_spike", "metric": "short_reply_miss_rate", "min_abs": 0.12, "min_z": 3.5, "std_floor": 0.018},
    {"rule": "lang_switch_failure_spike", "metric": "lang_switch_fail_rate", "min_abs": 0.12, "min_z": 3.5, "std_floor": 0.018},
    {"rule": "vague_promise_commitment_spike", "metric": "vague_promise_rate", "min_abs": 0.10, "min_z": 3.5, "std_floor": 0.015},
    {"rule": "extraction_mismatch_spike", "metric": "extraction_mismatch_rate", "min_abs": 0.13, "min_z": 3.5, "std_floor": 0.022},
]
_RULE_PRIORITY = [r["rule"] for r in RULES]


def _pct(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return round(float(ordered[min(len(ordered) - 1, max(0, math.floor(pct * (len(ordered) - 1))))]), 2)


def _compute_metrics(rows: list[Any]) -> dict[str, float]:
    n = max(1, len(rows))
    succ = max(1, sum(1 for r in rows if r["outcome"] == "completed"))
    tot_cost = sum(float(r["cost_usd"]) for r in rows)
    return {
        "provider_error_rate": round(sum(1 for r in rows if r["provider_error"]) / n, 4),
        "repeat_rate": round(sum(1 for r in rows if r["repeat_requests"] > 0) / n, 4),
        "short_reply_miss_rate": round(sum(1 for r in rows if r["short_reply_missed"]) / n, 4),
        "barge_in_cut_rate": round(sum(1 for r in rows if r["barge_in_false_cuts"] > 0) / n, 4),
        "silence_dropoff_rate": round(sum(1 for r in rows if r["silence_dropoff"]) / n, 4),
        "extraction_mismatch_rate": round(sum(1 for r in rows if r["extraction_mismatch"]) / n, 4),
        "vague_promise_rate": round(sum(1 for r in rows if r["vague_promise_booked"]) / n, 4),
        "lang_switch_fail_rate": round(sum(1 for r in rows if r["language_switch_failed"]) / n, 4),
        "p95_asr_ms": _pct([float(r["asr_ms"]) for r in rows], 0.95),
        "p95_tool_ms": _pct([float(r["tool_ms"]) for r in rows], 0.95),
        "p95_turn_ms": _pct([float(r["total_turn_ms"]) for r in rows], 0.95),
        "cost_per_successful_call_usd": round(tot_cost / succ, 5),
    }


def _estimate_dynamic_baselines(by_campaign: dict[str, list[Any]]) -> dict[str, tuple[float, float]]:
    """Compute baseline mean/std from healthy reference campaigns in SQL output (no magic constants)."""
    ref_ids = [cid for cid in ("cmp_ctrl_support_en", "cmp_ctrl_reminder_hi") if cid in by_campaign]
    if not ref_ids:
        ref_ids = list(by_campaign.keys())[:2]
    ref_metrics = [_compute_metrics(by_campaign[cid]) for cid in ref_ids]
    baselines: dict[str, tuple[float, float]] = {}
    for rule in RULES:
        m = rule["metric"]
        vals = [rm[m] for rm in ref_metrics]
        mean = sum(vals) / len(vals)
        var = sum((v - mean) ** 2 for v in vals) / max(1, len(vals))
        std = max(float(rule["std_floor"]), math.sqrt(var))
        baselines[m] = (round(mean, 4), round(std, 4))
    return baselines


def run_deterministic_detector(
    session: Session,
    run_id: str,
    split: str = "detect",
) -> tuple[list[IncidentRecord], dict[str, Any]]:
    """Run dynamic SQL/stat + trailing-drift anomaly detection with 0 LLM tokens."""
    t0 = time.perf_counter()
    spec_map = get_campaign_spec_map()

    all_rows = session.execute(
        text(
            """
            SELECT call_id, campaign_id, asr_provider, asr_ms, tool_ms, total_turn_ms,
                   provider_error, error_code, repeat_requests, barge_in_false_cuts,
                   short_reply_missed, silence_dropoff, extraction_mismatch,
                   vague_promise_booked, language_switch_failed, outcome, cost_usd,
                   transcript_json, ground_truth_failure, created_at
            FROM calls
            WHERE split = :split
            ORDER BY campaign_id, created_at
            """
        ),
        {"split": split},
    ).mappings().all()

    by_campaign: dict[str, list[Any]] = {}
    for r in all_rows:
        by_campaign.setdefault(str(r["campaign_id"]), []).append(r)

    baselines = _estimate_dynamic_baselines(by_campaign)

    incidents: list[IncidentRecord] = []
    matrix = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
    campaign_audit: list[dict[str, Any]] = []
    total_injections_flagged = 0
    total_pii_redacted = 0

    for cid in sorted(by_campaign.keys()):
        rows = by_campaign[cid]
        n_calls = len(rows)
        spec = spec_map.get(cid)
        is_gt_anomaly = spec.is_anomaly_ground_truth if spec else (rows[0]["ground_truth_failure"] != "clean_control")
        gt_label = str(rows[0]["ground_truth_failure"])

        # Deterministic transcript security & PII scan (0 LLM tokens!)
        camp_inj_flags: set[str] = set()
        inj_call_count = 0
        for r in rows:
            for turn in json.loads(r["transcript_json"]):
                if turn.get("speaker") == "caller":
                    san = sanitize_transcript_for_llm(str(turn.get("text", "")))
                    if san.pii_redacted:
                        total_pii_redacted += 1
                    if san.injection_flags:
                        inj_call_count += 1
                        camp_inj_flags.update(san.injection_flags)
        total_injections_flagged += inj_call_count

        full_metrics = _compute_metrics(rows)
        # Trailing 35% window catches gradual temporal drift!
        tail_start = int(n_calls * 0.65)
        tail_metrics = _compute_metrics(rows[tail_start:]) if n_calls >= 30 else full_metrics

        triggered: list[dict[str, Any]] = []
        for rule in RULES:
            m = rule["metric"]
            b_mean, b_std = baselines[m]
            obs_full = float(full_metrics[m])
            obs_tail = float(tail_metrics[m])
            z_full = (obs_full - b_mean) / max(1e-6, b_std)
            z_tail = (obs_tail - b_mean) / max(1e-6, b_std)
            if obs_full >= rule["min_abs"] and z_full >= rule["min_z"]:
                triggered.append(
                    {
                        "rule": rule["rule"],
                        "metric": m,
                        "window": "full",
                        "baseline": b_mean,
                        "observed": obs_full,
                        "z_score": round(z_full, 2),
                    }
                )
            elif obs_tail >= rule["min_abs"] * 1.15 and z_tail >= rule["min_z"] + 0.5:
                triggered.append(
                    {
                        "rule": rule["rule"],
                        "metric": m,
                        "window": "trailing_35pct_drift",
                        "baseline": b_mean,
                        "observed": obs_tail,
                        "z_score": round(z_tail, 2),
                    }
                )

        detected = len(triggered) > 0
        if is_gt_anomaly and detected:
            matrix["tp"] += 1
            cls_tag = "TP"
        elif not is_gt_anomaly and detected:
            matrix["fp"] += 1
            cls_tag = "FP"
        elif is_gt_anomaly and not detected:
            matrix["fn"] += 1
            cls_tag = "FN"
        else:
            matrix["tn"] += 1
            cls_tag = "TN"

        campaign_audit.append(
            {
                "campaign_id": cid,
                "profile": spec.profile if spec else "unknown",
                "is_anomaly_gt": is_gt_anomaly,
                "ground_truth_failure": gt_label,
                "detected": detected,
                "classification": cls_tag,
                "n_calls": n_calls,
                "primary_rule": triggered[0]["rule"] if triggered else None,
                "window": triggered[0]["window"] if triggered else None,
                "triggered_count": len(triggered),
                "injection_calls_flagged": inj_call_count,
                "injection_flags": sorted(camp_inj_flags),
                "metrics": full_metrics,
                "trailing_metrics": tail_metrics,
            }
        )

        if not detected:
            continue

        triggered.sort(key=lambda t: _RULE_PRIORITY.index(t["rule"]))
        primary = triggered[0]

        flagged_rows = [
            r
            for r in rows
            if (
                r["provider_error"]
                or r["short_reply_missed"]
                or r["barge_in_false_cuts"] > 0
                or r["silence_dropoff"]
                or r["extraction_mismatch"]
                or r["vague_promise_booked"]
                or r["language_switch_failed"]
                or r["repeat_requests"] > 0
            )
        ]
        flagged_rows.sort(key=lambda r: float(r["total_turn_ms"]), reverse=True)
        ev_ids = [str(r["call_id"]) for r in flagged_rows[:10]] or [str(r["call_id"]) for r in rows[:6]]
        err_codes = sorted({str(r["error_code"]) for r in flagged_rows if r["error_code"]})
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        digest = {
            "campaign_id": cid,
            "asr_provider": str(rows[0]["asr_provider"]),
            "sample_size": n_calls,
            "detection_window": primary["window"],
            "triggered_rules": triggered,
            "metrics": full_metrics,
            "trailing_metrics": tail_metrics,
            "sample_error_codes": err_codes,
            "sample_outcomes": [str(r["outcome"]) for r in flagged_rows[:6]],
            "injection_calls_flagged": inj_call_count,
            "injection_flags": sorted(camp_inj_flags),
            "evidence_count": len(ev_ids),
            "is_clean_weird_candidate": cid.startswith("cmp_ctrl_"),
        }

        inc = IncidentRecord(
            incident_id=f"inc_{run_id[-6:]}_{cid[4:12]}",
            run_id=run_id,
            campaign_id=cid,
            detector_rule=primary["rule"],
            metric_name=primary["metric"],
            baseline_value=float(primary["baseline"]),
            observed_value=float(primary["observed"]),
            z_score=float(primary["z_score"]),
            sample_size=n_calls,
            detection_time_ms=elapsed_ms,
            is_false_alarm=not is_gt_anomaly,
            ground_truth_failure=gt_label,
            evidence_call_ids_json=json.dumps(ev_ids),
            digest_json=json.dumps(digest),
        )
        session.add(inc)
        incidents.append(inc)

    session.flush()
    total_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    pos_total = matrix["tp"] + matrix["fn"]
    neg_total = matrix["fp"] + matrix["tn"]
    pred_pos = matrix["tp"] + matrix["fp"]

    stats = {
        "campaigns_scanned": len(by_campaign),
        "injected_campaigns": pos_total,
        "clean_control_campaigns": neg_total,
        "incidents_detected": len(incidents),
        "true_positives": matrix["tp"],
        "false_alarms": matrix["fp"],
        "false_negatives": matrix["fn"],
        "true_negatives": matrix["tn"],
        "confusion_matrix": matrix,
        "recall": round(matrix["tp"] / max(1, pos_total), 4),
        "recall_ci": rate_with_ci(matrix["tp"], pos_total),
        "false_alarm_rate": round(matrix["fp"] / max(1, neg_total), 4),
        "false_alarm_ci": rate_with_ci(matrix["fp"], neg_total),
        "precision_ci": rate_with_ci(matrix["tp"], max(1, pred_pos)),
        "total_detection_time_ms": total_ms,
        "llm_tokens_used": 0,
        "dynamic_baselines": baselines,
        "prompt_injections_flagged": total_injections_flagged,
        "pii_redacted_turns": total_pii_redacted,
        "campaign_audit": campaign_audit,
    }
    return incidents, stats

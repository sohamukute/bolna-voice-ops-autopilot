"""Deterministic closed-loop orchestrator (v2): real dedup, uncertainty escalation,
prompt-injection neutralization, durable checkpoints, and honest fault drills.
"""

from __future__ import annotations

import json
import time
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from voiceops.agents import (
    load_published_config,
    run_clean_context_verifier,
    run_cluster_and_dedup,
    run_fix_proposal_agent,
    run_rca_agent,
    run_release_gate,
)
from voiceops.config import HUMAN_GATE_REVIEW_MINUTES, MANUAL_TRIAGE_MINUTES_PER_INCIDENT, Settings
from voiceops.contracts import (
    ClusterOutput,
    EvalOutput,
    FixProposalOutput,
    GateDecision,
    MASTFailureMode,
    RCAOutput,
    ReleaseDecisionOutput,
    RiskTier,
    WorkflowConfig,
)
from voiceops.control_plane import (
    BudgetExceededError,
    BudgetGovernor,
    CheckpointStore,
    SingleWriterLock,
    WriterLockConflict,
    record_mast_event,
    stable_sha256,
)
from voiceops.detector import run_deterministic_detector
from voiceops.llm import LLMProvider
from voiceops.models import (
    AutopilotRun,
    ClusterRecord,
    EvalRecord,
    FixProposalRecord,
    IncidentRecord,
    InterventionRecord,
    RCARecord,
    ReleaseRecord,
)


class SimulatedCrashError(RuntimeError):
    """Raised intentionally in fault-injection tests to verify zero-respend checkpoint resume."""


def run_autopilot_pipeline(
    session: Session,
    settings: Settings,
    *,
    run_id: str | None = None,
    inject_fault: str | None = None,
    simulate_canary_regression_campaign: str | None = "cmp_usedcar_inspect",
    resume: bool = False,
    enable_dedup: bool = True,
    enable_verifier: bool = True,
    use_strong_everywhere: bool = False,
) -> dict[str, Any]:
    """Execute (or resume) the closed-loop multi-agent Voice-Ops pipeline."""
    t0 = time.perf_counter()
    if run_id is None:
        run_id = f"run_{uuid.uuid4().hex[:10]}"

    small_model = settings.strong_model if use_strong_everywhere else settings.small_model
    strong_model = settings.strong_model

    run_row = session.get(AutopilotRun, run_id)
    if run_row is None:
        run_row = AutopilotRun(
            run_id=run_id,
            mode="multi_agent",
            provider_mode=settings.llm_provider,
            status="running",
            inject_fault=inject_fault,
        )
        session.add(run_row)
        session.flush()
    else:
        run_row.status = "running"

    governor = BudgetGovernor(settings.budget)
    ckpt = CheckpointStore(session, run_id)
    lock = SingleWriterLock(session)
    llm = LLMProvider(
        provider_mode=settings.llm_provider,
        session=session,
        run_id=run_id,
        prompt_version=settings.prompt_version,
        governor=governor,
    )

    skipped_from_checkpoint = 0
    faults_caught: list[str] = []
    status = "completed"
    detector_stats: dict[str, Any] = {}
    merged_duplicates = 0

    try:
        # Stage 1: Deterministic dynamic SQL/stats + trailing-drift + PII/injection detector (0 LLM tokens!)
        det_cp = ckpt.get_completed("detector:detect")
        if det_cp and resume:
            detector_stats = det_cp["stats"]
            incidents = list(
                session.execute(
                    select(IncidentRecord).where(IncidentRecord.run_id == run_id).order_by(IncidentRecord.campaign_id)
                ).scalars().all()
            )
            skipped_from_checkpoint += 1
        else:
            incidents, detector_stats = run_deterministic_detector(session, run_id=run_id, split="detect")
            governor.record_tool_calls(1)
            governor.record_step("detector", "sql_scan", {"n_inc": len(incidents)})
            ckpt.save("detector:detect", "detector", "completed", stable_sha256("detect"), {"stats": detector_stats})

        # Log prompt-injection neutralization event deterministically if any adversarial calls appeared.
        if detector_stats.get("prompt_injections_flagged", 0) > 0:
            faults_caught.append(f"prompt_injection_neutralized:{detector_stats['prompt_injections_flagged']}_turns")
            record_mast_event(
                session=session,
                run_id=run_id,
                step_key="detector:safety_scan",
                agent_name="detector",
                mode=MASTFailureMode.FM_1_1,
                severity="high",
                detail=(
                    f"Neutralized {detector_stats['prompt_injections_flagged']} adversarial caller turn(s) "
                    "containing prompt-injection directives (redacted PII & stripped role tags before LLM ingestion)."
                ),
                resolution="Zero config mutation or auto-approval triggered; untrusted data isolated.",
                caught=True,
            )

        # Loop fault drill
        if inject_fault == "loop_fingerprint":
            for _ in range(settings.budget.no_progress_window):
                governor.record_step("cluster", "retry_same_digest", {"same": "hash"})

        # Stage 2: Read-Only Cluster & Deduplication Agent (small model)
        clu_cp = ckpt.get_completed("cluster:batch")
        clusters: list[tuple[IncidentRecord, str, ClusterOutput]] = []
        if clu_cp and resume:
            inc_map = {i.incident_id: i for i in incidents}
            for item in clu_cp["items"]:
                c_out = ClusterOutput.model_validate(item["cluster"])
                clusters.append((inc_map[item["incident_id"]], item["cluster_id"], c_out))
                skipped_from_checkpoint += 1
            merged_duplicates = int(clu_cp.get("merged_duplicates", 0))
        else:
            bad_field = ("ambiguity_score", 1.75) if inject_fault in ("invalid_schema_field", "showcase") else None
            if bad_field:
                faults_caught.append("invalid_schema_field_repaired_single_field")
            raw_clusters = run_cluster_and_dedup(
                session, llm, governor, incidents, small_model, enable_dedup=enable_dedup, inject_bad_field=bad_field
            )
            saved_items = []
            for inc, c_out in raw_clusters:
                cluster_id = f"clu_{run_id[-6:]}_{inc.campaign_id[4:12]}"
                merged_duplicates += max(0, len(c_out.merged_campaign_ids) - 1)
                governor.record_step("cluster", f"cluster:{inc.campaign_id}", c_out.model_dump(mode="json"))
                if session.get(ClusterRecord, cluster_id) is None:
                    session.add(
                        ClusterRecord(
                            cluster_id=cluster_id,
                            run_id=run_id,
                            incident_id=inc.incident_id,
                            campaign_id=inc.campaign_id,
                            failure_type=c_out.failure_type.value,
                            severity=c_out.severity,
                            ambiguity_score=c_out.ambiguity_score,
                            needs_strong_rca=c_out.needs_strong_rca,
                            confidence=c_out.confidence,
                            payload_json=c_out.model_dump_json(),
                        )
                    )
                clusters.append((inc, cluster_id, c_out))
                saved_items.append({"incident_id": inc.incident_id, "cluster_id": cluster_id, "cluster": c_out.model_dump(mode="json")})
            ckpt.save(
                "cluster:batch",
                "cluster",
                "completed",
                stable_sha256([i.incident_id for i in incidents]),
                {"items": saved_items, "merged_duplicates": merged_duplicates},
            )

        if inject_fault == "crash_after_cluster" and not resume:
            run_row.status = "paused"
            run_row.summary_json = json.dumps({"paused_reason": "simulated_crash_after_cluster"})
            session.commit()
            raise SimulatedCrashError("Simulated worker crash after clustering (checkpoints persisted).")

        # Stages 3-6: Serialized per cluster
        for idx, (inc, cluster_id, c_out) in enumerate(clusters):
            published_cfg = load_published_config(session, c_out.campaign_id)

            # Stage 3: Ambiguity-Gated RCA
            rca_key = f"rca:{c_out.campaign_id}"
            rca_hash = stable_sha256({"cluster_id": cluster_id, "ver": published_cfg.version})
            cached_rca = ckpt.get_completed(rca_key, rca_hash) if resume else None
            if cached_rca is not None:
                rca_out = RCAOutput.model_validate(cached_rca["rca"])
                rca_id = cached_rca["rca_id"]
                skipped_from_checkpoint += 1
            else:
                rca_out = run_rca_agent(
                    llm, governor, cluster_id, c_out, inc, published_cfg, small_model, strong_model
                )
                rca_id = f"rca_{run_id[-6:]}_{c_out.campaign_id[4:12]}"
                governor.record_step("rca", rca_key, rca_out.model_dump(mode="json"))
                if session.get(RCARecord, rca_id) is None:
                    session.add(
                        RCARecord(
                            rca_id=rca_id,
                            run_id=run_id,
                            cluster_id=cluster_id,
                            campaign_id=c_out.campaign_id,
                            failure_type=rca_out.failure_type.value,
                            used_strong_model=rca_out.used_strong_model,
                            confidence=rca_out.confidence,
                            payload_json=rca_out.model_dump_json(),
                        )
                    )
                ckpt.save(rca_key, "rca", "completed", rca_hash, {"rca_id": rca_id, "rca": rca_out.model_dump(mode="json")})

            # Uncertainty / low-SNR escalation: DO NOT invent a config diff when confidence < 0.65!
            if rca_out.escalation_needed or rca_out.recommended_action_type == "none_escalate":
                is_noise = rca_out.escalation_reason == "low_snr_ambient_noise"
                dec = GateDecision.SUPPRESSED_NOISE if is_noise else GateDecision.ESCALATED_UNCERTAIN
                rel_id = f"rel_{run_id[-6:]}_{c_out.campaign_id[4:12]}"
                rel_out = ReleaseDecisionOutput(
                    proposal_id=f"none_{c_out.campaign_id}",
                    campaign_id=c_out.campaign_id,
                    decision=dec,
                    risk_tier=RiskTier.MEDIUM,
                    canary_plan=[],
                    rollback_triggers={},
                    rationale=f"No automated diff generated (RCA confidence={rca_out.confidence:.2f} < 0.65). {rca_out.root_cause}",
                    requires_human_approval=not is_noise,
                    approve_consequence="Assign human engineer to inspect raw audio/SNR before changing any config.",
                    reject_consequence="Close alert as transient ambient noise without mutating config.",
                    simulated_canary_outcome="not_deployed_no_diff",
                    rollback_executed=False,
                )
                if session.get(ReleaseRecord, rel_id) is None:
                    session.add(
                        ReleaseRecord(
                            release_id=rel_id,
                            run_id=run_id,
                            proposal_id=rel_out.proposal_id,
                            campaign_id=c_out.campaign_id,
                            decision=dec.value,
                            risk_tier=RiskTier.MEDIUM.value,
                            requires_human_approval=not is_noise,
                            rollback_executed=False,
                            human_status="pending" if not is_noise else None,
                            payload_json=rel_out.model_dump_json(),
                        )
                    )
                if not is_noise:
                    session.add(
                        InterventionRecord(
                            run_id=run_id,
                            release_id=rel_id,
                            campaign_id=c_out.campaign_id,
                            actor="uncertainty_gate",
                            kind="uncertainty_escalation",
                            decision="pending",
                            reason=rel_out.rationale,
                            review_minutes_est=HUMAN_GATE_REVIEW_MINUTES,
                        )
                    )
                ckpt.save(f"release:{c_out.campaign_id}", "release", "completed", rca_hash, {"release_id": rel_id})
                continue

            # Concurrent writer fault drill
            if idx == 0 and inject_fault in ("concurrent_writer", "showcase"):
                res_key = f"workflow_config:{c_out.campaign_id}"
                tok = lock.acquire(res_key, run_id, "fix_proposal")
                try:
                    lock.acquire(res_key, "run_rogue_parallel", "rogue_writer_2")
                except WriterLockConflict as exc:
                    faults_caught.append("concurrent_writer_blocked_by_fencing_token")
                    record_mast_event(
                        session=session,
                        run_id=run_id,
                        step_key=f"fix:{c_out.campaign_id}",
                        agent_name="fix_proposal",
                        mode=MASTFailureMode.FM_1_2,
                        severity="high",
                        detail=f"Blocked parallel writer conflict: {exc}",
                        resolution="SQLite fencing-token lease preserved single-writer invariant.",
                        caught=True,
                    )
                finally:
                    lock.release(resource_key=res_key, run_id=run_id, token=tok)

            # Stage 4: Single-Writer Fix-Proposal Agent
            fix_key = f"fix:{c_out.campaign_id}"
            fix_hash = stable_sha256({"rca_id": rca_id, "ver": published_cfg.version})
            cached_fix = ckpt.get_completed(fix_key, fix_hash) if resume else None
            if cached_fix is not None:
                prop_out = FixProposalOutput.model_validate(cached_fix["proposal"])
                draft_cfg = WorkflowConfig.model_validate(cached_fix["draft_cfg"])
                proposal_id = cached_fix["proposal_id"]
                skipped_from_checkpoint += 1
            else:
                prop_out, draft_cfg, fence = run_fix_proposal_agent(
                    session, llm, governor, lock, run_id, cluster_id, rca_out, published_cfg, strong_model
                )
                proposal_id = f"prp_{run_id[-6:]}_{c_out.campaign_id[4:12]}"
                governor.record_step("fix_proposal", fix_key, {"diff_hash": stable_sha256(prop_out.unified_diff)})
                if session.get(FixProposalRecord, proposal_id) is None:
                    session.add(
                        FixProposalRecord(
                            proposal_id=proposal_id,
                            run_id=run_id,
                            cluster_id=cluster_id,
                            campaign_id=c_out.campaign_id,
                            base_version=prop_out.base_version,
                            draft_version=prop_out.draft_version,
                            fencing_token=fence,
                            risk_tier=prop_out.risk_tier.value,
                            requires_human_approval=prop_out.requires_human_approval,
                            title=prop_out.title,
                            unified_diff=prop_out.unified_diff,
                            payload_json=prop_out.model_dump_json(),
                        )
                    )
                ckpt.save(
                    fix_key,
                    "fix_proposal",
                    "completed",
                    fix_hash,
                    {
                        "proposal_id": proposal_id,
                        "proposal": prop_out.model_dump(mode="json"),
                        "draft_cfg": draft_cfg.model_dump(mode="json"),
                    },
                )

            # Stage 5: Clean-Context Independent Verifier (skipped only in no_clean_verifier ablation)
            ev_key = f"verify:{c_out.campaign_id}"
            ev_hash = stable_sha256({"proposal_id": proposal_id, "draft": prop_out.config_patch})
            ev_out: EvalOutput | None = None
            eval_id = f"evl_{run_id[-6:]}_{c_out.campaign_id[4:12]}"
            if enable_verifier:
                cached_ev = ckpt.get_completed(ev_key, ev_hash) if resume else None
                if cached_ev is not None:
                    ev_out = EvalOutput.model_validate(cached_ev["eval"])
                    skipped_from_checkpoint += 1
                else:
                    ev_out = run_clean_context_verifier(
                        session, llm, governor, proposal_id, rca_out.failure_type, published_cfg, draft_cfg, small_model
                    )
                    governor.record_step("verifier", ev_key, {"passed": ev_out.overall_passed, "delta": ev_out.target_metric_delta_pct})
                    if session.get(EvalRecord, eval_id) is None:
                        session.add(
                            EvalRecord(
                                eval_id=eval_id,
                                run_id=run_id,
                                proposal_id=proposal_id,
                                campaign_id=c_out.campaign_id,
                                overall_passed=ev_out.overall_passed,
                                deterministic_passed=ev_out.deterministic_passed,
                                llm_judge_invoked=ev_out.llm_judge_invoked,
                                target_metric_delta_pct=ev_out.target_metric_delta_pct,
                                payload_json=ev_out.model_dump_json(),
                            )
                        )
                    ckpt.save(ev_key, "verifier", "completed", ev_hash, {"eval_id": eval_id, "eval": ev_out.model_dump(mode="json")})

                    if ev_out.uncovered_hedges_found:
                        faults_caught.append(f"semantic_judge_caught_uncovered_hedges:{c_out.campaign_id}")
                        record_mast_event(
                            session=session,
                            run_id=run_id,
                            step_key=ev_key,
                            agent_name="verifier",
                            mode=MASTFailureMode.FM_3_3,
                            severity="high",
                            detail=f"Semantic judge caught uncovered Hinglish hedges on {c_out.campaign_id}: {ev_out.uncovered_hedges_found}",
                            resolution="Blocked auto-ship; escalated draft to human policy review.",
                            caught=True,
                        )
            else:
                # Ablation mode: pretend unverified pass (leaks bad/subtle-hedge drafts to canary!)
                from voiceops.contracts import EvalMetricsSnapshot

                dummy = EvalMetricsSnapshot(
                    n_calls=0, repeat_request_rate=0.0, extraction_accuracy=1.0, p50_turn_ms=0.0,
                    p95_turn_ms=0.0, silence_dropoff_rate=0.0, provider_error_rate=0.0,
                    false_commitment_rate=0.0, cost_per_successful_call_usd=0.0, success_rate=1.0,
                )
                ev_out = EvalOutput(
                    proposal_id=proposal_id, campaign_id=c_out.campaign_id, clean_context_verified=False,
                    deterministic_passed=True, deterministic_checks=[], llm_judge_invoked=False,
                    before=dummy, after=dummy, target_metric_delta_pct=0.0,
                    clean_control_regression_pct=0.0, latency_tradeoff_ms=0.0, overall_passed=True,
                    confidence=0.5,
                )

            # Stage 6: Release / Canary Gate
            rel_key = f"release:{c_out.campaign_id}"
            rel_hash = stable_sha256({"eval_id": eval_id, "pass": ev_out.overall_passed})
            cached_rel = ckpt.get_completed(rel_key, rel_hash) if resume else None
            if cached_rel is not None:
                skipped_from_checkpoint += 1
            else:
                sim_reg = (
                    simulate_canary_regression_campaign is not None
                    and c_out.campaign_id == simulate_canary_regression_campaign
                )
                rel_out = run_release_gate(
                    session, proposal_id, prop_out, ev_out, rca_out.failure_type,
                    published_cfg, draft_cfg, simulate_canary_regression=sim_reg,
                )
                release_id = f"rel_{run_id[-6:]}_{c_out.campaign_id[4:12]}"
                if rel_out.rollback_executed:
                    faults_caught.append(f"canary_auto_rollback:{c_out.campaign_id}")
                    record_mast_event(
                        session=session,
                        run_id=run_id,
                        step_key=rel_key,
                        agent_name="release",
                        mode=MASTFailureMode.FM_3_2,
                        severity="high",
                        detail=f"Canary regression on {c_out.campaign_id}: {rel_out.rollback_reason}",
                        resolution=f"Auto-rolled back draft {prop_out.draft_version}; immutable {published_cfg.version} preserved.",
                        caught=True,
                    )

                human_status = "pending" if rel_out.decision == GateDecision.AWAITING_HUMAN else None
                if session.get(ReleaseRecord, release_id) is None:
                    session.add(
                        ReleaseRecord(
                            release_id=release_id,
                            run_id=run_id,
                            proposal_id=proposal_id,
                            campaign_id=c_out.campaign_id,
                            decision=rel_out.decision.value,
                            risk_tier=rel_out.risk_tier.value,
                            requires_human_approval=rel_out.requires_human_approval,
                            rollback_executed=rel_out.rollback_executed,
                            human_status=human_status,
                            payload_json=rel_out.model_dump_json(),
                        )
                    )
                if rel_out.decision == GateDecision.AWAITING_HUMAN:
                    session.add(
                        InterventionRecord(
                            run_id=run_id,
                            release_id=release_id,
                            campaign_id=c_out.campaign_id,
                            actor="human_gate_policy",
                            kind="human_gate",
                            decision="pending",
                            reason=rel_out.rationale,
                            review_minutes_est=HUMAN_GATE_REVIEW_MINUTES,
                        )
                    )
                governor.record_step("release", rel_key, {"decision": rel_out.decision.value})
                ckpt.save(rel_key, "release", "completed", rel_hash, {"release_id": release_id, "release": rel_out.model_dump(mode="json")})

    except BudgetExceededError as exc:
        status = "halted_budget"
        faults_caught.append(f"budget_halt:{exc.limit_name}")
        mode = MASTFailureMode.FM_1_3 if exc.limit_name == "no_progress_window" else MASTFailureMode.FM_1_5
        record_mast_event(
            session=session,
            run_id=run_id,
            step_key="budget_governor",
            agent_name="control_plane",
            mode=mode,
            severity="high",
            detail=str(exc),
            resolution="Hard BudgetGovernor halted execution and escalated to human engineer.",
            caught=True,
        )
        session.add(
            InterventionRecord(
                run_id=run_id,
                release_id=None,
                campaign_id="global",
                actor="budget_governor",
                kind="budget_escalation",
                decision="escalated",
                reason=str(exc),
                review_minutes_est=6.0,
            )
        )

    wall_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    snap = governor.snapshot()
    run_row.status = status
    run_row.total_agents = snap["agents_used"]
    run_row.total_steps = snap["steps_used"]
    run_row.total_tool_calls = snap["tool_calls_used"]
    run_row.total_tokens = snap["tokens_used"]
    run_row.total_cost_usd = snap["dollars_used"]
    run_row.wall_clock_ms = wall_ms
    run_row.finished_at = datetime.now(UTC).isoformat()

    summary = {
        "detector": detector_stats,
        "budget_snapshot": snap,
        "merged_duplicates": merged_duplicates,
        "skipped_from_checkpoint": skipped_from_checkpoint,
        "faults_caught": faults_caught,
        "manual_baseline_minutes_est": round(
            detector_stats.get("true_positives", 0) * MANUAL_TRIAGE_MINUTES_PER_INCIDENT, 1
        ),
    }
    run_row.summary_json = json.dumps(summary)
    session.flush()
    return {"run_id": run_id, "status": status, **summary}

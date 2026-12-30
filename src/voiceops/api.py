"""FastAPI backend serving REST API and real ops console dashboard."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import desc, select

from voiceops.baseline import run_ablation_suite
from voiceops.config import PROJECT_ROOT, Settings
from voiceops.db import create_db_engine, init_db, session_scope
from voiceops.models import (
    AutopilotRun,
    BaselineComparison,
    CallTrace,
    ClusterRecord,
    EvalRecord,
    FixProposalRecord,
    IncidentRecord,
    InterventionRecord,
    MASTEvent,
    RCARecord,
    ReleaseRecord,
    TokenLedgerEntry,
    WorkflowConfigVersion,
)
from voiceops.orchestrator import SimulatedCrashError, run_autopilot_pipeline
from voiceops.reporting import build_metrics_payload, generate_submission_pack
from voiceops.safety import sanitize_transcript_for_llm
from voiceops.synth import seed_synthetic_dataset

settings = Settings.from_env()
engine = create_db_engine(settings.db_path)
SessionFactory = init_db(engine)

STATIC_DIR = PROJECT_ROOT / "static"

app = FastAPI(
    title="Bolna Voice-Ops Autopilot",
    version="0.2.0",
    description="Closed-loop, budget-governed voice-ops control plane.",
)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class RunRequest(BaseModel):
    inject_fault: str | None = "showcase"
    simulate_canary_regression_campaign: str | None = "cmp_usedcar_inspect"
    write_artifacts: bool = True


class DecisionRequest(BaseModel):
    actor: str = "soham_reviewer"
    decision: str  # "approved" | "rejected"
    reason: str = "Reviewed diff, blast radius, and held-out eval trade-offs."


class BolnaWebhookPayload(BaseModel):
    """Mirrors documented Bolna execution webhook fields (idempotent on `id`, terminal states only)."""

    id: str
    agent_id: str | None = None
    campaign_id: str | None = None
    status: str
    termination_reason: str | None = None
    conversation_duration: float = 0.0
    created_at: str | None = None
    summary: str | None = None
    extracted_data: dict[str, Any] | None = None
    node_extracted_data: dict[str, Any] | None = None
    telephony_data: dict[str, Any] | None = None
    total_cost: float = 0.0
    cost_breakdown: dict[str, float] | None = None
    latency_data: dict[str, float] | None = None
    transcript: list[dict[str, Any]] | None = None


_TERMINAL_CALL_STATUSES = {"completed", "failed", "busy", "no-answer", "error", "canceled"}
_VAGUE_HEDGE_RE_TERMS = (
    "dekhte hain",
    "dekhta hoon",
    "try karunga",
    "shayad",
    "let me check",
    "thoda time dijiye",
)


@app.post("/api/webhooks/bolna")
def ingest_bolna_webhook(payload: BolnaWebhookPayload) -> dict[str, Any]:
    """Ingest a Bolna-shaped execution webhook into SQLite (zero LLM tokens, idempotent)."""
    status_norm = payload.status.strip().lower()
    if status_norm not in _TERMINAL_CALL_STATUSES:
        return {
            "accepted": False,
            "reason": f"non_terminal_status:{payload.status}",
            "id": payload.id,
        }

    with session_scope(SessionFactory) as session:
        if session.get(CallTrace, payload.id) is not None:
            return {"accepted": True, "idempotent_duplicate": True, "id": payload.id}

        raw_turns = payload.transcript or []
        sanitized_turns: list[dict[str, Any]] = []
        inj_flags: list[str] = []
        pii_redacted = False
        user_text_joined = []
        for idx, t in enumerate(raw_turns, start=1):
            role = str(t.get("role", "user")).lower()
            msg = str(t.get("message", ""))
            san = sanitize_transcript_for_llm(msg)
            if san.pii_redacted:
                pii_redacted = True
            inj_flags.extend(san.injection_flags)
            if role in ("user", "caller"):
                user_text_joined.append(san.text.lower())
            sanitized_turns.append(
                {
                    "turn": idx,
                    "speaker": "agent" if role == "agent" else "caller",
                    "text": san.text,
                    "closed_question": "?" in san.text if role == "agent" else False,
                }
            )

        lat = payload.latency_data or {}
        asr_ms = float(lat.get("asr_ms", 200.0))
        llm_ttft_ms = float(lat.get("llm_ttft_ms", 260.0))
        tool_ms = float(lat.get("tool_ms", 180.0))
        tts_ttfb_ms = float(lat.get("tts_ttfb_ms", lat.get("time_to_first_audio", 160.0)))
        total_turn_ms = round(60.0 + asr_ms + llm_ttft_ms + tool_ms + tts_ttfb_ms, 1)

        extracted = payload.extracted_data or {}
        caller_blob = " ".join(user_text_joined)
        vague_booked = bool(
            extracted.get("commitment_confirmed") is True
            and any(term in caller_blob for term in _VAGUE_HEDGE_RE_TERMS)
        )
        # Convert INR-ish Bolna webhook total_cost transparently if > 0.5, else treat as USD.
        cost_usd = round(payload.total_cost / 85.0, 5) if payload.total_cost > 0.5 else round(payload.total_cost, 5)
        campaign_id = payload.campaign_id or payload.agent_id or "cmp_webhook_ingest"
        tel = payload.telephony_data or {}

        trace = CallTrace(
            call_id=payload.id,
            split="detect",
            campaign_id=campaign_id,
            customer_archetype="webhook_ingest",
            workflow_type="webhook_call",
            language="hi-en",
            switched_to_language=None,
            asr_provider="deepgram-nova2-hi",
            llm_model="gpt-4o-mini",
            tts_provider="cartesia-sonic-hi",
            vad_ms=60.0,
            asr_ms=asr_ms,
            llm_ttft_ms=llm_ttft_ms,
            tool_ms=tool_ms,
            tts_ttfb_ms=tts_ttfb_ms,
            total_turn_ms=total_turn_ms,
            provider_error=status_norm in ("failed", "error"),
            error_code=payload.termination_reason if status_norm in ("failed", "error") else None,
            repeat_requests=0,
            barge_in_false_cuts=0,
            short_reply_missed=False,
            silence_dropoff=(tel.get("hangup_reason") == "inactivity_timeout"),
            extraction_expected_json=json.dumps(extracted),
            extraction_actual_json=json.dumps(extracted),
            extraction_mismatch=vague_booked,
            vague_promise_booked=vague_booked,
            language_switch_failed=False,
            outcome="false_commitment_booked" if vague_booked else status_norm,
            cost_usd=cost_usd,
            transcript_json=json.dumps(sanitized_turns),
            ground_truth_failure="webhook_unlabeled",
            created_at=payload.created_at or datetime.now(UTC).isoformat(),
        )
        session.add(trace)
        session.flush()
        return {
            "accepted": True,
            "idempotent_duplicate": False,
            "id": payload.id,
            "campaign_id": campaign_id,
            "pii_redacted": pii_redacted,
            "injection_flags": sorted(set(inj_flags)),
            "vague_promise_flagged": vague_booked,
            "total_turn_ms": total_turn_ms,
            "cost_usd_est": cost_usd,
        }


def _latest_multi_run_id(session) -> str | None:
    comp_row = session.execute(
        select(BaselineComparison.multi_run_id).order_by(desc(BaselineComparison.id)).limit(1)
    ).scalar_one_or_none()
    if comp_row:
        return comp_row
    row = session.execute(
        select(AutopilotRun.run_id)
        .where(
            AutopilotRun.mode == "multi_agent",
            AutopilotRun.status.in_(["completed", "paused"]),
            ~AutopilotRun.run_id.like("run_drill%"),
            ~AutopilotRun.run_id.like("abl_%"),
        )
        .order_by(desc(AutopilotRun.started_at))
        .limit(1)
    ).scalar_one_or_none()
    return row


@app.get("/")
def serve_index() -> FileResponse:
    index = STATIC_DIR / "index.html"
    if not index.exists():
        raise HTTPException(status_code=404, detail="Dashboard static/index.html missing")
    return FileResponse(index)


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "version": "0.2.0",
        "provider_mode": settings.llm_provider,
        "db_path": str(settings.db_path),
        "data_label": "SYNTHETIC",
    }


@app.get("/api/overview")
def get_overview(run_id: str | None = None) -> dict[str, Any]:
    with session_scope(SessionFactory) as session:
        rid = run_id or _latest_multi_run_id(session)
        if not rid:
            return {"empty": True, "message": "No runs yet. Trigger POST /api/runs/demo."}

        metrics = build_metrics_payload(session, rid)
        incidents = session.execute(
            select(IncidentRecord).where(IncidentRecord.run_id == rid).order_by(IncidentRecord.campaign_id)
        ).scalars().all()
        clusters = {
            c.campaign_id: json.loads(c.payload_json)
            for c in session.execute(select(ClusterRecord).where(ClusterRecord.run_id == rid)).scalars().all()
        }
        rcas = {
            r.campaign_id: json.loads(r.payload_json)
            for r in session.execute(select(RCARecord).where(RCARecord.run_id == rid)).scalars().all()
        }
        props = {
            p.campaign_id: {
                "proposal_id": p.proposal_id,
                "base_version": p.base_version,
                "draft_version": p.draft_version,
                "fencing_token": p.fencing_token,
                "risk_tier": p.risk_tier,
                "requires_human_approval": p.requires_human_approval,
                "title": p.title,
                "unified_diff": p.unified_diff,
                "payload": json.loads(p.payload_json),
            }
            for p in session.execute(select(FixProposalRecord).where(FixProposalRecord.run_id == rid)).scalars().all()
        }
        evals = {
            e.campaign_id: json.loads(e.payload_json)
            for e in session.execute(select(EvalRecord).where(EvalRecord.run_id == rid)).scalars().all()
        }
        releases = {
            r.campaign_id: {
                "release_id": r.release_id,
                "decision": r.decision,
                "risk_tier": r.risk_tier,
                "requires_human_approval": r.requires_human_approval,
                "rollback_executed": r.rollback_executed,
                "human_status": r.human_status,
                "payload": json.loads(r.payload_json),
            }
            for r in session.execute(select(ReleaseRecord).where(ReleaseRecord.run_id == rid)).scalars().all()
        }
        interventions = session.execute(
            select(InterventionRecord).where(InterventionRecord.run_id == rid).order_by(InterventionRecord.id)
        ).scalars().all()
        all_mast = session.execute(select(MASTEvent).order_by(desc(MASTEvent.id)).limit(40)).scalars().all()
        ledger_rows = session.execute(
            select(TokenLedgerEntry).where(TokenLedgerEntry.run_id == rid).order_by(TokenLedgerEntry.id)
        ).scalars().all()

        # Map merged duplicate campaigns back to their lead cluster
        merged_map: dict[str, str] = {}
        for cid, clu in clusters.items():
            for mc in clu.get("merged_campaign_ids", []):
                if mc != cid:
                    merged_map[mc] = cid

        campaigns = []
        for inc in incidents:
            cid = inc.campaign_id
            campaigns.append(
                {
                    "campaign_id": cid,
                    "merged_into": merged_map.get(cid),
                    "incident": {
                        "incident_id": inc.incident_id,
                        "detector_rule": inc.detector_rule,
                        "metric_name": inc.metric_name,
                        "baseline_value": inc.baseline_value,
                        "observed_value": inc.observed_value,
                        "z_score": inc.z_score,
                        "sample_size": inc.sample_size,
                        "detection_time_ms": inc.detection_time_ms,
                        "is_false_alarm": inc.is_false_alarm,
                        "evidence_call_ids": json.loads(inc.evidence_call_ids_json),
                        "digest": json.loads(inc.digest_json),
                    },
                    "cluster": clusters.get(cid),
                    "rca": rcas.get(cid),
                    "proposal": props.get(cid),
                    "eval": evals.get(cid),
                    "release": releases.get(cid),
                }
            )

        # Surface crash/resume drill result if present in DB
        crash_run = session.get(AutopilotRun, "run_drill_crash_resume")
        loop_run = session.get(AutopilotRun, "run_drill_loop_halt")
        drills_live = {
            "crash_resume": json.loads(crash_run.summary_json) if crash_run and crash_run.summary_json else None,
            "loop_halt": json.loads(loop_run.summary_json) if loop_run and loop_run.summary_json else None,
        }

        return {
            "empty": False,
            "run_id": rid,
            "metrics": metrics,
            "campaigns": campaigns,
            "token_ledger": [
                {
                    "step_key": t.step_key,
                    "agent_name": t.agent_name,
                    "model": t.model,
                    "prefix_hash": t.prefix_hash,
                    "input_tokens": t.input_tokens,
                    "cached_input_tokens": t.cached_input_tokens,
                    "cache_write_tokens": t.cache_write_tokens,
                    "output_tokens": t.output_tokens,
                    "reasoning_tokens": t.reasoning_tokens,
                    "tool_calls": t.tool_calls,
                    "retries": t.retries,
                    "latency_ms": t.latency_ms,
                    "cost_usd": t.cost_usd,
                    "cost_label": t.cost_label,
                }
                for t in ledger_rows
            ],
            "all_mast_recent": [
                {
                    "run_id": m.run_id,
                    "step_key": m.step_key,
                    "mode_code": m.mode_code,
                    "mode_label": m.mode_label,
                    "category": m.category,
                    "agent_name": m.agent_name,
                    "caught_by_control_plane": m.caught_by_control_plane,
                    "detail": m.detail,
                    "resolution": m.resolution,
                }
                for m in all_mast
            ],
            "interventions": [
                {
                    "id": iv.id,
                    "release_id": iv.release_id,
                    "campaign_id": iv.campaign_id,
                    "actor": iv.actor,
                    "kind": iv.kind,
                    "decision": iv.decision,
                    "reason": iv.reason,
                    "review_minutes_est": iv.review_minutes_est,
                    "created_at": iv.created_at,
                }
                for iv in interventions
            ],
            "drills": drills_live,
        }


@app.post("/api/runs/demo")
def trigger_demo_run(req: RunRequest) -> dict[str, Any]:
    with session_scope(SessionFactory) as session:
        if session.execute(select(WorkflowConfigVersion).limit(1)).first() is None:
            seed_synthetic_dataset(session, seed=settings.dataset_seed)
        res = run_autopilot_pipeline(
            session,
            settings,
            inject_fault=req.inject_fault,
            simulate_canary_regression_campaign=req.simulate_canary_regression_campaign,
        )
        abl = None
        if res["status"] == "completed":
            abl = run_ablation_suite(session, settings, res["run_id"])
            if req.write_artifacts:
                generate_submission_pack(session, res["run_id"], settings.artifacts_dir)
        return {"run": res, "ablation_count": len(abl["ablations"]) if abl else 0}


@app.post("/api/runs/drill/crash-resume")
def trigger_crash_resume_drill() -> dict[str, Any]:
    with session_scope(SessionFactory) as session:
        if session.execute(select(WorkflowConfigVersion).limit(1)).first() is None:
            seed_synthetic_dataset(session, seed=settings.dataset_seed)
        rid = f"run_drill_{datetime.now(UTC).strftime('%H%M%S')}"
        crashed = False
        try:
            run_autopilot_pipeline(session, settings, run_id=rid, inject_fault="crash_after_cluster")
        except SimulatedCrashError:
            crashed = True
        resumed = run_autopilot_pipeline(session, settings, run_id=rid, inject_fault=None, resume=True)
        return {
            "crashed_cleanly": crashed,
            "resumed_run_id": rid,
            "status": resumed["status"],
            "skipped_from_checkpoint": resumed["skipped_from_checkpoint"],
            "tokens_remaining_stages": resumed["budget_snapshot"]["tokens_used"],
        }


@app.post("/api/releases/{release_id}/decision")
def decide_release(release_id: str, req: DecisionRequest) -> dict[str, Any]:
    if req.decision not in ("approved", "rejected"):
        raise HTTPException(status_code=400, detail="decision must be 'approved' or 'rejected'")
    with session_scope(SessionFactory) as session:
        rel = session.get(ReleaseRecord, release_id)
        if rel is None:
            raise HTTPException(status_code=404, detail="Release not found")
        payload = json.loads(rel.payload_json)
        rel.human_status = req.decision
        rel.decision = "HUMAN_APPROVED_CANARY" if req.decision == "approved" else "HUMAN_REJECTED"
        payload["decision"] = rel.decision
        payload["rationale"] = f"Human gate {req.decision} by {req.actor}: {req.reason}"
        rel.payload_json = json.dumps(payload)
        rel.updated_at = datetime.now(UTC).isoformat()

        if req.decision == "approved":
            draft_row = session.execute(
                select(WorkflowConfigVersion).where(
                    WorkflowConfigVersion.campaign_id == rel.campaign_id,
                    WorkflowConfigVersion.version == "v1.1-draft",
                )
            ).scalar_one_or_none()
            if draft_row:
                draft_row.status = "canary"

        existing_iv = session.execute(
            select(InterventionRecord)
            .where(InterventionRecord.release_id == release_id)
            .order_by(desc(InterventionRecord.id))
            .limit(1)
        ).scalar_one_or_none()
        if existing_iv and existing_iv.decision == "pending":
            existing_iv.decision = req.decision
            existing_iv.actor = req.actor
            existing_iv.reason = req.reason
        else:
            session.add(
                InterventionRecord(
                    run_id=rel.run_id,
                    release_id=release_id,
                    campaign_id=rel.campaign_id,
                    actor=req.actor,
                    kind="human_gate",
                    decision=req.decision,
                    reason=req.reason,
                )
            )
        session.flush()
        return {"release_id": release_id, "decision": rel.decision, "human_status": rel.human_status}


@app.get("/api/artifacts/{name}")
def get_artifact(name: str) -> dict[str, Any]:
    allowed = {
        "metrics_report.md",
        "transcript.md",
        "live_gemini_run.md",
        "prabal_5line_summary.txt",
        "dm_draft.md",
        "AUDIT.md",
    }
    if name not in allowed:
        raise HTTPException(status_code=404, detail="Artifact not available")
    path = PROJECT_ROOT / "AUDIT.md" if name == "AUDIT.md" else Path(settings.artifacts_dir) / name
    if not path.exists():
        raise HTTPException(status_code=404, detail="Artifact not generated yet")
    return {"name": name, "content": path.read_text(encoding="utf-8")}

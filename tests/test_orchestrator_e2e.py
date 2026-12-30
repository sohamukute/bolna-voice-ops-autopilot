"""End-to-end v2 tests: dedup, uncertainty escalation, semantic judge, 7-way ablations, isolated artifacts."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select

from voiceops.baseline import run_ablation_suite
from voiceops.config import Settings
from voiceops.db import create_db_engine, init_db, session_scope
from voiceops.models import MASTEvent, ReleaseRecord
from voiceops.orchestrator import SimulatedCrashError, run_autopilot_pipeline
from voiceops.reporting import generate_submission_pack
from voiceops.synth import seed_synthetic_dataset


def test_e2e_v2_dedup_escalation_ablations_and_resume(tmp_path: Path) -> None:
    settings = Settings(db_path=tmp_path / "e2e.db", artifacts_dir=tmp_path / "artifacts")
    engine = create_db_engine(settings.db_path)
    factory = init_db(engine)

    with session_scope(factory) as session:
        seed_synthetic_dataset(session, seed=42)

        res = run_autopilot_pipeline(
            session,
            settings,
            run_id="run_e2e_main",
            inject_fault="showcase",
            simulate_canary_regression_campaign="cmp_usedcar_inspect",
        )
        assert res["status"] == "completed"
        # Shared deepgram-nova2-hi-edge-ap outage pair merged into 1 cluster!
        assert res["merged_duplicates"] >= 1
        assert "invalid_schema_field_repaired_single_field" in res["faults_caught"]
        assert "concurrent_writer_blocked_by_fencing_token" in res["faults_caught"]
        assert "canary_auto_rollback:cmp_usedcar_inspect" in res["faults_caught"]
        assert any(f.startswith("prompt_injection_neutralized:") for f in res["faults_caught"])
        assert any(f.startswith("semantic_judge_caught_uncovered_hedges:") for f in res["faults_caught"])

        rels = {
            r.campaign_id: r.decision
            for r in session.execute(select(ReleaseRecord).where(ReleaseRecord.run_id == "run_e2e_main")).scalars().all()
        }
        assert rels.get("cmp_dealer_ambiguous") == "ESCALATED_UNCERTAIN"
        assert rels.get("cmp_usedcar_inspect") == "ROLLED_BACK"

        codes = {
            m.mode_code
            for m in session.execute(select(MASTEvent).where(MASTEvent.run_id == "run_e2e_main")).scalars().all()
        }
        assert {"FM-1.1", "FM-1.2", "FM-3.2", "FM-3.3"}.issubset(codes)

        # Crash/resume drill saves tokens & skips completed detector + cluster batch
        crashed = False
        try:
            run_autopilot_pipeline(session, settings, run_id="run_e2e_crash", inject_fault="crash_after_cluster")
        except SimulatedCrashError:
            crashed = True
        assert crashed
        resumed = run_autopilot_pipeline(session, settings, run_id="run_e2e_crash", resume=True)
        assert resumed["status"] == "completed"
        assert resumed["skipped_from_checkpoint"] >= 8
        assert resumed["budget_snapshot"]["tokens_used"] < res["budget_snapshot"]["tokens_used"]

        # Loop halt drill
        loop_res = run_autopilot_pipeline(session, settings, run_id="run_e2e_loop", inject_fault="loop_fingerprint")
        assert loop_res["status"] == "halted_budget"

        # 7-way ablation suite
        abl = run_ablation_suite(session, settings, "run_e2e_main")
        assert len(abl["ablations"]) == 7
        variants = {r["variant"] for r in abl["ablations"]}
        assert {
            "full_autopilot",
            "rules_only",
            "no_cluster_dedup",
            "no_clean_verifier",
            "strong_model_everywhere",
            "no_budget_governor",
            "single_agent_equal_cap",
        } == variants

        paths = generate_submission_pack(
            session,
            "run_e2e_main",
            settings.artifacts_dir,
            drill_results={"checkpoint_resume": {"skipped_from_checkpoint": resumed["skipped_from_checkpoint"], "saved_tokens_vs_full_rerun": 5000}},
        )
        five = Path(paths["summary_5line"]).read_text(encoding="utf-8").strip().splitlines()
        assert len(five) == 5
        assert "skipping 0" not in "\n".join(five)


def test_api_isolated_artifacts_and_overview(tmp_path: Path, monkeypatch) -> None:
    # CRITICAL FIX: isolate BOTH DB AND artifacts dir so pytest never clobbers real artifacts/!
    monkeypatch.setenv("VOICEOPS_DB_PATH", str(tmp_path / "api.db"))
    monkeypatch.setenv("VOICEOPS_ARTIFACTS_DIR", str(tmp_path / "artifacts"))
    import importlib

    import voiceops.api as api_mod

    importlib.reload(api_mod)
    client = TestClient(api_mod.app)

    assert client.get("/api/health").json()["version"] == "0.2.0"
    assert "Bolna Voice-Ops" in client.get("/").text

    r_demo = client.post(
        "/api/runs/demo",
        json={"inject_fault": "showcase", "simulate_canary_regression_campaign": "cmp_usedcar_inspect", "write_artifacts": True},
    )
    assert r_demo.status_code == 200
    assert r_demo.json()["ablation_count"] == 7

    ov = client.get("/api/overview").json()
    assert ov["empty"] is False
    assert ov["metrics"]["ablation_matrix"] is not None
    assert len(ov["metrics"]["per_campaign_scorecard"]) == 18

    pending_rel = next(
        c["release"]["release_id"]
        for c in ov["campaigns"]
        if c.get("release") and c["release"]["decision"] == "AWAITING_HUMAN"
    )
    r_dec = client.post(
        f"/api/releases/{pending_rel}/decision",
        json={"actor": "pytest_human", "decision": "approved", "reason": "Verified diff"},
    )
    assert r_dec.status_code == 200
    assert r_dec.json()["decision"] == "HUMAN_APPROVED_CANARY"

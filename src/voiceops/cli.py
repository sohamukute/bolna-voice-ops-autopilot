"""CLI entry point for Bolna Voice-Ops Autopilot (v2)."""

from __future__ import annotations

import argparse
import json
import sys

import uvicorn

from voiceops.baseline import run_ablation_suite
from voiceops.config import Settings
from voiceops.db import create_db_engine, init_db, session_scope
from voiceops.orchestrator import SimulatedCrashError, run_autopilot_pipeline
from voiceops.reporting import generate_submission_pack
from voiceops.synth import seed_synthetic_dataset


def _cmd_generate(args: argparse.Namespace, settings: Settings) -> None:
    engine = create_db_engine(settings.db_path)
    factory = init_db(engine)
    with session_scope(factory) as session:
        summary = seed_synthetic_dataset(session, seed=args.seed, reset=True)
    print(json.dumps(summary, indent=2))


def _cmd_demo(args: argparse.Namespace, settings: Settings) -> None:
    if not args.keep_db:
        for suffix in ("", "-wal", "-shm"):
            p = settings.db_path.with_name(settings.db_path.name + suffix)
            if p.exists():
                p.unlink()
    engine = create_db_engine(settings.db_path)
    factory = init_db(engine)
    drills: dict[str, object] = {}

    with session_scope(factory) as session:
        synth = seed_synthetic_dataset(session, seed=args.seed, reset=True)
        print(
            f"[1/5] Seeded {synth['total_calls']} synthetic calls across {synth['campaigns']} campaigns "
            f"(detect={synth['splits']['detect']}, eval={synth['splits']['eval']}, canary={synth['splits']['canary']})"
        )

        main_res = run_autopilot_pipeline(
            session,
            settings,
            run_id="run_showcase_01",
            inject_fault="showcase",
            simulate_canary_regression_campaign="cmp_usedcar_inspect",
        )
        det = main_res["detector"]
        print(
            f"[2/5] Main run {main_res['run_id']}: status={main_res['status']}, "
            f"TP={det['true_positives']} FP={det['false_alarms']} FN={det['false_negatives']} TN={det['true_negatives']}, "
            f"merged_dup={main_res['merged_duplicates']}, "
            f"tokens={main_res['budget_snapshot']['tokens_used']:,}, "
            f"cost=${main_res['budget_snapshot']['dollars_used']:.6f} (EST.), "
            f"faults_caught={main_res['faults_caught']}"
        )

        # Crash/resume drill (durable SQLite checkpoints)
        crashed = False
        try:
            run_autopilot_pipeline(
                session,
                settings,
                run_id="run_drill_crash_resume",
                inject_fault="crash_after_cluster",
            )
        except SimulatedCrashError:
            crashed = True
        resume_res = run_autopilot_pipeline(
            session,
            settings,
            run_id="run_drill_crash_resume",
            inject_fault=None,
            resume=True,
        )
        drills["checkpoint_resume"] = {
            "crashed_after_cluster": crashed,
            "resumed_status": resume_res["status"],
            "skipped_from_checkpoint": resume_res["skipped_from_checkpoint"],
            "remaining_stages_tokens": resume_res["budget_snapshot"]["tokens_used"],
            "saved_tokens_vs_full_rerun": max(
                0, main_res["budget_snapshot"]["tokens_used"] - resume_res["budget_snapshot"]["tokens_used"]
            ),
        }
        print(
            f"[3/5] Crash/resume drill: crashed={crashed}, "
            f"skipped={resume_res['skipped_from_checkpoint']}, "
            f"saved_tokens={drills['checkpoint_resume']['saved_tokens_vs_full_rerun']:,}"
        )

        # Loop-halt drill
        loop_res = run_autopilot_pipeline(
            session,
            settings,
            run_id="run_drill_loop_halt",
            inject_fault="loop_fingerprint",
        )
        drills["loop_halt"] = {
            "status": loop_res["status"],
            "faults_caught": loop_res["faults_caught"],
        }
        print(f"[4/5] Loop-halt drill: status={loop_res['status']}, caught={loop_res['faults_caught']}")

        # Honest 7-way ablation suite (no composite score)
        abl = run_ablation_suite(session, settings, main_res["run_id"])
        print(f"[5/5] 7-way ablation matrix complete (equal cap={abl['equal_token_budget']:,} tok)")
        for r in abl["ablations"]:
            print(
                f"      - {r['variant']:<24} recall={r['recall']:<16} fa={r['false_alarms']:<6} "
                f"tok={r['tokens']:>7,} cost=${r['cost_usd_est']:.5f}"
            )

        paths = generate_submission_pack(session, main_res["run_id"], settings.artifacts_dir, drill_results=drills)
        print("Generated artifacts:", json.dumps(paths, indent=2))

    if not args.no_serve:
        print(f"\nOps console live at http://{settings.host}:{settings.port}")
        uvicorn.run("voiceops.api:app", host=settings.host, port=settings.port, reload=False)


def _cmd_serve(_args: argparse.Namespace, settings: Settings) -> None:
    print(f"Serving ops console at http://{settings.host}:{settings.port}")
    uvicorn.run("voiceops.api:app", host=settings.host, port=settings.port, reload=False)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="voiceops", description="Bolna Voice-Ops Autopilot CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_gen = sub.add_parser("generate", help="Generate seeded synthetic Bolna-like call dataset")
    p_gen.add_argument("--seed", type=int, default=42)

    p_demo = sub.add_parser("demo", help="Seed dataset, run closed-loop + drills + 7-way ablations + artifacts")
    p_demo.add_argument("--seed", type=int, default=42)
    p_demo.add_argument("--no-serve", action="store_true", help="Exit after generating DB and artifacts")
    p_demo.add_argument("--keep-db", action="store_true", help="Keep existing DB rows instead of clean reset")

    sub.add_parser("serve", help="Start FastAPI server and ops console UI")

    args = parser.parse_args(argv)
    settings = Settings.from_env()
    if args.cmd == "generate":
        _cmd_generate(args, settings)
    elif args.cmd == "demo":
        _cmd_demo(args, settings)
    elif args.cmd == "serve":
        _cmd_serve(args, settings)
    return 0


if __name__ == "__main__":
    sys.exit(main())

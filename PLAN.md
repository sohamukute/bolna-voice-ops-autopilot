# PLAN.md — Bolna Voice-Ops Autopilot

## 1. Problem Statement (in Bolna Terms)
At **200k–1.5M+ voice conversations/day** across Hindi, Hinglish, English, and regional languages, voice-AI orchestration fails in messy, compounding ways: ASR/TTS provider degradation, short affirmative replies (`"haan"`, `"ji"`, `"theek hai"`) misinterpreted as backchannels, aggressive endpointing cutting off code-switched pauses, slow CRM/tool webhooks causing dead air, post-call extraction errors on Indian numerals/dates, vague promises booked as commitments, and mid-call language-switch failures.

Bolna already built **RootCauseClaude** (read-only Slack RCA in 2–10 minutes). The missing engineering layer is a **closed-loop, budget-governed Voice-Ops Autopilot** that continuously detects anomalies deterministically (zero LLM spend), clusters incidents cheaply, escalates *only* ambiguous cases to a strong RCA model, produces a **single-writer** config/prompt diff against immutable workflow versions, verifies the diff in a **clean-context** held-out replay harness, and gates promotion through a **risk-tiered canary with automatic rollback** — while accounting for every token, dollar, cache hit, retry, intervention, and MAST failure mode.

## 2. Personas
1. **Prabal Rastogi / Head of Engineering (primary reviewer):** Evaluates systems engineering rigor, failure handling, cost discipline, explicit non-automation boundaries, and measurable before/after evidence in under 2 minutes.
2. **Voice-Ops / On-Call Engineer:** Reviews incidents, inspects unified config diffs and held-out trade-offs, approves/rejects risky changes (e.g., vague-promise policy or cross-campaign routing), monitors canary health.
3. **Enterprise Customer Ops (e.g., Varun Beverages / Spinny / Snabbit-archetype campaigns — synthetic):** Cares about repeat-request rate, extraction accuracy, dead-air drop-offs, cost per successful call, and avoiding false commitments.

## 3. Scope
### Must-Have
- Reproducible synthetic Bolna-like call trace/webhook generator (`--seed 42`) with all **7 injected failure scenarios** + clean control traffic + separate train/detect, held-out eval, and canary splits.
- Deterministic SQL/statistical anomaly detector (zero LLM calls) with false-alarm measurement against ground truth.
- Hard `BudgetGovernor` (max agents, steps, tool calls, tokens, dollars, wall-clock timeout, SHA-256 no-progress fingerprint).
- Durable SQLite checkpoint store with crash/resume (0 duplicate token spend on completed steps) + fencing-token single-writer lock.
- Typed Pydantic v2 contracts between all agents (`objective`, `inputs`, `output_schema`, `evidence`, `confidence`, `rejected_hypotheses`, `token_budget`, `stop_condition`, `escalation_rule`).
- 5 specialized agents: Cluster (small model, parallel read-only), RCA (strong model only when ambiguous), Fix-Proposal (single writer, unified diff on versioned workflow config), Eval/Verifier (clean context, deterministic replay first + LLM judge second), Release/Canary Gate (risk tiering, canary ramp, auto-rollback).
- Stable-to-volatile `PromptBuilder` with automated prefix-stability lint and cache hit/write/read accounting.
- MAST failure-mode instrumentation (`FM-1.1` through `FM-3.3`) + automated fault-injection verification.
- Single-agent control baseline at **equal token budget**, comparing quality per 1k tokens, per dollar, and per minute.
- Full-featured web dashboard served by FastAPI (incidents, clusters, RCA, unified diff, eval before/after, canary/rollback decision, token/cost ledger, MAST tracker, interventions, human approve/reject, resume).
- Automated pytest suite covering detector, schemas, prompt cache lint, budget governor, single-writer lock, checkpoint/resume, clean-context verifier, rollback.
- Complete submission pack (`README.md`, redacted `transcript`, `metrics_report`, `5-line summary`, `DM draft`, updated `HANDOFF.md`).

### Should-Have
- Pluggable live LLM provider adapters (`gemini`, `openai`, `anthropic`) selectable via env var while defaulting cleanly to deterministic `mock` adapter when keys are unset.
- Exportable redacted run transcript (JSON + readable Markdown).
- Dockerfile + `docker-compose.yml` for containerized parity.
- Interactive fault-injection toggle / demo script demonstrating: (1) schema retry on single field, (2) no-progress loop halt, (3) crash + checkpoint resume, (4) bad-fix canary auto-rollback.

### Explicitly Out of Scope
- Live PSTN/SIP/WebRTC audio streaming or real Bolna customer traffic/PII.
- Autonomous production deployment of high-risk / compliance / pricing / commitment-policy edits without human approval.
- Multi-agent free-form peer chat swarms (explicitly rejected per MAST & DeepMind/MIT findings).
- Training/fine-tuning ASR/LLM weights.
- Real Slack/PagerDuty/GitHub webhook mutation (interfaces stubbed cleanly; zero external side effects).

## 4. Architecture Diagram

```text
  [Synthetic Bolna Call Stream / Webhooks]   (train/detect | held-out eval | canary)
                   │
                   ▼
  ┌────────────────────────────────────────────────────────────────────────┐
  │              DETERMINISTIC CONTROL PLANE (Python owns state)           │
  │  BudgetGovernor • SingleWriterLock (fencing token) • CheckpointStore   │
  │  PromptBuilder (stable→volatile lint) • MAST Tracker • Token Ledger    │
  └────────────────────────────────────────────────────────────────────────┘
                   │
     ┌─────────────┼─────────────────────┬────────────────────┐
     ▼             │                     │                    │
 [1. SQL/Stats     │ (0 LLM tokens)      │                    │
  Anomaly Detector]│                     │                    │
     │ incidents   ▼                     │                    │
     └──► [2. Cluster Agents]            │ (parallel, read-only, small model,
           (≤1.5k tok JSON summary)      │  raw logs stay in SQLite)
                  │ clusters             │
                  ▼                      │
          [Ambiguity Router]             │ (deterministic threshold in code)
           ├── clear rule match ────┐    │
           └── ambiguous/multi-cause│    │
                  ▼                 │    │
           [3. RCA Agent]           │    │ (strong model ONLY here; reads evidence
            (evidence + rejected)   │    │  refs + versioned config snippet)
                  │                 │    │
                  ▼◄────────────────┘    │
           [4. Fix-Proposal Agent]       │ (ONE WRITER ONLY via SQLite lease;
            (unified diff -> draft vN+1) │  never touches published prod vN)
                  │                      │
                  ▼                      ▼
           [5. Eval / Verifier Agent]  (CLEAN CONTEXT — zero RCA/writer history)
            ├── Step A: Deterministic Replay on Held-Out Split (0 LLM tokens)
            └── Step B: Semantic Judge (small/strong on borderline cases only)
                  │ before/after + non-regression + false-alarm report
                  ▼
           [6. Release / Canary Gate]
            ├── LOW risk & all checks pass ──► Auto-Canary (10%→50%→100%)
            ├── HIGH risk / policy / ambiguous ► HUMAN APPROVAL GATE (logged)
            └── Eval fail / Canary regression ─► AUTO-ROLLBACK to vN
```

## 5. Repository Structure
```text
bolna-voice-ops-autopilot/
├── HANDOFF.md
├── RESEARCH.md
├── PLAN.md
├── README.md
├── pyproject.toml
├── .env.example
├── Dockerfile
├── docker-compose.yml
├── src/voiceops/
│   ├── __init__.py
│   ├── config.py              # Settings, budgets, pricing table, model routing
│   ├── models.py              # SQLAlchemy ORM schema (SQLite WAL)
│   ├── contracts.py           # Strict Pydantic v2 typed agent contracts & MAST enums
│   ├── db.py                  # Engine, session, schema init
│   ├── synth.py               # Seeded Bolna-like call generator + 7 failure injections
│   ├── detector.py            # Deterministic SQL/stats anomaly detector (0 LLM tokens)
│   ├── control_plane.py       # BudgetGovernor, SingleWriterLock, CheckpointStore, PromptBuilder, MASTMonitor
│   ├── llm.py                 # Pluggable LLMProvider (mock, gemini, openai, anthropic) + ledger
│   ├── agents.py              # Cluster, RCA, Fix-Proposal, Verifier, Release agents
│   ├── simulator.py           # Deterministic config-driven voice-call replay engine
│   ├── orchestrator.py        # Closed-loop state machine, crash/resume, canary monitor & rollback
│   ├── baseline.py            # Equal-token-budget single-agent control runner
│   ├── reporting.py           # Redacted transcript, metrics JSON/MD, submission pack generator
│   ├── cli.py                 # One-command CLI (`demo`, `generate`, `run`, `resume`, `eval`, `serve`)
│   └── api.py                 # FastAPI backend + serves dashboard static/
├── static/
│   ├── index.html             # Single-page ops dashboard
│   ├── styles.css             # Clean dark-slate ops aesthetic
│   └── app.js                 # Live interactive UI + SVG charts + diff viewer + gates
├── tests/
│   ├── test_detector.py
│   ├── test_contracts_and_prompt.py
│   ├── test_control_plane.py
│   ├── test_simulator_and_verifier.py
│   └── test_orchestrator_e2e.py
├── scripts/
│   └── run_demo.sh            # Clean one-command demo + submission artifact refresh
└── artifacts/                 # Generated outputs (tracked redacted samples)
    ├── transcript.md
    ├── transcript.redacted.json
    ├── metrics_report.md
    ├── metrics_report.json
    ├── prabal_5line_summary.txt
    └── dm_draft.md
```

## 6. Phase Plan & Acceptance Criteria

| Phase | Deliverable | Acceptance Criteria |
|---|---|---|
| **A** | Skeleton, `pyproject.toml`, `.env.example`, Docker, `db.py`, `config.py`, `contracts.py`, README stub | One command installs, `ruff` & `pytest` execute cleanly. |
| **B** | `synth.py` generating seeded Bolna-like calls + 7 failure scenarios + clean control campaigns + train/eval/canary splits | Reproducible with `--seed 42`; summary stats printed; PII masked/synthetic; zero real customer data. |
| **C** | `detector.py` + `control_plane.py` (BudgetGovernor, SingleWriterLock, CheckpointStore, PromptBuilder, MASTMonitor) | Detector catches all 7 injected scenarios with 0 LLM tokens & measures false alarms; budget cap halts cleanly; fencing token blocks 2nd writer; resume skips completed steps; prefix lint catches timestamps/UUIDs. |
| **D** | `llm.py` + `agents.py` + `orchestrator.py` (typed contracts, ambiguity routing, single-writer diff, clean-context verifier, canary/rollback, fault injection) | Invalid output triggers field-level retry only; every handoff logged with tokens/cached/cost/MAST; mid-run crash resumes cleanly; risky fix routed to human gate; bad fix rolls back automatically. |
| **E** | `simulator.py` + `baseline.py` + `reporting.py` | Reproducible `metrics_report.{md,json}` with detection time, false alarms, tokens/cost per incident, interventions, rollback success, before/after repeat-request & extraction accuracy, and **equal-token-budget single-agent vs multi-agent** quality per token/dollar/minute. |
| **F** | FastAPI `api.py` + `static/` dashboard + live browser verification | Clean interactive UI covering incidents, clusters, RCA, unified diff, eval before/after, canary/rollback, token/cost ledger, MAST events, interventions, approve/reject buttons. Verified visually with browser subagent (zero console/layout errors). |
| **G** | Full test suite + `README.md` + redacted transcript + 5-line summary + DM draft + final `HANDOFF.md` | Clean end-to-end run passes; all tests pass; zero secrets in repo; submission pack complete and audited against Prabal's brief. |

## 7. Risk Register

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Runaway agent loops / cost blowout | High in naive MAS | High | Hard `BudgetGovernor` caps (agents/steps/tools/tokens/$/wall-clock) + SHA-256 no-progress loop detector. |
| False RCA or confirmation bias | Medium | High | Clean-context `VerifierAgent` (never sees writer/RCA CoT) + deterministic replay before LLM judge + evidence links required. |
| Unsafe auto-fix shipping to prod | Medium | Critical | Single-writer writes immutable `draft_version` only; risk classifier routes `HIGH`/policy/vague-promise/multi-campaign changes to human approval; canary auto-rolls back on regression. |
| Synthetic data feels toy / unrealistic | Medium | Medium | Realistic Hinglish utterances, per-hop latency distributions, provider combos (`deepgram`/`syl-mock`/`sarvam-mock`, `gpt-4o-mini`/`gemma`/`gemini`, `elevenlabs`/`cartesia`), Indian enterprise workflows, real latency/accuracy trade-offs. |
| Prompt cache invalidation | Medium | Medium | Automated `PromptBuilder` lint tests prefix stability across calls and rejects timestamps/UUIDs before volatile tail. |
| Mock LLM mistaken for live LLM | Medium | High | Explicit `provider_mode: mock_synthetic` badge across CLI, dashboard, transcript, metrics, and README; every cost/token figure labeled `ESTIMATED` from actual prompt/completion lengths + published pricing table. |
| Secret leakage in transcript/repo | Low | Critical | Regex redactor in `reporting.py` masks phone numbers, emails, API keys, bearer tokens; `.gitignore` excludes `.env` and scratch files. |

## 8. Evaluation Plan
- **Datasets (seed 42, reproducible):**
  - `detect` split: 1,200 calls across 9 campaigns (7 injected failure scenarios + 2 clean control campaigns for false-alarm measurement).
  - `eval` (held-out) split: 450 calls (never seen by detector/cluster/RCA agents!).
  - `canary` split: 360 calls (simulated post-deploy window, including 1 deliberately degraded config regression to prove **auto-rollback**!).
- **Core Metrics:**
  - Time to detect (ms, deterministic SQL) & false-alarm rate (%)
  - Incident clustering precision & RCA match vs ground-truth root cause
  - Before vs After: repeat-request rate, extraction accuracy, P50/P95 turn latency, silence drop-off rate, cost per successful call
  - Canary promotion outcomes & auto-rollback success rate
  - Token economics: input, cached input, cache write, output, reasoning, tool calls, retries, cache hit %, cost per resolved incident
  - Equal-budget control: Multi-Agent (tiered models + deterministic detector) vs Single-Agent (same token cap, strong model, no specialized decomposition) → **quality per 1k tokens, quality per dollar, quality per minute, error amplification proxy**
  - MAST events caught & blocked (`FM-1.1`, `FM-1.2`, `FM-1.3`, `FM-1.5`, `FM-2.6`, `FM-3.2`)
  - Human intervention count, reason, and estimated engineering time saved vs manual triage (`ESTIMATED`)
- **Success Thresholds:**
  - 7/7 injected scenarios detected deterministically; ≤10% false-alarm rate on clean controls (target 0%–5%).
  - Valid approved fixes improve target failure metric by ≥35% relative with ≤1% regression on unrelated clean metrics (except explicitly disclosed latency/endpointing trade-offs).
  - 100% schema validation enforcement; 100% checkpoint resume without re-spending tokens on completed steps; 100% auto-rollback of injected canary regression.
  - All pytest tests green.

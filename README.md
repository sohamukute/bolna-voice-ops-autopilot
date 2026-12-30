# Bolna Voice-Ops Autopilot (v2)

**Downstream of [`RootCauseClaude`](https://www.bolna.ai/blog/ai-root-cause-analysis-production-debugging):** closes the loop from production voice-call anomalies to verified, canary-gated configuration diffs — with hard budgets, single-writer locking, leak-free held-out replay, explicit uncertainty escalation, and automatic rollback.

> **Transparency:** All call traces are **`SYNTHETIC`** (`seed=42`, `5,400` calls, zero real PII). The reproducible 18-campaign / 7-way ablation benchmark defaults to deterministic **`mock`** mode (`ESTIMATED`). We **also** ran a real live Gemini verification trace ([`artifacts/live_gemini_run.md`](artifacts/live_gemini_run.md)) on `gemini-3.5-flash-lite` + `gemini-3-flash-preview` (`10` calls, `0` retries, **`21,817` `MEASURED` tokens** incl. `7,400` reasoning/thoughts, `$0.03089` EST., `134.4 s`). Read [`AUDIT.md`](AUDIT.md) for our unvarnished self-audit of v1 flaws and how v2 fixed them.

![Bolna Voice-Ops Console — Desktop Overview](artifacts/screenshots/overview_desktop.png)

## Why This Exists (Problem First, Not Agent Count)
At scale (`200k–1.5M+` voice calls/day), production failures are messy: edge ASR 503 blips, Hinglish short replies (`"haan"`, `"ji"`, `"theek hai"`) rejected after closed questions, aggressive endpointing cutting mid-thought code-switch pauses, slow webhooks creating dead air, subtle Hinglish deferral hedges booked as hard collections commitments, overlapping multi-fault campaigns, and adversarial prompt injections inside caller audio.

Bolna already ships read-only Slack RCA (`RootCauseClaude`, 2–10 min). This repo solves the next problem: **safely turning detected incidents into verified, reversible config changes without blowing up token budgets or shipping silent regressions.**

## Architecture (Code Owns State; LLMs Propose)
```text
Call Traces (5,400 SYNTHETIC: detect 3,060 | eval 1,440 | canary 900)
  │
  ▼
[SQL + Trailing-Drift Detector + PII/Injection Sanitizer]   (0 LLM tokens)
  │  dynamic clean-cohort baselines · TP/FP/FN/TN
  ▼
[Read-Only Cluster & Dedup]  (small model; merges shared ASR outage)
  ▼
[Ambiguity-Gated RCA]  (strong model only when ambiguous/overlapping/policy; conf < 0.65 -> ESCALATED_UNCERTAIN)
  ▼
[Single-Writer Diff]   (SQLite fencing-token lease; immutable v1.0 -> v1.1-draft)
  ▼
[Clean-Context Verifier]  (zero RCA history · leak-free replay FIRST · semantic judge SECOND)
  ▼
[Risk-Tiered Release Gate]  (LOW -> 10% canary w/ auto-rollback | HIGH/vendor/overlap/uncertain -> HUMAN GATE)
```

## Run in Under 5 Minutes
```bash
git clone <repo-url> && cd bolna-voice-ops-autopilot
pip install -e ".[dev]"

# Lint + 20 tests (incl. zero-label-leakage simulator & isolated artifacts test)
ruff check src tests && pytest -v

# Seed 5,400 calls, run closed loop + crash/resume + loop-halt + 7-way ablations + launch ops console
./scripts/run_demo.sh
# -> http://127.0.0.1:8000
```
Headless: `python3 -m voiceops.cli demo --no-serve` | Docker: `docker compose up --build`

## Key Results (`run_showcase_01`, `SYNTHETIC` / `ESTIMATED`)
| Metric | Result | Notes |
|---|---|---|
| Detector confusion matrix (`n=18` campaigns) | `TP=12`, `FP=1`, `FN=1`, `TN=4` | Recall `92.3%` (95% CI `67–99%`), FA `20.0%` (`4–63%`), `0` LLM tokens |
| Shared-outage dedup | `1` merged (`cmp_lead_qual_hi → cmp_cod_south`) | Saved duplicate RCA + fix diff (`~3,260` tok) |
| Semantic judge catch (`FM-3.3`) | `cmp_bfsi_collections` blocked | Caught `"salary aane pe dekhta hoon"` & `"karenge sir, thoda time dijiye"` |
| Uncertainty escalation | `cmp_dealer_ambiguous` (`conf=0.49`) | Paused at `ESCALATED_UNCERTAIN`; zero hallucinated diff |
| Noise suppression | `cmp_ctrl_noisy_street` (`FP`) | Identified `ASR_LOW_SNR`; suppressed instead of patching |
| Canary auto-rollback (`FM-3.2`) | `cmp_usedcar_inspect` reverted to `v1.0` | Real `repeat=0.46 > 0.20`, `success=0.54 < 0.70` breach |
| Security sanitizer | `22` adversarial turns neutralized | Prompt injections + PAN/Aadhaar/phone/email redacted before LLM |
| Crash/resume drill | `13` checkpoints skipped | Saved `7,250` tokens vs full rerun |
| Run token / cost (`ESTIMATED`) | `37,911` tok / `$0.137668` | `$0.0153/verified fix`; **`0.0%` cache hit honestly** (prefixes `<1,024` tok) |
| Time saved (`ESTIMATED` range) | `176–503 min`/batch (`base 327m`) | Includes human-gate tax & FA triage tax; `~3.7` batches payback vs `~20h` build |

## 7-Way Ablation Matrix (No Rigged Composite Score)
| Variant | Recall | False Alarms | Clusters | Dedup | Verified | Hedge Catch | Tokens | Cost EST. |
|---|---|---|---:|---:|---:|---:|---:|---:|
| `full_autopilot` | `12/13` | `1/5` | 12 | 1 | 8 | 1 | 37,911 | `$0.13767` |
| `rules_only` | `12/13` | `1/5` | 13 | 0 | 0 | 0 | **0** | **`$0.00000`** |
| `no_cluster_dedup` | `12/13` | `1/5` | 13 | 0 | 9 | 1 | 41,171 | `$0.15373` |
| `no_clean_verifier` | `12/13` | `1/5` | 12 | 1 | 0 | 0 | 36,204 | `$0.13746` |
| `strong_model_everywhere` | `12/13` | `1/5` | 12 | 1 | 8 | 1 | 40,060 | `$0.21333` |
| `no_budget_governor` *(sim)* | N/A | N/A | 0 | 0 | 0 | 0 | 29,500 | `$0.07380` |
| `single_agent_equal_cap` | `9/13` | `1/5` | 10 | 0 | 0 | 0 | 25,370 | `$0.07049` |

**Takeaway:** Deterministic SQL rules match detection recall at `$0`. Agents earn tokens downstream: deduplicating shared outages, flagging subtle Hinglish hedges that bypass regex guards, escalating low-confidence noise instead of inventing diffs, and verifying fixes on leak-free held-out splits.

## Known Limitations (Read First)
- **Synthetic calls & mock LLM:** Transition probabilities inside `simulator.py` are `SYNTHETIC_SIM` assumptions (though strictly leak-free — zero `ground_truth_failure` reads!).
- **Wide confidence intervals:** `n=13` anomalies and `n=5` controls yield wide 95% Wilson CIs — reported explicitly rather than claiming `100%` or `0%`.
- **Subtle outages missed:** `cmp_recruit_subtle` (`~4–6%` ASR errors) stays below conservative thresholds (`FN=1`).
- **0% KV cache hit on compact prompts:** Short `~320–480`-token prefixes stay below provider `1,024`-token cache minimums; larger real runbooks unlock discounts.
- **Not automated by design:** Collections PTP policy, primary ASR/LLM vendor swaps, low-confidence `<0.65` alerts, overlapping partial patches, and multi-agent chat swarms.

## Key Files
- [`AUDIT.md`](AUDIT.md) — brutal v1 audit (10 dimensions) that drove every v2 change
- [`artifacts/live_gemini_run.md`](artifacts/live_gemini_run.md) — **live Gemini API verification** (`MEASURED` tokens via Google `usageMetadata`, `0` retries; surfaced real LLM overconfidence `conf=0.90` on `cmp_dealer_ambiguous` + live `71.7s` tail latency + `$0.000091` semantic judge catch!)
- [`artifacts/metrics_report.md`](artifacts/metrics_report.md) — full confusion matrix, 18-campaign scorecard, ablations, Bolna-scale projection, sensitivity table
- [`artifacts/transcript.md`](artifacts/transcript.md) — redacted session transcript with PR diffs and MAST events
- [`artifacts/prabal_5line_summary.txt`](artifacts/prabal_5line_summary.txt) & [`artifacts/dm_draft.md`](artifacts/dm_draft.md)
- [`RESEARCH.md`](RESEARCH.md), [`PLAN.md`](PLAN.md), [`HANDOFF.md`](HANDOFF.md)

## Sources Cited
- [Bolna — RootCauseClaude](https://www.bolna.ai/blog/ai-root-cause-analysis-production-debugging) · [Orchestration is the product](https://www.bolna.ai/blog/orchestration-is-the-product) · [CPU or GPU infra](https://www.bolna.ai/blog/cpu-or-gpu-voice-ai-infrastructure) · [Workflows Docs](https://bolna.work/docs/workflows/introduction)
- [MAST — Why Do Multi-Agent LLM Systems Fail? (arXiv:2503.13657v2)](https://arxiv.org/abs/2503.13657v2)
- [DeepMind / MIT — Scaling Agent Systems (arXiv:2512.08296)](https://arxiv.org/abs/2512.08296)
- [Anthropic — Context Engineering](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents) · [Multi-Agent Research System](https://www.anthropic.com/engineering/multi-agent-research-system)
- [Cognition — Multi-Agents: What's Actually Working](https://cognition.com/blog/multi-agents-working)
- [OpenAI Cookbook — Prompt Caching 201](https://developers.openai.com/cookbook/examples/prompt_caching_201)

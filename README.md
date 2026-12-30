# Bolna Voice-Ops Autopilot

Downstream of Bolna's [`RootCauseClaude`](https://www.bolna.ai/blog/ai-root-cause-analysis-production-debugging): takes post-call voice anomalies and turns them into verified, canary-gated config diffs with hard budgets, single-writer locks, human sign-off on risky changes, and automatic rollback.

> **Data and cost labels:** Call traces are `SYNTHETIC` (`seed=42`, `5,400` calls, zero real PII). The 18-campaign ablation benchmark defaults to deterministic `mock` mode (`ESTIMATED`). A separate live Gemini run ([`artifacts/live_gemini_run.md`](artifacts/live_gemini_run.md)) reports `MEASURED` tokens from Google `usageMetadata`. See [`AUDIT.md`](AUDIT.md) for v1 flaws we found and fixed.

![Bolna Voice-Ops Console Walkthrough (silent, captioned)](artifacts/demo_preview.gif)

**[Watch crisp 1440x900 MP4 walkthrough (~61s, captioned)](artifacts/demo_walkthrough.mp4)** · Re-record: `python3 scripts/record_demo.py` · Script: [`DEMO_SCRIPT.md`](DEMO_SCRIPT.md)

![Bolna Voice-Ops Console Overview](artifacts/screenshots/overview_desktop.png)

![Incident Detail: Single-Writer Config Diff](artifacts/screenshots/incidents_desktop.png)

![Held-Out Latency Histogram and Canary Rollback Chart](artifacts/screenshots/incidents_canary.png)

## Live Gemini Run (`run_live_gemini_01`, `MEASURED` Tokens)

Models: `gemini-3.5-flash-lite` (clustering, clear RCA, semantic judge) and `gemini-3-flash-preview` (diff proposals; Google retired `2.5-*` for new keys).

- **Usage:** `10` calls, `0` schema retries, `21,817` tokens (`10,964` in, `0` cached, `3,453` out, `7,400` thoughts), `~$0.0309` est. USD, `134.4s` wall clock.
- **Failure caught (`cmp_bfsi_collections`):** the semantic judge (`gemini-3.5-flash-lite`, `1.29s`, `~$0.000091`) flagged `"salary aane pe dekhta hoon"` and `"karenge sir, thoda time dijiye"`, blocking auto-ship (`AWAITING_HUMAN`).
- **Real failure found (`cmp_dealer_ambiguous`):** `gemini-3-flash-preview` reported `conf=0.90` on ambiguous noise (mock scored `0.49`). The human gate still paused it before canary.
- **Rollback (`cmp_usedcar_inspect`):** eval passed at `-82.1%`, then the 10% canary tripped repeat and success thresholds and reverted to `v1.0`.

**Latency trade-off and mitigations:** Sequential calls took `134.4s`, dominated by a `71.7s` tail on `fix:cmp_dealer_ambiguous` and `3,968` thinking tokens on `fix:cmp_usedcar_inspect`. In production this runs async post-call, never on the live PSTN path. To cut wall clock to `<20s`: run independent clusters in parallel, keep low-risk diffs on the flash tier, cap `thinkingBudget`, enforce a 20s per-call timeout with fallback, and enable prompt caching once static runbooks pass 1,024 tokens.

## Run Locally in Under 5 Minutes

```bash
git clone https://github.com/sohamukute/bolna-voice-ops-autopilot.git
cd bolna-voice-ops-autopilot
pip install -e ".[dev]"

# Lint + 21 tests (includes webhook idempotency, zero label leakage, artifact isolation)
ruff check src tests && pytest -v

# Seed 5,400 calls, run closed loop + fault drills + 7-way ablations + launch console
./scripts/run_demo.sh
# -> http://127.0.0.1:8000
```

Headless: `python3 -m voiceops.cli demo --no-serve` | Docker: `docker compose up --build` | 90s walkthrough: [`DEMO_SCRIPT.md`](DEMO_SCRIPT.md)

## Bolna-Shaped Webhook Ingestion

`POST /api/webhooks/bolna` mirrors Bolna's execution webhook fields (`id`, `status`, `termination_reason`, `conversation_duration`, `created_at`, `summary`, `extracted_data`, `node_extracted_data`, `telephony_data`, `total_cost`, `cost_breakdown`, `latency_data`, `transcript`). Non-terminal states (`scheduled`, `queued`, `in-progress`) are ignored; terminal payloads are deduplicated on `id`, PII-redacted, and scanned for prompt injections and vague Hinglish promises before writing to SQLite.

```bash
curl -s -X POST http://127.0.0.1:8000/api/webhooks/bolna \
  -H 'Content-Type: application/json' \
  -d @examples/bolna_webhook_sample.json | python3 -m json.tool
```

Running it twice returns `"idempotent_duplicate": true`. Payload sample: [`examples/bolna_webhook_sample.json`](examples/bolna_webhook_sample.json).

## Architecture (Code Owns State; LLMs Propose)

```text
Bolna Webhook / 5,400 SYNTHETIC Calls (detect 3,060 | eval 1,440 | canary 900)
  -> SQL + trailing 35% drift detector + PII/injection sanitizer   (0 LLM tokens)
  -> Read-only cluster & dedup                                     (small model)
  -> Ambiguity-gated RCA                                           (strong only if complex; conf < 0.65 -> human)
  -> Single-writer config diff                                     (SQLite fencing token; v1.0 -> v1.1-draft)
  -> Clean-context verifier                                        (zero RCA history; replay first, semantic judge second)
  -> Risk-tiered release gate                                      (LOW -> 10% canary/rollback; policy/vendor/overlap -> human)
```

## Benchmark Results (`run_showcase_01`, `SYNTHETIC` / `mock`)

| Metric | Result | Notes |
|---|---|---|
| Detector (`n=18` campaigns) | `TP=12, FP=1, FN=1, TN=4` | Recall `92.3%` (95% CI `66.7-98.6%`), FA `20.0%` (`3.6-62.5%`), `0` tokens, `~120-240 ms` |
| Shared-outage dedup | `1` merged | `cmp_lead_qual_hi -> cmp_cod_south` saved duplicate RCA and diff |
| Semantic judge (`FM-3.3`) | `cmp_bfsi_collections` blocked | Caught uncovered Hinglish hedges missed by regex |
| Uncertainty gate | `cmp_dealer_ambiguous` (`0.49`) | Escalated without inventing a diff |
| Noise suppression | `cmp_ctrl_noisy_street` (`FP`) | Classified as `ASR_LOW_SNR`, no patch generated |
| Canary rollback (`FM-3.2`) | `cmp_usedcar_inspect` reverted | `repeat=0.46 > 0.20`, `success=0.54 < 0.70` -> `v1.0` |
| Sanitizer & drills | `22` injections, `13` checkpoints | `16` PII turns redacted; crash/resume saved `7,250` tokens |
| Cost (`ESTIMATED`) | `37,911` tok / `$0.1377` | `$0.0153`/verified fix; `0.0%` cache hit (`<1,024` tok prefixes) |
| Time saved (`ESTIMATED`) | `176-503 min`/batch (`base 327m`) | Subtracts gate and FA triage tax; `~3.7` batches vs `~20h` build |

## 7-Way Ablation Matrix (No Composite Score)

| Variant | Recall | FA | Clusters | Dedup | Verified | Hedge Catch | Tokens | Cost EST. |
|---|---|---|---:|---:|---:|---:|---:|---:|
| `full_autopilot` | `12/13` | `1/5` | 12 | 1 | 9 | 1 | 37,911 | `$0.13767` |
| `rules_only` | `12/13` | `1/5` | 13 | 0 | 0 | 0 | **0** | **`$0.00000`** |
| `no_cluster_dedup` | `12/13` | `1/5` | 13 | 0 | 10 | 1 | 41,171 | `$0.15373` |
| `no_clean_verifier` | `12/13` | `1/5` | 12 | 1 | 0 | 0 | 36,204 | `$0.13746` |
| `strong_model_everywhere` | `12/13` | `1/5` | 12 | 1 | 9 | 1 | 40,060 | `$0.21333` |
| `no_budget_governor` *(sim)* | N/A | N/A | 0 | 0 | 0 | 0 | 29,500 | `$0.07380` |
| `single_agent_equal_cap` | `9/13` | `1/5` | 10 | 0 | 0 | 0 | 25,370 | `$0.07049` |

SQL rules match detection recall at `$0`. Tokens earn their keep on outage dedup, semantic hedge catches, uncertainty escalation, and leak-free held-out checks.

## Bolna-Scale Cost Projection (`ESTIMATED`)

Assumes `1,100` tokens/call for naive per-call LLM scanning (`$0.15/1M` small, `$1.60/1M` strong). SQL aggregation runs at `0` LLM tokens (database compute excluded). Cohort sensitivity varies anomalous cohort rate (`0.001%`, `0.003%`, `0.01%`) and per-cohort agent cost (`$0.015` compact floor vs `$0.050` larger multi-k runbook prompts, uncached).

| Daily Calls | Naive Small / Call | Naive Strong / Call | 0.001% (@ $0.015) | 0.003% Base (@ $0.015) | 0.01% (@ $0.015) | 0.003% (@ $0.050) | 0.01% (@ $0.050) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 100,000 | `$16.50/d` | `$176.00/d` | 1 (`$0.01`) | 3 (`$0.04`) | 10 (`$0.15`) | `$0.15` | `$0.50` |
| 500,000 | `$82.50/d` | `$880.00/d` | 5 (`$0.07`) | 15 (`$0.22`) | 50 (`$0.75`) | `$0.75` | `$2.50` |
| 1,500,000 | `$247.50/d` | `$2,640.00/d` | 15 (`$0.22`) | 45 (`$0.67`) | 150 (`$2.25`) | `$2.25` | `$7.50` |

## Limitations & What Is Not Automated

- **Synthetic data:** Transition probabilities in `simulator.py` are synthetic (strictly leak-free, zero `ground_truth_failure` reads). No live production Bolna calls were run.
- **Wide CIs:** `n=13` anomalies and `n=5` controls produce wide 95% Wilson CIs, reported alongside every rate.
- **Subtle misses:** `cmp_recruit_subtle` (~4-6% ASR errors) stays below conservative thresholds (`FN=1`).
- **0% cache hit:** Prompts are ~320-480 tokens, below provider 1,024-token cache minimums.
- **Human-only by design:** Collections PTP policy, primary ASR/LLM vendor swaps, low-confidence `<0.65` alerts, and overlapping partial fixes.

## Files & Sources

- **Artifacts:** [`DEMO_SCRIPT.md`](DEMO_SCRIPT.md) · [`AUDIT.md`](AUDIT.md) · [`artifacts/live_gemini_run.md`](artifacts/live_gemini_run.md) · [`artifacts/metrics_report.md`](artifacts/metrics_report.md) · [`artifacts/transcript.md`](artifacts/transcript.md) · [`artifacts/dm_draft.md`](artifacts/dm_draft.md)
- **Docs:** [Bolna RootCauseClaude](https://www.bolna.ai/blog/ai-root-cause-analysis-production-debugging) · [Bolna Orchestration](https://www.bolna.ai/blog/orchestration-is-the-product) · [MAST (arXiv:2503.13657v2)](https://arxiv.org/abs/2503.13657v2) · [Scaling Agent Systems (arXiv:2512.08296)](https://arxiv.org/abs/2512.08296) · [Anthropic Context Engineering](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents) · [Cognition Multi-Agents](https://cognition.com/blog/multi-agents-working)

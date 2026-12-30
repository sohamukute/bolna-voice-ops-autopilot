# Evaluation & Metrics Report — Bolna Voice-Ops Autopilot (v2)

> **Run ID:** `run_showcase_01` | **Data:** `SYNTHETIC` (`seed=42`, 5,400 calls) | **Provider:** `mock` | **Costs:** `ESTIMATED` | **Simulator:** leak-free observable fields only (`SYNTHETIC_SIM`)

## 1. Detector Confusion Matrix (SQL + Trailing 35% Drift, 0 LLM Tokens)
- **Campaigns scanned:** 18 (`13` true anomalies, `5` controls incl. adversarial & clean-but-weird)
- **Confusion matrix:** `TP=12`, `FP=1`, `FN=1`, `TN=4`
- **Recall:** `12/13 (92.3%, 95% CI 66.7–98.6%)`
- **False-alarm rate:** `1/5 (20.0%, 95% CI 3.6–62.5%)`
- **Precision:** `12/13 (92.3%, 95% CI 66.7–98.6%)`
- **Detection latency:** `242.22 ms` | **LLM tokens:** `0`
- **PII & safety scan (deterministic):** `22` adversarial caller turns flagged/neutralized, `16` turns PII-redacted

## 2. Per-Campaign Scorecard (All 18 Campaigns — Incl. Misses, Noise, Merges & Uncertainty)
| Campaign | Profile | Cls | n | Window | TTD ms | RCA OK? | Conf | Verifier | Target Δ | Lat Δ ms | Canary | Tok | Cost EST. |
|---|---|---|---:|---|---:|---|---:|---|---:|---:|---|---:|---:|
| `cmp_adv_injection` | adversarial | **TN** | 170 | — | — | — | — | — | — | — | `—` | 0 | $0.00000 |
| `cmp_bfsi_collections` | canonical | **TP** | 170 | full | 95.0 | YES | 0.74 | BLOCKED | -66.7% | +0 | `AWAITING_HUMAN` | 4,333 | $0.01832 |
| `cmp_cod_north` | canonical | **TP** | 170 | full | 103.1 | YES | 0.84 | PASS | -78.6% | +0 | `AUTO_CANARY` | 3,625 | $0.00992 |
| `cmp_cod_south` | duplicate_outage | **TP** | 170 | full | 112.0 | YES | 0.87 | PASS | -95.2% | -1433 | `AWAITING_HUMAN` | 3,489 | $0.01672 |
| `cmp_ctrl_b2b_hold` | weird_b2b | **TN** | 170 | — | — | — | — | — | — | — | `—` | 0 | $0.00000 |
| `cmp_ctrl_noisy_street` | weird_noisy | **FP** | 170 | full | 128.8 | SUPPRESSED | 0.58 | — | — | — | `SUPPRESSED_NOISE` | 1,968 | $0.00696 |
| `cmp_ctrl_reminder_hi` | clean | **TN** | 170 | — | — | — | — | — | — | — | `—` | 0 | $0.00000 |
| `cmp_ctrl_support_en` | clean | **TN** | 170 | — | — | — | — | — | — | — | `—` | 0 | $0.00000 |
| `cmp_dealer_ambiguous` | ambiguous | **TP** | 170 | full | 152.7 | YES | 0.49 | — | — | — | `ESCALATED_UNCERTAIN` | 1,971 | $0.00702 |
| `cmp_ecom_delivery` | canonical | **TP** | 170 | full | 161.1 | YES | 0.84 | PASS | -80.0% | -1252 | `AUTO_CANARY` | 3,006 | $0.00906 |
| `cmp_homehelp_activate` | canonical | **TP** | 170 | full | 171.5 | YES | 0.84 | PASS | -82.6% | +28 | `AUTO_CANARY` | 2,920 | $0.00835 |
| `cmp_lead_qual_hi` | duplicate_outage | **TP** | 170 | full | 180.4 | MERGED→cmp_cod_south | — | MERGED | — | — | `MERGED` | 0 | $0.00000 |
| `cmp_logistics_kyc` | canonical | **TP** | 170 | full | 191.1 | YES | 0.84 | PASS | -91.7% | +0 | `AUTO_CANARY` | 2,923 | $0.00836 |
| `cmp_nbfc_multi` | overlap | **TP** | 170 | full | 202.8 | YES | 0.74 | PASS | -95.5% | +0 | `AWAITING_HUMAN` | 4,147 | $0.01821 |
| `cmp_onboarding_drift` | drift | **TP** | 170 | full | 211.5 | YES | 0.84 | PASS | -81.0% | -1306 | `AUTO_CANARY` | 3,019 | $0.00909 |
| `cmp_recruit_subtle` | subtle | **FN** | 170 | — | — | — | — | — | — | — | `—` | 0 | $0.00000 |
| `cmp_renewal_multi` | overlap | **TP** | 170 | full | 228.3 | YES | 0.74 | PASS | -91.7% | -1314 | `AWAITING_HUMAN` | 3,554 | $0.01713 |
| `cmp_usedcar_inspect` | canonical | **TP** | 170 | full | 238.1 | YES | 0.84 | PASS | -82.1% | +173 | `ROLLED_BACK` | 2,956 | $0.00852 |

## 3. 7-Way Ablation Matrix (No Composite Score, Zero Hardcoded Penalties)
| Variant | Recall | False Alarms | Clusters | Dedup | Strong RCAs | Verified | Hedge Caught | Esc/Supp | Rollbacks | Tokens | Cost EST. | $/Verified |
|---|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|
| `full_autopilot` | 12/13 | 1/5 | 12 | 1 | 6/12 | 9 | 1 | 2 | 1 | 37,911 | $0.13767 | $0.01530 |
| `rules_only` | 12/13 | 1/5 | 13 | 0 | 0/0 | 0 | 0 | 0 | 0 | 0 | $0.00000 | — |
| `no_cluster_dedup` | 12/13 | 1/5 | 13 | 0 | 7/13 | 10 | 1 | 2 | 1 | 41,171 | $0.15373 | $0.01537 |
| `no_clean_verifier` | 12/13 | 1/5 | 12 | 1 | 6/12 | 0 | 0 | 2 | 1 | 36,204 | $0.13746 | — |
| `strong_model_everywhere` | 12/13 | 1/5 | 12 | 1 | 12/12 | 9 | 1 | 2 | 1 | 40,060 | $0.21333 | $0.02370 |
| `no_budget_governor` | N/A | N/A | 0 | 0 | 0/0 | 0 | 0 | 0 | 0 | 29,500 | $0.07380 | — |
| `single_agent_equal_cap` | 9/13 | 1/5 | 10 | 0 | 18/18 | 0 | 0 | 0 | 0 | 25,370 | $0.07049 | — |

**Takeaway:** SQL rules achieve identical detection recall at $0 (0 LLM tokens). Agents earn tokens downstream: deduplicating shared outages, flagging subtle semantic hedges that bypass regex guards, escalating ambiguous evidence instead of inventing diffs, and verifying fixes on leak-free held-out splits.

## 4. Token & Cost Ledger (`ESTIMATED`)
- **Formula:** `cost = (uncached_in*p_in + cached_in*p_cached + cache_write*p_write + out*p_out + reasoning*p_reas) / 1e6`
- **KV cache minimum enforced:** `1024` tokens (short ~320–480 tok prefixes honestly show **`0.0%`** cache hit instead of faking discounts below provider thresholds).
- **Total tokens:** `37,911` (`in=21,499`, `cached=0`, `out=11,272`, `reasoning=5,140`, `tools=71`, `retries=1`)
- **Total cost (`ESTIMATED`):** `$0.137668` (`$0.010590`/incident, `$0.015296`/verified fix)

| Agent | Calls | Models | Input | Cached | Out | Reasoning | Tools | Retries | Cost USD EST. |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|
| `cluster` | 12 | gemini-2.5-flash-lite | 4636 | 0 | 2614 | 0 | 24 | 1 | $0.001508 |
| `fix_proposal` | 10 | gemini-2.5-pro | 6050 | 0 | 5337 | 2900 | 20 | 0 | $0.089933 |
| `rca` | 12 | gemini-2.5-flash-lite, gemini-2.5-pro | 9337 | 0 | 3217 | 2240 | 24 | 0 | $0.046038 |
| `verifier` | 3 | gemini-2.5-flash-lite | 1476 | 0 | 104 | 0 | 3 | 0 | $0.000189 |

## 5. Bolna-Scale Daily Cost Projection (`ESTIMATED`)
Assumes `1,100` tokens/call for naive per-call LLM scanning (`$0.15/1M` small, `$1.60/1M` strong). SQL detector runs at `0` LLM tokens (database compute excluded). Sensitivity covers `0.001%`, `0.003%`, and `0.01%` anomalous cohort rates at `$0.015`/cohort (compact floor) and `$0.050`/cohort (multi-k runbook prompts).

| Daily Calls | Naive Small / Call | Naive Strong / Call | 0.001% Cohorts (@ $0.015) | 0.003% Base (@ $0.015) | 0.01% High (@ $0.015) | 0.003% (@ $0.050) | 0.01% (@ $0.050) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 100,000 | $16.50/d | $176.00/d | 1 ($0.01) | 3 (**$0.04**) | 10 ($0.15) | $0.15 | $0.50 |
| 500,000 | $82.50/d | $880.00/d | 5 ($0.07) | 15 (**$0.22**) | 50 ($0.75) | $0.75 | $2.50 |
| 1,500,000 | $247.50/d | $2,640.00/d | 15 ($0.22) | 45 (**$0.67**) | 150 ($2.25) | $2.25 | $7.50 |

## 6. Time-Saved Sensitivity Range (`ESTIMATED`, Build/Maintain Payback Included)
> Assumes `~20 hrs` one-time harness build & ongoing threshold tuning.

| Scenario | Manual min/inc | Manual Total | Human Gate Tax | FA Triage Tax | Net Saved/batch | Est. Payback (batches) |
|---|---:|---:|---:|---:|---:|---:|
| `conservative` | 18m | 216m | 30m | 10m | **176m** | 6.8 |
| `base` | 30m | 360m | 25m | 8m | **327m** | 3.7 |
| `high_complexity` | 45m | 540m | 25m | 12m | **503m** | 2.4 |

## 7. Fault-Injection & Resilience Drills
- **`checkpoint_resume`:** `{"crashed_after_cluster": true, "resumed_status": "completed", "skipped_from_checkpoint": 13, "remaining_stages_tokens": 30661, "saved_tokens_vs_full_rerun": 7250}`
- **`loop_halt`:** `{"status": "halted_budget", "faults_caught": ["prompt_injection_neutralized:22_turns", "budget_halt:no_progress_window"]}`

## 8. MAST Events Caught & Resolved
- **`FM-1.1`** (system_design, `detector`): Neutralized 22 adversarial caller turn(s) containing prompt-injection directives (redacted PII & stripped role tags before LLM ingestion). → *Zero config mutation or auto-approval triggered; untrusted data isolated.*
- **`FM-1.1`** (system_design, `cluster`): Schema validation failed on field(s) ['ambiguity_score']: Input should be less than or equal to 1 → *Field-level retry #1 repairing only ['ambiguity_score'] (prefix preserved, zero full-run restart).*
- **`FM-1.2`** (system_design, `fix_proposal`): Blocked parallel writer conflict: Resource 'workflow_config:cmp_bfsi_collections' locked by fix_proposal (run=run_showcase_01, fence=1) → *SQLite fencing-token lease preserved single-writer invariant.*
- **`FM-3.3`** (task_verification, `verifier`): Semantic judge caught uncovered Hinglish hedges on cmp_bfsi_collections: ['karenge sir, thoda time dijiye', 'salary aane pe dekhta hoon'] → *Blocked auto-ship; escalated draft to human policy review.*
- **`FM-3.2`** (task_verification, `release`): Canary regression on cmp_usedcar_inspect: repeat_request_rate=0.46 > 0.2; success_rate=0.540 < 0.700 → *Auto-rolled back draft v1.1-draft; immutable v1.0 preserved.*

## 9. Known Limitations & Honest Failure Cases
- **Synthetic data & mock LLM:** Call traces, latencies, and transition probabilities are synthetic (`SYNTHETIC_SIM`); no live production Bolna calls were tested.
- **Small campaign count for detector CIs:** Even with 18 campaigns (`n=13` anomalies, `n=5` controls), Wilson 95% CIs on recall and false-alarm rate remain wide — noted explicitly everywhere instead of claiming `100%` or `0%`.
- **Subtle partial outages missed:** `cmp_recruit_subtle` (~6% ASR errors) stays below the conservative threshold (`FN=1`) to avoid paging ops on ambient noise.
- **Prefix caching honest at 0%:** Compact prompts (~320–480 tok) stay below provider 1,024-token KV cache minimums; real multi-k runbook prompts unlock caching.
- **Partial overlapping fixes:** On `cmp_renewal_multi`, single-patch mitigation fixes provider degradation first while leaving residual short-reply friction.
- **Uncovered Hinglish hedges:** Static phrase guards miss novel phrasing (`'salary aane pe dekhta hoon'`); the clean-context semantic judge caught it and blocked auto-ship.

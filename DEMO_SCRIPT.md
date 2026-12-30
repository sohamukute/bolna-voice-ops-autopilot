# 90-Second Demo Script (Bolna Voice-Ops Autopilot)

Prep: run `./scripts/run_demo.sh` and open `http://127.0.0.1:8000` in a `1440x900` window with bookmarks bar hidden. Start recording.

## 0-10s: Problem
- **Screen:** `Overview` tab (top strip and confusion matrix visible).
- **Say:** "Bolna already ships RootCauseClaude for read-only Slack RCA. I built the next step downstream: turning voice-call anomalies into verified, reversible config diffs without blowing up token budgets or shipping silent regressions."

## 10-30s: Incident detected (0 LLM tokens)
- **Screen:** Stay on `Overview`. Point at the confusion matrix (`TP=12, FP=1, FN=1, TN=4`), Action Queue, and 18-campaign scorecard (`cmp_lead_qual_hi -> merged`, `cmp_recruit_subtle -> FN`, `cmp_adv_injection -> 22 neutralized`).
- **Say:** "Across 5,400 synthetic calls and 18 messy campaigns, the SQL and trailing-drift detector runs at zero LLM tokens in about 120 ms. It merges a duplicate ASR outage into one incident, neutralizes 22 prompt injections, and misses one subtle outage on purpose rather than paging on noise."

## 30-50s: RCA and config diff
- **Screen:** Click `Incidents`, then click `cmp_usedcar_inspect` in the left rail (keep PR diff header and diff visible).
- **Say:** "Here is a barge-in spike on a used-car inspection campaign. Ambiguity gating routes clear cases to a small model, then a single-writer lock with a SQLite fencing token produces a versioned diff from immutable `v1.0` to `v1.1-draft`, never mutating prod directly."

## 50-70s: Eval and canary rollback
- **Screen:** Scroll slightly on `cmp_usedcar_inspect` to show the held-out replay latency histogram and the 10-bucket canary guardrail chart rolling back to `v1.0`. Briefly click `cmp_bfsi_collections` to flash the blocked semantic judge alert.
- **Say:** "A clean-context verifier replays held-out calls with zero RCA history. On `cmp_usedcar_inspect`, eval passed at minus 82 percent, then the 10 percent canary tripped repeat and success guardrails and auto-rolled back to `v1.0`. On `cmp_bfsi_collections`, the semantic judge caught Hinglish deferral hedges like 'salary aane pe dekhta hoon' that regex missed and blocked auto-ship."

## 70-90s: Token ledger and human gate
- **Screen:** Click `Cost & Tokens` (waterfall + Bolna-scale projection table), then click `Incidents` -> `cmp_nbfc_multi` or `Overview` Action Queue showing `If Approved` / `If Rejected`.
- **Say:** "The mock benchmark cost 37,911 tokens or about 14 cents, with zero faked cache discount below 1,024 tokens. A live Gemini run used 21,817 measured tokens, about 3 cents, and revealed real overconfidence on ambiguous noise, which the human gate still blocked. High-risk policy and vendor swaps stay human-only."

Stop recording. Upload unlisted (Loom / YouTube / Drive), replace `[ADD_90S_VIDEO_LINK]` in `artifacts/dm_draft.md`, and send.

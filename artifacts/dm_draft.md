Hi Prabal, skipping the resume as asked.
Since Bolna already ships RootCauseClaude for read-only Slack RCA, I built Bolna Voice-Ops Autopilot to close the loop from detection to verified, canary-gated config diffs.

Repo: https://github.com/sohamukute/bolna-voice-ops-autopilot
Demo video / transcript: https://github.com/sohamukute/bolna-voice-ops-autopilot/blob/main/artifacts/demo_walkthrough.mp4 (captioned 61s walkthrough; redacted trace in artifacts/transcript.md)
Tokens & cost: Live Gemini (MEASURED, 3 campaigns, 10 calls, 0 retries): 21,817 tokens (incl. 7,400 thoughts), ~$0.0309 EST., 134.4s. Mock benchmark (ESTIMATED, 18 campaigns, 13 incidents): 37,911 tokens, ~$0.1377 EST., 0% cache hit (<1,024 tok prefixes).

5-line summary:
1. Built a closed-loop ops pipeline downstream of RootCauseClaude on 5,400 synthetic calls across 18 campaigns. The SQL detector runs at 0 LLM tokens in 242 ms (TP=12, FP=1, FN=1, TN=4, recall 92%, 95% CI 67-99%) and merged 1 duplicate ASR outage into one RCA.
2. Paused 5 items at explicit human gates with 0 mid-loop interventions. Collections PTP policy, primary ASR failover, overlapping multi-cause fixes, and low-confidence noise wait for sign-off instead of auto-shipping.
3. Live Gemini caught subtle Hinglish hedges ('salary aane pe dekhta hoon') via the clean-context judge, while staying overconfident (0.90 vs mock 0.49) on ambiguous noise. Fault drills verified single-field retry, fencing-token conflict block, loop halt at window=3, 13 skipped resume checkpoints, 22 neutralized prompt injections, and canary rollback to v1.0.
4. Kept collections policy, vendor swaps, ambiguous alerts (<0.65 confidence), and overlapping patches human-only. Code owns routing, budgets, locks, sanitization, and rollback so LLMs only propose diffs.
5. Estimated net time saved is 176 to 503 min/batch (base 327 min, ~3.7 batches to pay back a ~20 hr build after gate and false-alarm triage time). The 7-way ablation shows SQL rules match detection at $0, so tokens are spent only on dedup, hedge catches, and held-out checks.

Happy to walk through it live if useful. Soham

Hi Prabal — skipping the resume as asked.

Since Bolna already ships RootCauseClaude for read-only Slack RCA, I built **Bolna Voice-Ops Autopilot** to close the loop behind it: dynamic SQL/drift detection (0 tokens) → shared-outage dedup → ambiguity-gated RCA → single-writer config diff → leak-free held-out replay + semantic judge → canary/rollback gate.

- **Repo / transcript / audit:** https://github.com/sohamukute/bolna-voice-ops-autopilot (`AUDIT.md`, `artifacts/metrics_report.md`, `artifacts/live_gemini_run.md`, `artifacts/transcript.md`)
- **Token usage / cost:**
  - Full 18-campaign reproducible benchmark (`mock` / `ESTIMATED`): `37,911` tokens (`~$0.1377` across `13` incidents, `1` merged; `0%` cache hit honestly reported because prefixes `<1,024` tok)
  - Live Gemini 3-campaign trace (`gemini-3.5-flash-lite` + `gemini-3-flash-preview`, **`MEASURED`** tokens): `10` calls, `0` retries, **`21,817` tokens** (`in=10,964`, `out=3,453`, `thoughts=7,400`), `~$0.0309` EST. (`134.4s` — surfaced real LLM overconfidence `conf=0.90` on ambiguous noise + live judge catch of subtle Hinglish hedges!)

**5-line summary:**
1. Built & ran Bolna Voice-Ops Autopilot v2 on 5,400 synthetic calls across 18 messy campaigns (overlaps, drift, duplicate ASR outage, subtle blip, ambiguous noise, prompt injection, clean-but-weird controls): SQL detector (0 tok, 118.53 ms) hit TP=12/FP=1/FN=1/TN=4 (recall 92%, 95% CI 67–99%), merged 1 duplicate outage into 1 RCA, and ran at 37,911 tok (~$0.1377 EST.; 0% cache hit honestly reported because prefixes <1,024 tok).
2. I intervened 5 times via explicit human gates (0 mid-loop interventions): RBI-sensitive PTP policy (flagged by semantic judge), overlapping multi-cause fix, primary ASR vendor failover, and low-confidence ambiguous noise (conf 0.49 < 0.65) paused for sign-off instead of auto-shipping.
3. What broke & how code caught it: subtle Hinglish hedges ('salary aane pe dekhta hoon') bypassed regexes and were caught by the clean-context judge (FM-3.3); injected schema error repaired via single-field retry (FM-1.1); competing writer blocked by fencing token (FM-1.2); loop drill halted at window=3 (FM-1.3); crash/resume drill verified (13 steps skipped, saving 7250 tok); 22 prompt-injection caller turns neutralized; and canary regression auto-rolled back to immutable v1.0 (FM-3.2).
4. Deliberately NOT automated: collections PTP policy, primary ASR/LLM vendor swaps, low-confidence (<0.65) ambiguous alerts, overlapping partial fixes, and multi-agent chat swarms — code owns routing, budgets, locks, safety sanitization, and rollback (LLMs propose; code disposes).
5. Time saved (ESTIMATED sensitivity range, incl. FA triage tax & human gates): ~176m (conservative, 18m/inc) to ~503m (high complexity, 45m/inc), base ~327m/batch (payback ~3.7 batches vs ~20 hr build); 7-way ablation shows SQL rules match detection at $0 while agents earn tokens on dedup, semantic hedge catches, and held-out verification.

Included an honest `AUDIT.md` listing where v1 was weak (label leakage, small denominators, rigged baseline score) and a 7-way ablation showing where deterministic `$0` rules already win. Happy to walk through it live.
— Soham

# Redacted Session Transcript — `run_showcase_01`

> `SYNTHETIC` | Provider: `mock` | Cost: `$0.137668` (`ESTIMATED`) | PII & prompt-injections sanitized deterministically.

## Stage 1 — SQL Detector (`242.22 ms`, `0` LLM tokens)
- `TP=12`, `FP=1`, `FN=1`, `TN=4` | Recall `12/13 (92.3%, 95% CI 66.7–98.6%)` | FA `1/5 (20.0%, 95% CI 3.6–62.5%)`
- Adversarial turns flagged/neutralized: `22` | PII-redacted caller turns: `16`

## Campaign `cmp_bfsi_collections` — `vague_promise_commitment` (merged: `['cmp_bfsi_collections']`)
- **Detector:** `vague_promise_commitment_spike` obs=0.3059 base=0.0 z=20.39
- **RCA (strong, conf=0.74):** vague_promise_guard_enabled=false books tentative hedges as hard commitment_confirmed=true. OVERLAPPING SECONDARY SIGNAL DETECTED: wrong_extraction — single patch may leave residual friction.
  - *Diagnostic rejected_hypotheses:* ASR failure ruled out: provider_error_rate < 1% and transcripts readable., Numeric extraction ruled out: EMI amount matches expected.
- **Single-writer diff (fence=2, risk=HIGH):** Add Hinglish/English vague-promise guard on PTP extraction (partial list)
```diff
--- cmp_bfsi_collections@v1.0 (published)
+++ cmp_bfsi_collections@v1.1-draft (draft)
@@ -1,6 +1,6 @@
 {
   "campaign_id": "cmp_bfsi_collections",
-  "version": "v1.0",
-  "status": "published",
+  "version": "v1.1-draft",
+  "status": "draft",
   "primary_language": "hi-en",
   "asr_provider": "sarvam-saaras-v2",
@@ -23,6 +23,12 @@
   "relative_date_parser_mode": "naive",
   "indian_numeral_normalizer": false,
-  "vague_promise_guard_enabled": false,
-  "vague_promise_phrases": [],
-  "system_prompt_snippet": "Record promise-to-pay date and amount for overdue EMI."
+  "vague_promise_guard_enabled": true,
+  "vague_promise_phrases": [
+    "dekhte hain",
+    "try karunga",
+    "shayad",
+    "let me check",
+    "dekh ke batata hoon"
+  ],
+  "system_prompt_snippet": "Never book commitment_confirmed=true on tentative hedges ('dekhte hain','try karunga','shayad'); ask for an explicit date and payment confirmation."
 }
```
- **Clean-context verifier:** pass=False Δ=66.7% lat_Δ=+0.0ms judge=True (passed=False)
- **Release gate:** `AWAITING_HUMAN` — Clean-context verifier flagged blockers: llm_semantic_judge_uncovered_hedges. Semantic judge note: Semantic gap caught: draft phrase list misses subtle Hinglish hedges ['karenge sir, thoda time dijiye', 'salary aane pe dekhta hoon']; require human policy expansion.

## Campaign `cmp_cod_north` — `hinglish_short_reply_miss` (merged: `['cmp_cod_north']`)
- **Detector:** `short_reply_repeat_spike` obs=0.3235 base=0.0 z=17.97
- **RCA (small, conf=0.84):** short_reply_contextual_mode=false with empty allowlist rejects valid closed-question replies ('haan','ji','theek hai').
  - *Diagnostic rejected_hypotheses:* ASR outage ruled out: provider_error_rate < 1.5% and P95 asr_ms normal (~240ms)., TTS interruption ruled out: barge_in_false_cuts near baseline.
- **Single-writer diff (fence=1, risk=LOW):** Enable contextual Hinglish short-reply allowlist after closed questions
```diff
--- cmp_cod_north@v1.0 (published)
+++ cmp_cod_north@v1.1-draft (draft)
@@ -1,6 +1,6 @@
 {
   "campaign_id": "cmp_cod_north",
-  "version": "v1.0",
-  "status": "published",
+  "version": "v1.1-draft",
+  "status": "draft",
   "primary_language": "hi-en",
   "asr_provider": "deepgram-nova2-hi",
@@ -13,6 +13,13 @@
   "barge_in_min_ms": 120,
   "barge_in_aec_guard": false,
-  "short_reply_allowlist": [],
-  "short_reply_contextual_mode": false,
+  "short_reply_allowlist": [
+    "haan",
+    "ji",
+    "theek hai",
+    "sahi hai",
+    "accha",
+    "ji haan"
+  ],
+  "short_reply_contextual_mode": true,
   "tool_timeout_ms": 3500,
   "tool_filler_enabled": false,
@@ -25,4 +32,4 @@
   "vague_promise_guard_enabled": false,
   "vague_promise_phrases": [],
-  "system_prompt_snippet": "Confirm COD order delivery. Wait for full sentence confirmation."
+  "system_prompt_snippet": "Treat 'haan','ji','theek hai','sahi hai','accha' as YES strictly after closed confirmation questions."
 }
```
- **Clean-context verifier:** pass=True Δ=78.6% lat_Δ=+0.0ms judge=True (passed=True)
- **Release gate:** `AUTO_CANARY` — LOW-risk pass (+78.6% target Δ, n=80). Canary 10% healthy (n=50, success=92.0%, P95=962.5ms).

## Campaign `cmp_cod_south` — `provider_degradation` (merged: `['cmp_cod_south', 'cmp_lead_qual_hi']`)
- **Detector:** `provider_error_spike` obs=0.1588 base=0.0088 z=10.0
- **RCA (strong, conf=0.87):** Primary ASR node deepgram-nova2-hi-edge-ap shows 503 overload spikes and P95 >1.3s latency while circuit breaker (0.25 / 1800ms) is too loose to fail over. Merged shared outage cohort: cmp_cod_south, cmp_lead_qual_hi.
  - *Diagnostic rejected_hypotheses:* LLM TTFT regression ruled out: llm_ttft_ms remains healthy (~260ms mean)., Tool webhook latency ruled out: tool_ms P95 normal (~260ms).
- **Single-writer diff (fence=1, risk=MEDIUM):** Fail over degraded edge ASR endpoint & tighten circuit breaker
```diff
--- cmp_cod_south@v1.0 (published)
+++ cmp_cod_south@v1.1-draft (draft)
@@ -1,11 +1,11 @@
 {
   "campaign_id": "cmp_cod_south",
-  "version": "v1.0",
-  "status": "published",
+  "version": "v1.1-draft",
+  "status": "draft",
   "primary_language": "hi-en",
-  "asr_provider": "deepgram-nova2-hi-edge-ap",
+  "asr_provider": "sarvam-saaras-v2",
   "asr_fallback_provider": "sarvam-saaras-v2",
-  "asr_error_rate_circuit_breaker": 0.25,
-  "asr_latency_circuit_breaker_ms": 1800,
+  "asr_error_rate_circuit_breaker": 0.08,
+  "asr_latency_circuit_breaker_ms": 900,
   "llm_model": "gpt-4o-mini",
   "tts_provider": "cartesia-sonic-hi",
```
- **Clean-context verifier:** pass=True Δ=95.2% lat_Δ=-1433.1ms judge=False (passed=None)
- **Release gate:** `AWAITING_HUMAN` — Risk MEDIUM: Primary ASR vendor swap affects traffic SLA, unit cost, and India data residency. Draft paused at human gate prior to canary.

## Campaign `cmp_ctrl_noisy_street` — `barge_in_endpointing` (merged: `['cmp_ctrl_noisy_street']`)
- **Detector:** `barge_in_false_cut_spike` obs=0.1412 base=0.0 z=7.06
- **RCA (strong, conf=0.58):** Likely benign street-noise / low-SNR ambient repeats (ASR_LOW_SNR only, AEC & allowlist already active). No config bug confirmed.
  - *Diagnostic rejected_hypotheses:* Provider outage ruled out: zero 503/timeout error codes., Tool dead-air ruled out: silence_dropoff_rate near clean baseline.
- **Release gate:** `SUPPRESSED_NOISE` — No automated diff generated (RCA confidence=0.58 < 0.65). Likely benign street-noise / low-SNR ambient repeats (ASR_LOW_SNR only, AEC & allowlist already active). No config bug confirmed.

## Campaign `cmp_dealer_ambiguous` — `uncertain_ambiguous` (merged: `['cmp_dealer_ambiguous']`)
- **Detector:** `extraction_mismatch_spike` obs=0.1412 base=0.0235 z=5.35
- **RCA (strong, conf=0.49):** Diffuse, weak signal across extraction and repeat friction with zero dominant hop failure or error code. Insufficient evidence for an automated config diff.
  - *Diagnostic rejected_hypotheses:* Provider outage ruled out: zero 503/timeout error codes., Tool dead-air ruled out: silence_dropoff_rate near clean baseline.
- **Release gate:** `ESCALATED_UNCERTAIN` — No automated diff generated (RCA confidence=0.49 < 0.65). Diffuse, weak signal across extraction and repeat friction with zero dominant hop failure or error code. Insufficient evidence for an automated config diff.

## Campaign `cmp_ecom_delivery` — `tool_latency_silence` (merged: `['cmp_ecom_delivery']`)
- **Detector:** `tool_latency_silence_spike` obs=0.2176 base=0.0 z=14.51
- **RCA (small, conf=0.84):** Webhook latency spikes >2.3s with tool_filler_enabled=false and 4s timeout, exposing callers to dead air.
  - *Diagnostic rejected_hypotheses:* ASR degradation ruled out: asr_ms P95 normal (~240ms) and zero 503 codes., Endpointing cut-off ruled out: barge_in_false_cuts < 2%.
- **Single-writer diff (fence=1, risk=LOW):** Enable latency-masked filler at 850ms & cap webhook timeout at 2000ms
```diff
--- cmp_ecom_delivery@v1.0 (published)
+++ cmp_ecom_delivery@v1.1-draft (draft)
@@ -1,6 +1,6 @@
 {
   "campaign_id": "cmp_ecom_delivery",
-  "version": "v1.0",
-  "status": "published",
+  "version": "v1.1-draft",
+  "status": "draft",
   "primary_language": "hi-en",
   "asr_provider": "deepgram-nova2-hi",
@@ -15,8 +15,8 @@
   "short_reply_allowlist": [],
   "short_reply_contextual_mode": false,
-  "tool_timeout_ms": 4000,
-  "tool_filler_enabled": false,
-  "tool_filler_threshold_ms": 900,
-  "tool_filler_phrase": "Ek second, main abhi check kar raha hoon.",
+  "tool_timeout_ms": 2000,
+  "tool_filler_enabled": true,
+  "tool_filler_threshold_ms": 850,
+  "tool_filler_phrase": "Ek second, main live status check kar raha hoon.",
   "auto_language_detect": false,
   "language_switch_mode": "pinned",
```
- **Clean-context verifier:** pass=True Δ=80.0% lat_Δ=-1251.7ms judge=False (passed=None)
- **Release gate:** `AUTO_CANARY` — LOW-risk pass (+80.0% target Δ, n=80). Canary 10% healthy (n=50, success=94.0%, P95=2183.8ms).

## Campaign `cmp_homehelp_activate` — `language_switch_failure` (merged: `['cmp_homehelp_activate']`)
- **Detector:** `lang_switch_failure_spike` obs=0.3353 base=0.0 z=18.63
- **RCA (small, conf=0.84):** Pinned hi-IN ASR with auto_language_detect=false garbles mid-call English utterances.
  - *Diagnostic rejected_hypotheses:* Endpointing truncation ruled out: barge_in_false_cuts < 2%., Provider outage ruled out: zero 503 errors.
- **Single-writer diff (fence=1, risk=LOW):** Enable streaming auto-language detection & dynamic code-mix ASR
```diff
--- cmp_homehelp_activate@v1.0 (published)
+++ cmp_homehelp_activate@v1.1-draft (draft)
@@ -1,6 +1,6 @@
 {
   "campaign_id": "cmp_homehelp_activate",
-  "version": "v1.0",
-  "status": "published",
+  "version": "v1.1-draft",
+  "status": "draft",
   "primary_language": "hi-IN",
   "asr_provider": "deepgram-nova2-hi",
@@ -19,6 +19,6 @@
   "tool_filler_threshold_ms": 900,
   "tool_filler_phrase": "Ek second, main abhi check kar raha hoon.",
-  "auto_language_detect": false,
-  "language_switch_mode": "pinned",
+  "auto_language_detect": true,
+  "language_switch_mode": "dynamic_code_mix",
   "relative_date_parser_mode": "naive",
   "indian_numeral_normalizer": false,
```
- **Clean-context verifier:** pass=True Δ=82.6% lat_Δ=+28.0ms judge=False (passed=None)
- **Release gate:** `AUTO_CANARY` — LOW-risk pass (+82.6% target Δ, n=80). Canary 10% healthy (n=50, success=86.0%, P95=1149.6ms).

## Campaign `cmp_lead_qual_hi` — DEDUPLICATED into shared outage cluster (`provider_error_spike`)

## Campaign `cmp_logistics_kyc` — `wrong_extraction` (merged: `['cmp_logistics_kyc']`)
- **Detector:** `extraction_mismatch_spike` obs=0.2941 base=0.0235 z=12.3
- **RCA (small, conf=0.84):** Naive relative-date parser misparses Hinglish dates and lacks Indian numeral normalization.
  - *Diagnostic rejected_hypotheses:* Live call drop-off ruled out: silence_dropoff_rate < 1% and repeat rate near baseline., ASR outage ruled out: zero 503 error codes.
- **Single-writer diff (fence=1, risk=LOW):** Enable hinglish_calendar_v2 date parser & Indian numeral normalizer
```diff
--- cmp_logistics_kyc@v1.0 (published)
+++ cmp_logistics_kyc@v1.1-draft (draft)
@@ -1,6 +1,6 @@
 {
   "campaign_id": "cmp_logistics_kyc",
-  "version": "v1.0",
-  "status": "published",
+  "version": "v1.1-draft",
+  "status": "draft",
   "primary_language": "hi-en",
   "asr_provider": "sarvam-saaras-v2",
@@ -21,6 +21,6 @@
   "auto_language_detect": false,
   "language_switch_mode": "pinned",
-  "relative_date_parser_mode": "naive",
-  "indian_numeral_normalizer": false,
+  "relative_date_parser_mode": "hinglish_calendar_v2",
+  "indian_numeral_normalizer": true,
   "vague_promise_guard_enabled": false,
   "vague_promise_phrases": [],
```
- **Clean-context verifier:** pass=True Δ=91.7% lat_Δ=+0.0ms judge=False (passed=None)
- **Release gate:** `AUTO_CANARY` — LOW-risk pass (+91.7% target Δ, n=80). Canary 10% healthy (n=50, success=94.0%, P95=957.8ms).

## Campaign `cmp_nbfc_multi` — `vague_promise_commitment` (merged: `['cmp_nbfc_multi']`)
- **Detector:** `vague_promise_commitment_spike` obs=0.2353 base=0.0 z=15.69
- **RCA (strong, conf=0.74):** vague_promise_guard_enabled=false books tentative hedges as hard commitment_confirmed=true. OVERLAPPING SECONDARY SIGNAL DETECTED: wrong_extraction — single patch may leave residual friction.
  - *Diagnostic rejected_hypotheses:* ASR failure ruled out: provider_error_rate < 1% and transcripts readable., Numeric extraction ruled out: EMI amount matches expected.
- **Single-writer diff (fence=1, risk=HIGH):** Add Hinglish/English vague-promise guard on PTP extraction (partial list)
```diff
--- cmp_nbfc_multi@v1.0 (published)
+++ cmp_nbfc_multi@v1.1-draft (draft)
@@ -1,6 +1,6 @@
 {
   "campaign_id": "cmp_nbfc_multi",
-  "version": "v1.0",
-  "status": "published",
+  "version": "v1.1-draft",
+  "status": "draft",
   "primary_language": "hi-en",
   "asr_provider": "sarvam-saaras-v2",
@@ -23,6 +23,12 @@
   "relative_date_parser_mode": "naive",
   "indian_numeral_normalizer": false,
-  "vague_promise_guard_enabled": false,
-  "vague_promise_phrases": [],
-  "system_prompt_snippet": "You are a polite Bolna voice agent handling Indian enterprise workflows."
+  "vague_promise_guard_enabled": true,
+  "vague_promise_phrases": [
+    "dekhte hain",
+    "try karunga",
+    "shayad",
+    "let me check",
+    "dekh ke batata hoon"
+  ],
+  "system_prompt_snippet": "Never book commitment_confirmed=true on tentative hedges ('dekhte hain','try karunga','shayad'); ask for an explicit date and payment confirmation."
 }
```
- **Clean-context verifier:** pass=True Δ=95.5% lat_Δ=+0.0ms judge=True (passed=True)
- **Release gate:** `AWAITING_HUMAN` — Risk HIGH: RBI-regulated collections Promise-to-Pay (PTP) policy directly governs recovery dialing and revenue reporting. Draft paused at human gate prior to canary.

## Campaign `cmp_onboarding_drift` — `tool_latency_silence` (merged: `['cmp_onboarding_drift']`)
- **Detector:** `tool_latency_silence_spike` obs=0.1 base=0.0 z=6.67
- **RCA (small, conf=0.84):** Webhook latency spikes >2.3s with tool_filler_enabled=false and 4s timeout, exposing callers to dead air.
  - *Diagnostic rejected_hypotheses:* ASR degradation ruled out: asr_ms P95 normal (~240ms) and zero 503 codes., Endpointing cut-off ruled out: barge_in_false_cuts < 2%.
- **Single-writer diff (fence=1, risk=LOW):** Enable latency-masked filler at 850ms & cap webhook timeout at 2000ms
```diff
--- cmp_onboarding_drift@v1.0 (published)
+++ cmp_onboarding_drift@v1.1-draft (draft)
@@ -1,6 +1,6 @@
 {
   "campaign_id": "cmp_onboarding_drift",
-  "version": "v1.0",
-  "status": "published",
+  "version": "v1.1-draft",
+  "status": "draft",
   "primary_language": "hi-en",
   "asr_provider": "deepgram-nova2-hi",
@@ -15,8 +15,8 @@
   "short_reply_allowlist": [],
   "short_reply_contextual_mode": false,
-  "tool_timeout_ms": 4200,
-  "tool_filler_enabled": false,
-  "tool_filler_threshold_ms": 900,
-  "tool_filler_phrase": "Ek second, main abhi check kar raha hoon.",
+  "tool_timeout_ms": 2000,
+  "tool_filler_enabled": true,
+  "tool_filler_threshold_ms": 850,
+  "tool_filler_phrase": "Ek second, main live status check kar raha hoon.",
   "auto_language_detect": false,
   "language_switch_mode": "pinned",
```
- **Clean-context verifier:** pass=True Δ=81.0% lat_Δ=-1305.8ms judge=False (passed=None)
- **Release gate:** `AUTO_CANARY` — LOW-risk pass (+81.0% target Δ, n=80). Canary 10% healthy (n=50, success=94.0%, P95=2274.8ms).

## Campaign `cmp_renewal_multi` — `provider_degradation` (merged: `['cmp_renewal_multi']`)
- **Detector:** `provider_error_spike` obs=0.1882 base=0.0088 z=11.96
- **RCA (strong, conf=0.74):** Primary ASR node deepgram-nova2-hi-edge-ap shows 503 overload spikes and P95 >1.3s latency while circuit breaker (0.25 / 1800ms) is too loose to fail over. OVERLAPPING SECONDARY SIGNAL DETECTED: hinglish_short_reply_miss — single patch may leave residual friction.
  - *Diagnostic rejected_hypotheses:* LLM TTFT regression ruled out: llm_ttft_ms remains healthy (~260ms mean)., Tool webhook latency ruled out: tool_ms P95 normal (~260ms).
- **Single-writer diff (fence=1, risk=MEDIUM):** Fail over degraded edge ASR endpoint & tighten circuit breaker
```diff
--- cmp_renewal_multi@v1.0 (published)
+++ cmp_renewal_multi@v1.1-draft (draft)
@@ -1,11 +1,11 @@
 {
   "campaign_id": "cmp_renewal_multi",
-  "version": "v1.0",
-  "status": "published",
+  "version": "v1.1-draft",
+  "status": "draft",
   "primary_language": "hi-en",
-  "asr_provider": "deepgram-nova2-hi-edge-ap",
+  "asr_provider": "sarvam-saaras-v2",
   "asr_fallback_provider": "sarvam-saaras-v2",
-  "asr_error_rate_circuit_breaker": 0.25,
-  "asr_latency_circuit_breaker_ms": 1800,
+  "asr_error_rate_circuit_breaker": 0.08,
+  "asr_latency_circuit_breaker_ms": 900,
   "llm_model": "gpt-4o-mini",
   "tts_provider": "cartesia-sonic-hi",
```
- **Clean-context verifier:** pass=True Δ=91.7% lat_Δ=-1314.3ms judge=False (passed=None)
- **Release gate:** `AWAITING_HUMAN` — Risk MEDIUM: Primary ASR vendor swap affects traffic SLA, unit cost, and India data residency. Draft paused at human gate prior to canary.

## Campaign `cmp_usedcar_inspect` — `barge_in_endpointing` (merged: `['cmp_usedcar_inspect']`)
- **Detector:** `barge_in_false_cut_spike` obs=0.2882 base=0.0 z=14.41
- **RCA (small, conf=0.84):** 420ms endpointing truncates 600–850ms Hinglish code-switch pauses; 90ms unguarded barge-in flushes TTS on echo.
  - *Diagnostic rejected_hypotheses:* Slow webhook ruled out: tool_ms P95 normal (~260ms)., Language-switch mismatch ruled out: switched_to_language empty.
- **Single-writer diff (fence=1, risk=LOW):** Raise endpointing timeout to 780ms & enable AEC-guarded barge-in (240ms)
```diff
--- cmp_usedcar_inspect@v1.0 (published)
+++ cmp_usedcar_inspect@v1.1-draft (draft)
@@ -1,6 +1,6 @@
 {
   "campaign_id": "cmp_usedcar_inspect",
-  "version": "v1.0",
-  "status": "published",
+  "version": "v1.1-draft",
+  "status": "draft",
   "primary_language": "hi-en",
   "asr_provider": "deepgram-nova2-hi",
@@ -10,7 +10,7 @@
   "llm_model": "gpt-4o-mini",
   "tts_provider": "elevenlabs-flash-v2.5",
-  "endpointing_ms": 420,
-  "barge_in_min_ms": 90,
-  "barge_in_aec_guard": false,
+  "endpointing_ms": 780,
+  "barge_in_min_ms": 240,
+  "barge_in_aec_guard": true,
   "short_reply_allowlist": [],
   "short_reply_contextual_mode": false,
```
- **Clean-context verifier:** pass=True Δ=82.1% lat_Δ=+172.8ms judge=False (passed=None)
- **Release gate:** `ROLLED_BACK` — Canary 10% (n=50) tripped: repeat_request_rate=0.46 > 0.2; success_rate=0.540 < 0.700. Reverted to immutable v1.0.

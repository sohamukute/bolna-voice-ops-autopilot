# Live Gemini API Verification Trace (`MEASURED` Tokens)

> **Run ID:** `run_live_gemini_01` | **Provider:** Live Gemini API (`gemini-3.5-flash-lite` + `gemini-3-flash-preview`) | **Tokens:** `MEASURED` via Google `usageMetadata` | **USD:** `ESTIMATED` from reference rates | **Call Data:** `SYNTHETIC` (`seed=42`)

- **LLM calls completed:** `10` (`0` real schema-repair retries)
- **Wall-clock time:** `134.44 s`
- **Measured tokens:** `21,817` (`in=10,964`, `cached=0`, `out=3,453`, `reasoning/thoughts=7,400`)
- **Estimated USD cost:** `$0.030890`

## Per-Call Measured Ledger
| Step | Agent | Model | In | Cached | Out | Thoughts | Retries | Lat ms | Est. USD |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| `cluster:cmp_bfsi_collections` | cluster | `gemini-3.5-flash-lite` | 946 | 0 | 238 | 0 | 0 | 9423.8 | $0.000190 |
| `cluster:cmp_dealer_ambiguous` | cluster | `gemini-3.5-flash-lite` | 943 | 0 | 208 | 0 | 0 | 1333.5 | $0.000178 |
| `cluster:cmp_usedcar_inspect` | cluster | `gemini-3.5-flash-lite` | 944 | 0 | 208 | 0 | 0 | 985.3 | $0.000178 |
| `rca:cmp_bfsi_collections` | rca | `gemini-3.5-flash-lite` | 1426 | 0 | 383 | 0 | 0 | 5715.6 | $0.000296 |
| `fix:cmp_bfsi_collections` | fix_proposal | `gemini-3-flash-preview` | 1095 | 0 | 745 | 1563 | 0 | 10916.0 | $0.007471 |
| `verify_judge:cmp_bfsi_collections` | verifier | `gemini-3.5-flash-lite` | 702 | 0 | 53 | 0 | 0 | 1286.5 | $0.000091 |
| `rca:cmp_dealer_ambiguous` | rca | `gemini-3.5-flash-lite` | 1431 | 0 | 206 | 0 | 0 | 1756.5 | $0.000226 |
| `fix:cmp_dealer_ambiguous` | fix_proposal | `gemini-3-flash-preview` | 1003 | 0 | 560 | 1869 | 0 | 71676.3 | $0.007789 |
| `rca:cmp_usedcar_inspect` | rca | `gemini-3.5-flash-lite` | 1425 | 0 | 252 | 0 | 0 | 12058.4 | $0.000243 |
| `fix:cmp_usedcar_inspect` | fix_proposal | `gemini-3-flash-preview` | 1049 | 0 | 600 | 3968 | 0 | 17290.1 | $0.014228 |

## Live Gemini Decisions
- **`cmp_bfsi_collections`:** RCA conf=`0.95` (esc=`False`, act=`policy_guard_patch`) -> eval pass=`False` (judge=`False`) -> release=`AWAITING_HUMAN`
- **`cmp_dealer_ambiguous`:** RCA conf=`0.9` (esc=`False`, act=`extraction_parser_patch`) -> eval pass=`True` (judge=`None`) -> release=`AWAITING_HUMAN`
- **`cmp_usedcar_inspect`:** RCA conf=`0.95` (esc=`False`, act=`endpointing_patch`) -> eval pass=`True` (judge=`None`) -> release=`ROLLED_BACK`

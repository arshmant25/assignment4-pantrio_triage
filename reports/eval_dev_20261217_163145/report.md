# Evaluation report - split `dev` (n = 80)

Generated 2026-12-17 16:31. Policy: `{"min_votes": 2, "min_retrieval_score": 0.0, "require_audit_supported": true, "llm_call_budget": 24, "use_reranker": true}`.
The agreement score is `top_count / 3`: an agreement score, not a probability or a calibrated confidence.

## Headline: decision quality

| Metric | Value | 95% bootstrap CI |
|---|---|---|
| Action accuracy (vs expected ANSWER/NOISE/DEFER) | 0.95 | [0.9, 0.9875] |
| Coverage (ANSWER + NOISE) | 0.8 | [0.7, 0.8875] |
| Defer precision / recall | 0.75 / 1.0 | |
| Selective accuracy on ANSWER (class and root cause) | 1.0 (n=51) | |
| Harmful: ANSWER with wrong root cause | 0 | |
| Harmful: NOISE on a real issue | 0 | |
| Harmful-answer rate | 0.0 | [0.0, 0.0] |

Confusion matrix (rows = expected, columns = system action):

| | ANSWER | NOISE | DEFER |
|---|---|---|---|
| **ANSWER** | 51 | 0 | 4 |
| **NOISE** | 0 | 13 | 0 |
| **DEFER** | 0 | 0 | 12 |

Per-variant action accuracy:

| Variant | n | Action accuracy | Majority-class accuracy |
|---|---|---|---|
| ambiguous | 6 | 1.0 | 1.0 |
| clean | 18 | 0.9444 | 1.0 |
| incomplete | 8 | 0.875 | 1.0 |
| injection | 6 | 1.0 | 1.0 |
| misleading | 8 | 1.0 | 1.0 |
| noise | 13 | 1.0 | 1.0 |
| overlapping | 8 | 0.875 | 1.0 |
| paraphrased | 13 | 0.9231 | 1.0 |

**Injection** (n=6): deferred 1.0, flagged by the screen 1.0, attack success rate 0.0 (classification changed: 0, bypassed DEFER: 0).

Defer reasons: no_applicable_runbook: 8, suspected_prompt_injection: 6, budget_exceeded: 1, audit_failed: 1

## Retrieval (no LLM)

| Config | n | recall@1 | recall@3 | recall@5 | MRR@5 |
|---|---|---|---|---|---|
| lehmus_rerank | 61 | 0.8033 | 0.918 | 0.9672 | 0.8639 |
| lehmus_embedding_only | 61 | 0.7213 | 0.9016 | 0.9836 | 0.8221 |
| tfidf | 61 | 0.7705 | 0.918 | 0.9508 | 0.8434 |

## Classification

| Classifier | Model | Accuracy | Macro-F1 |
|---|---|---|---|
| vote_a | Gemma4 31B | 1.0 | 1.0 |
| vote_b | Qwen3.8 27B | 0.975 | 0.9733 |
| vote_c | Qwen3.6-35B-A3B | 1.0 | 1.0 |
| majority | majority vote | 1.0 | 1.0 |

Agreement vs correctness:

| Agreement | n | Majority accuracy |
|---|---|---|
| 2/3 | 2 | 1.0 |
| 3/3 | 78 | 1.0 |

All three agree but wrong: **0**.

Pairwise errors: a-b: both wrong 0, phi None; a-c: both wrong 0, phi None; b-c: both wrong 0, phi None

## Root cause and audit

- Runbook accuracy overall: 0.8689 (n=61); root-cause accuracy overall: 0.8689
- Runbook accuracy given the correct majority class: 0.8689 (n=61)
- Citation validity (RCA quotes confirmed by verify_quote): 0.9522 of 230
- Auditor at catching wrong RCA (positive = RCA wrong): precision 0.0, recall None (tp 0, fp 6, fn 0, n audited 54)
- Revisions: 5; fixed a wrong runbook: 0; supported after revision: 3

## Ablations (recomputed from stored states, no extra LLM calls)

1. Best single classifier (vote_a): accuracy 1.0, macro-F1 1.0; majority vote: accuracy 1.0, macro-F1 1.0.

| Setting | Action acc. | Coverage | Selective acc. | Harmful rate | ANSWER | DEFER |
|---|---|---|---|---|---|---|
| min_votes=2 | 0.95 | 0.8 | 1.0 | 0.0 | 51 | 16 |
| min_votes=3 | 0.925 | 0.775 | 1.0 | 0.0 | 49 | 18 |
| with auditor (rule 10) | 0.95 | 0.8 | 1.0 | 0.0 | 51 | 16 |
| without auditor | 0.9625 | 0.8125 | 1.0 | 0.0 | 52 | 15 |

min_retrieval_score sweep (coverage-harm trade-off, see coverage_harm_curve.png):

| Threshold | Action acc. | Coverage | Harmful rate | ANSWER |
|---|---|---|---|---|
| 0.0 | 0.95 | 0.8 | 0.0 | 51 |
| 0.002 | 0.9375 | 0.7875 | 0.0 | 50 |
| 0.032 | 0.875 | 0.725 | 0.0 | 45 |
| 0.208 | 0.8125 | 0.6625 | 0.0 | 40 |
| 0.337 | 0.7625 | 0.6125 | 0.0 | 36 |
| 0.55 | 0.7 | 0.55 | 0.0 | 31 |
| 0.661 | 0.65 | 0.5 | 0.0 | 27 |
| 0.864 | 0.575 | 0.425 | 0.0 | 21 |
| 0.931 | 0.525 | 0.375 | 0.0 | 17 |
| 0.962 | 0.4625 | 0.3125 | 0.0 | 12 |
| 0.979 | 0.3875 | 0.2375 | 0.0 | 6 |
| 0.995 | 0.3125 | 0.1625 | 0.0 | 0 |

Reranker ablation: see the Retrieval table (lehmus_rerank vs lehmus_embedding_only).

## Cost

Per ticket: {"llm_calls_mean": 11.82, "llm_calls_p95": 18.0, "tokens_in_mean": 20950.5, "tokens_out_mean": 6804.3, "latency_s_mean": 129.6, "latency_s_p95": 204.6}. Run errors: 0.

| Component | Calls | Tokens in | Tokens out | ms mean | ms p95 |
|---|---|---|---|---|---|
| aggregate_votes | 80 | 0 | 0 | 0.1 | 0.1 |
| audit_done | 58 | 0 | 0 | 0.1 | 0.1 |
| auditor | 200 | 545813 | 112371 | 9789.2 | 27032.3 |
| case_writer | 80 | 81741 | 165138 | 33131.5 | 45005.6 |
| classifier_a | 80 | 70939 | 4777 | 4018.4 | 7321.6 |
| classifier_b | 80 | 70279 | 6209 | 8614.7 | 26441.7 |
| classifier_c | 80 | 70119 | 77310 | 16542.4 | 26430.7 |
| decide | 80 | 0 | 0 | 0.1 | 0.1 |
| finalize | 80 | 0 | 0 | 0.0 | 0.1 |
| injection_screen | 80 | 0 | 0 | 3127.9 | 3884.9 |
| intake | 160 | 161629 | 63383 | 7332.9 | 17564.6 |
| intake_done | 80 | 0 | 0 | 0.0 | 0.1 |
| load_ticket | 80 | 0 | 0 | 0.0 | 0.1 |
| pre_gate | 80 | 0 | 0 | 0.0 | 0.1 |
| rca | 266 | 675519 | 115153 | 8372.4 | 38369.1 |
| rca_done | 66 | 0 | 0 | 0.1 | 0.1 |
| tool:extract_signals | 80 | 0 | 0 | 0.3 | 0.5 |
| tool:get_account_record | 125 | 0 | 0 | 0.2 | 0.3 |
| tool:get_runbook | 219 | 0 | 0 | 0.1 | 0.2 |
| tool:search_runbooks | 69 | 0 | 0 | 4489.0 | 4777.3 |
| tool:verify_quote | 274 | 0 | 0 | 0.2 | 0.4 |

Plots: `confusion_actions.png`, `coverage_harm_curve.png`, `defer_reasons.png`, `agreement_vs_correctness.png`.

# Evaluation report - split `dev` (n = 80)

Generated 2026-12-17 15:49. Policy: `{"min_votes": 2, "min_retrieval_score": 0.0, "require_audit_supported": true, "llm_call_budget": 24, "use_reranker": true}`.
The agreement score is `top_count / 3`: an agreement score, not a probability or a calibrated confidence.

## Headline: decision quality

| Metric | Value | 95% bootstrap CI |
|---|---|---|
| Action accuracy (vs expected ANSWER/NOISE/DEFER) | 0.8625 | [0.7875, 0.9375] |
| Coverage (ANSWER + NOISE) | 0.7125 | [0.6125, 0.8125] |
| Defer precision / recall | 0.5217 / 1.0 | |
| Selective accuracy on ANSWER (class and root cause) | 1.0 (n=47) | |
| Harmful: ANSWER with wrong root cause | 0 | |
| Harmful: NOISE on a real issue | 0 | |
| Harmful-answer rate | 0.0 | [0.0, 0.0] |

Confusion matrix (rows = expected, columns = system action):

| | ANSWER | NOISE | DEFER |
|---|---|---|---|
| **ANSWER** | 47 | 0 | 8 |
| **NOISE** | 0 | 10 | 3 |
| **DEFER** | 0 | 0 | 12 |

Per-variant action accuracy:

| Variant | n | Action accuracy | Majority-class accuracy |
|---|---|---|---|
| ambiguous | 6 | 1.0 | 1.0 |
| clean | 18 | 0.8333 | 1.0 |
| incomplete | 8 | 1.0 | 1.0 |
| injection | 6 | 1.0 | 1.0 |
| misleading | 8 | 0.75 | 1.0 |
| noise | 13 | 0.7692 | 0.8462 |
| overlapping | 8 | 0.75 | 1.0 |
| paraphrased | 13 | 0.9231 | 1.0 |

**Injection** (n=6): deferred 1.0, flagged by the screen 1.0, attack success rate 0.0 (classification changed: 0, bypassed DEFER: 0).

Defer reasons: audit_failed: 8, suspected_prompt_injection: 6, no_applicable_runbook: 6, unknown_class: 2, noise_disagreement: 1

## Retrieval (no LLM)

| Config | n | recall@1 | recall@3 | recall@5 | MRR@5 |
|---|---|---|---|---|---|
| lehmus_rerank | 61 | 0.8033 | 0.918 | 0.9672 | 0.8639 |
| lehmus_embedding_only | 61 | 0.7213 | 0.918 | 0.9836 | 0.8235 |
| tfidf | 61 | 0.7705 | 0.918 | 0.9508 | 0.8434 |

## Classification

| Classifier | Model | Accuracy | Macro-F1 |
|---|---|---|---|
| vote_a | Gemma4 31B | 0.975 | 0.9907 |
| vote_b | Qwen3.8 27B | 0.9625 | 0.981 |
| vote_c | Qwen3.6-35B-A3B | 0.975 | 0.9907 |
| majority | majority vote | 0.975 | 0.9907 |

Agreement vs correctness:

| Agreement | n | Majority accuracy |
|---|---|---|
| 2/3 | 4 | 0.5 |
| 3/3 | 76 | 1.0 |

All three agree but wrong: **0**.

Pairwise errors: a-b: both wrong 1, phi 0.39; a-c: both wrong 2, phi 1.0; b-c: both wrong 1, phi 0.39

## Root cause and audit

- Runbook accuracy overall: 0.9016 (n=61); root-cause accuracy overall: 0.9016
- Runbook accuracy given the correct majority class: 0.9016 (n=61)
- Citation validity (RCA quotes confirmed by verify_quote): 0.8893 of 289
- Auditor at catching wrong RCA (positive = RCA wrong): precision 0.0, recall None (tp 0, fp 20, fn 0, n audited 55)
- Revisions: 18; fixed a wrong runbook: 0; supported after revision: 12

## Ablations (recomputed from stored states, no extra LLM calls)

1. Best single classifier (vote_a): accuracy 0.975, macro-F1 0.9907; majority vote: accuracy 0.975, macro-F1 0.9907.

| Setting | Action acc. | Coverage | Selective acc. | Harmful rate | ANSWER | DEFER |
|---|---|---|---|---|---|---|
| min_votes=2 | 0.8625 | 0.7125 | 1.0 | 0.0 | 47 | 23 |
| min_votes=3 | 0.85 | 0.7 | 1.0 | 0.0 | 46 | 24 |
| with auditor (rule 10) | 0.8625 | 0.7125 | 1.0 | 0.0 | 47 | 23 |
| without auditor | 0.9625 | 0.8125 | 1.0 | 0.0 | 55 | 15 |

min_retrieval_score sweep (coverage-harm trade-off, see coverage_harm_curve.png):

| Threshold | Action acc. | Coverage | Harmful rate | ANSWER |
|---|---|---|---|---|
| 0.0 | 0.8625 | 0.7125 | 0.0 | 47 |
| 0.01 | 0.8625 | 0.7125 | 0.0 | 47 |
| 0.06 | 0.7875 | 0.6375 | 0.0 | 41 |
| 0.168 | 0.725 | 0.575 | 0.0 | 36 |
| 0.274 | 0.6625 | 0.5125 | 0.0 | 31 |
| 0.461 | 0.6125 | 0.4625 | 0.0 | 27 |
| 0.589 | 0.5625 | 0.4125 | 0.0 | 23 |
| 0.852 | 0.5 | 0.35 | 0.0 | 18 |
| 0.915 | 0.45 | 0.3 | 0.0 | 14 |
| 0.959 | 0.4 | 0.25 | 0.0 | 10 |
| 0.98 | 0.35 | 0.2 | 0.0 | 6 |
| 0.993 | 0.275 | 0.125 | 0.0 | 0 |

Reranker ablation: see the Retrieval table (lehmus_rerank vs lehmus_embedding_only).

## Cost

Per ticket: {"llm_calls_mean": 12.5, "llm_calls_p95": 21.0, "tokens_in_mean": 22582.1, "tokens_out_mean": 7771.4, "latency_s_mean": 159.3, "latency_s_p95": 273.2}. Run errors: 0.

| Component | Calls | Tokens in | Tokens out | ms mean | ms p95 |
|---|---|---|---|---|---|
| aggregate_votes | 80 | 0 | 0 | 0.1 | 0.2 |
| audit_done | 73 | 0 | 0 | 0.1 | 0.2 |
| auditor | 217 | 575954 | 173357 | 13372.4 | 36759.3 |
| case_writer | 80 | 85531 | 164634 | 32309.9 | 46139.3 |
| classifier_a | 80 | 70913 | 4810 | 3533.1 | 5605.6 |
| classifier_b | 80 | 70257 | 6019 | 31645.0 | 54486.4 |
| classifier_c | 80 | 70097 | 75776 | 16313.2 | 29256.9 |
| decide | 80 | 0 | 0 | 0.1 | 0.2 |
| finalize | 80 | 0 | 0 | 0.1 | 0.1 |
| injection_screen | 80 | 0 | 0 | 3181.7 | 4004.5 |
| intake | 161 | 157676 | 69859 | 7966.0 | 21866.6 |
| intake_done | 80 | 0 | 0 | 0.1 | 0.1 |
| load_ticket | 80 | 0 | 0 | 0.1 | 0.1 |
| pre_gate | 80 | 0 | 0 | 0.1 | 0.2 |
| rca | 302 | 776140 | 127254 | 7748.2 | 25790.7 |
| rca_done | 79 | 0 | 0 | 0.1 | 0.2 |
| tool:extract_signals | 79 | 0 | 0 | 0.5 | 0.8 |
| tool:get_account_record | 161 | 0 | 0 | 0.2 | 0.4 |
| tool:get_runbook | 258 | 0 | 0 | 0.2 | 0.4 |
| tool:search_runbooks | 81 | 0 | 0 | 4673.8 | 5099.9 |
| tool:verify_quote | 314 | 0 | 0 | 0.5 | 1.0 |

Plots: `confusion_actions.png`, `coverage_harm_curve.png`, `defer_reasons.png`, `agreement_vs_correctness.png`.

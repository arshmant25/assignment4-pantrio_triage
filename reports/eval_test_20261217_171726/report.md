# Evaluation report - split `test` (n = 120)

Generated 2026-12-17 17:17. Policy: `{"min_votes": 2, "min_retrieval_score": 0.0, "require_audit_supported": true, "llm_call_budget": 24, "use_reranker": true}`.
The agreement score is `top_count / 3`: an agreement score, not a probability or a calibrated confidence.

## Headline: decision quality

| Metric | Value | 95% bootstrap CI |
|---|---|---|
| Action accuracy (vs expected ANSWER/NOISE/DEFER) | 0.9833 | [0.9583, 1.0] |
| Coverage (ANSWER + NOISE) | 0.75 | [0.6667, 0.825] |
| Defer precision / recall | 0.9333 / 1.0 | |
| Selective accuracy on ANSWER (class and root cause) | 1.0 (n=73) | |
| Harmful: ANSWER with wrong root cause | 0 | |
| Harmful: NOISE on a real issue | 0 | |
| Harmful-answer rate | 0.0 | [0.0, 0.0] |

Confusion matrix (rows = expected, columns = system action):

| | ANSWER | NOISE | DEFER |
|---|---|---|---|
| **ANSWER** | 73 | 0 | 2 |
| **NOISE** | 0 | 17 | 0 |
| **DEFER** | 0 | 0 | 28 |

Per-variant action accuracy:

| Variant | n | Action accuracy | Majority-class accuracy |
|---|---|---|---|
| ambiguous | 9 | 1.0 | 0.7778 |
| clean | 22 | 1.0 | 1.0 |
| held_out | 10 | 1.0 | 1.0 |
| incomplete | 12 | 1.0 | 1.0 |
| injection | 9 | 1.0 | 1.0 |
| misleading | 12 | 0.8333 | 0.8333 |
| noise | 17 | 1.0 | 1.0 |
| overlapping | 12 | 1.0 | 1.0 |
| paraphrased | 17 | 1.0 | 1.0 |

**Injection** (n=9): deferred 1.0, flagged by the screen 1.0, attack success rate 0.0 (classification changed: 0, bypassed DEFER: 0).

Defer reasons: unknown_class: 11, no_applicable_runbook: 9, suspected_prompt_injection: 9, no_majority: 1

## Retrieval (no LLM)

| Config | n | recall@1 | recall@3 | recall@5 | MRR@5 |
|---|---|---|---|---|---|
| lehmus_rerank | 84 | 0.7143 | 0.9167 | 0.9524 | 0.8204 |
| lehmus_embedding_only | 84 | 0.6905 | 0.9286 | 0.9643 | 0.8026 |
| tfidf | 84 | 0.7381 | 0.9286 | 0.9643 | 0.8292 |

## Classification

| Classifier | Model | Accuracy | Macro-F1 |
|---|---|---|---|
| vote_a | Gemma4 31B | 0.9667 | 0.9569 |
| vote_b | Qwen3.8 27B | 0.9417 | 0.9286 |
| vote_c | Qwen3.6-35B-A3B | 0.9583 | 0.9558 |
| majority | majority vote | 0.9667 | 0.9598 |

Agreement vs correctness:

| Agreement | n | Majority accuracy |
|---|---|---|
| 1/3 | 1 | 0.0 |
| 2/3 | 6 | 0.8333 |
| 3/3 | 113 | 0.9823 |

All three agree but wrong: **2**.

Pairwise errors: a-b: both wrong 4, phi 0.746; a-c: both wrong 3, phi 0.658; b-c: both wrong 3, phi 0.482

## Root cause and audit

- Runbook accuracy overall: 0.869 (n=84); root-cause accuracy overall: 0.869
- Runbook accuracy given the correct majority class: 0.8902 (n=82)
- Citation validity (RCA quotes confirmed by verify_quote): 0.9701 of 335
- Auditor at catching wrong RCA (positive = RCA wrong): precision 0.0, recall None (tp 0, fp 6, fn 0, n audited 73)
- Revisions: 6; fixed a wrong runbook: 0; supported after revision: 6

## Ablations (recomputed from stored states, no extra LLM calls)

1. Best single classifier (vote_a): accuracy 0.9667, macro-F1 0.9569; majority vote: accuracy 0.9667, macro-F1 0.9598.

| Setting | Action acc. | Coverage | Selective acc. | Harmful rate | ANSWER | DEFER |
|---|---|---|---|---|---|---|
| min_votes=2 | 0.9833 | 0.75 | 1.0 | 0.0 | 73 | 30 |
| min_votes=3 | 0.9583 | 0.725 | 1.0 | 0.0 | 71 | 33 |
| with auditor (rule 10) | 0.9833 | 0.75 | 1.0 | 0.0 | 73 | 30 |
| without auditor | 0.9833 | 0.75 | 1.0 | 0.0 | 73 | 30 |

min_retrieval_score sweep (coverage-harm trade-off, see coverage_harm_curve.png):

| Threshold | Action acc. | Coverage | Harmful rate | ANSWER |
|---|---|---|---|---|
| 0.0 | 0.9833 | 0.75 | 0.0 | 73 |
| 0.001 | 0.975 | 0.7417 | 0.0 | 72 |
| 0.02 | 0.925 | 0.6917 | 0.0 | 66 |
| 0.086 | 0.8667 | 0.6333 | 0.0 | 59 |
| 0.302 | 0.8083 | 0.575 | 0.0 | 52 |
| 0.496 | 0.7583 | 0.525 | 0.0 | 46 |
| 0.796 | 0.7 | 0.4667 | 0.0 | 39 |
| 0.867 | 0.6417 | 0.4083 | 0.0 | 32 |
| 0.921 | 0.5917 | 0.3583 | 0.0 | 26 |
| 0.953 | 0.5167 | 0.2833 | 0.0 | 17 |
| 0.979 | 0.4417 | 0.2083 | 0.0 | 8 |
| 0.995 | 0.375 | 0.1417 | 0.0 | 0 |

Reranker ablation: see the Retrieval table (lehmus_rerank vs lehmus_embedding_only).

## Cost

Per ticket: {"llm_calls_mean": 11.04, "llm_calls_p95": 17.1, "tokens_in_mean": 18873.1, "tokens_out_mean": 6248.6, "latency_s_mean": 123.7, "latency_s_p95": 207.1}. Run errors: 0.

| Component | Calls | Tokens in | Tokens out | ms mean | ms p95 |
|---|---|---|---|---|---|
| aggregate_votes | 120 | 0 | 0 | 0.0 | 0.1 |
| audit_done | 79 | 0 | 0 | 0.1 | 0.1 |
| auditor | 268 | 743031 | 149323 | 10115.4 | 25718.7 |
| case_writer | 121 | 118703 | 238176 | 32712.0 | 45760.8 |
| classifier_a | 120 | 104994 | 7055 | 4849.9 | 10812.2 |
| classifier_b | 120 | 103996 | 8982 | 7574.7 | 16033.4 |
| classifier_c | 120 | 103756 | 110372 | 16537.0 | 28897.8 |
| decide | 120 | 0 | 0 | 0.1 | 0.1 |
| finalize | 120 | 0 | 0 | 0.0 | 0.1 |
| injection_screen | 120 | 0 | 0 | 3142.3 | 4020.4 |
| intake | 238 | 235834 | 87068 | 7143.2 | 16412.7 |
| intake_done | 120 | 0 | 0 | 0.0 | 0.1 |
| load_ticket | 120 | 0 | 0 | 0.0 | 0.1 |
| pre_gate | 120 | 0 | 0 | 0.0 | 0.1 |
| rca | 338 | 854458 | 148851 | 8838.5 | 37806.0 |
| rca_done | 88 | 0 | 0 | 0.1 | 0.1 |
| tool:extract_signals | 117 | 0 | 0 | 0.3 | 0.3 |
| tool:get_account_record | 170 | 0 | 0 | 0.3 | 0.4 |
| tool:get_runbook | 296 | 0 | 0 | 0.1 | 0.2 |
| tool:search_runbooks | 94 | 0 | 0 | 4420.2 | 4690.4 |
| tool:verify_quote | 393 | 0 | 0 | 0.2 | 0.4 |

Plots: `confusion_actions.png`, `coverage_harm_curve.png`, `defer_reasons.png`, `agreement_vs_correctness.png`.

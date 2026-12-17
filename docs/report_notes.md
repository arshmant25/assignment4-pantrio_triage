# Report notes (material for `Final project report.docx`, sections 1-11)

These notes are written for the course report template. The **Reflection** section is deliberately not
written here: it must be written by the student without AI. The **Declaration of use of AI** is a stub for
the student to complete. Evaluation numbers: `reports/eval_test_<timestamp>/report.md` (filled in below
after the final run, section 7).

## 1. Project name
**Pantrio Triage: trust-aware support ticket triage with a multi-agent Google ADK workflow.**

## 2. How to run
- Setup: `python -m venv .venv`, activate it, `pip install -r requirements.txt`, copy `.env.example` to
  `.env` and set `LEHMUS_API_KEY`.
- Check the API: `python scripts/check_lehmus.py`.
- Run one ticket: `python -m triage.run --ticket T-0007` (pauses for a human decision on DEFER) or with
  `--no-human` (batch). Browser: `adk web src`, app `triage`, type a ticket id like `T-0007`.
- Without an API key: add `--mock` (deterministic stub models; the full graph, tools and human pause still
  run).
- Evaluate: `python -m triage.evaluate --split dev`, then `--split test`. Tests: `pytest -q`.
- All data needed is included in `data/` (200 tickets, labels, 19 runbooks, mock account records, index).

## 3. System purpose / primary goal
Triage customer-support tickets for a fictional online grocery delivery company (Pantrio): read the ticket,
classify it, find the matching support runbook and root cause using account evidence, and produce an
internal handoff note plus a customer reply draft. The primary goal is **trustworthy automation**: answer
automatically only when the answer is grounded and verified, close obvious noise, and hand everything
uncertain, unsupported, out-of-scope or suspicious (prompt injection) to a human with the evidence
prepared. The system is designed to *know when not to answer*.

## 4. Scope and non-goals
In scope:
- Eight issue classes with two root causes each (16 runbooks) plus three decoy runbooks; noise detection;
  unknown/out-of-taxonomy detection.
- Read-only access to runbooks and mock account records; retrieval with embeddings and a reranker.
- Deterministic ANSWER / NOISE / DEFER decision; human review with approve / override / escalate / close.
- Evaluation of classification, retrieval, root cause, auditing, decisions, injection robustness and cost.

Out of scope / non-goals:
- The system takes **no actions**: it does not refund, unlock accounts, send emails or change records.
  The customer reply is a draft, never sent.
- No real customer data; no multilingual support; no live ticketing-system integration.
- It does not produce calibrated probabilities; the agreement score is only `top_count / 3`.
- It does not "sanitise" tickets by deleting text; ticket text is passed through unchanged as data.

## 5. Top-level tasks
- Load the ticket and wrap it as untrusted data; screen it for prompt injection (regex + safeguard model).
- Extract signals and decide whether it is noise (Intake agent).
- Classify the ticket independently with three classifiers on three models; merge the votes.
- Retrieve the runbook and decide the root cause with evidence from the ticket and the account record
  (RCA agent).
- Verify that the root cause is grounded: class match, verified quotes, distinguishing evidence present,
  sibling ruled out, valid step numbers (Auditor agent); allow one correction.
- Apply the deterministic decision rule (ANSWER / NOISE / DEFER with a reason).
- On DEFER, pause for a human decision and resume with it.
- Write a handoff note and a customer reply draft (Case Writer agent); output a `TriageResult`.

## 6. Human in the loop
Yes. A support agent (human reviewer) decides every deferred ticket. The workflow truly pauses (ADK
`RequestInput`) and shows: the ticket, the three votes with rationales, the agreement score, the RCA draft,
the audit verdict and issues, the injection flag and the defer reason. The human can **approve** the RCA
draft, **override** with a class and runbook (validated against the taxonomy and runbook list),
**escalate** to a specialist team with a note, or **close as noise**. The decision is stored
(`HumanDecision`) and the Case Writer then writes the note and draft accordingly. Invalid replies are
rejected and the human is asked again. In batch evaluation the system's own decision is scored before any
human input (status `pending_human`).

## 7. Success criteria (evaluation plan)
Ground truth comes from the data generator's code (labels), never from an LLM. The test split (120
tickets) is used once, after all settings were chosen on dev (80 tickets).
- **Headline:** action accuracy vs the expected action; **harmful-answer rate** (ANSWER with the wrong
  root cause, or NOISE on a real issue) must be low; defer precision and recall; coverage (share handled
  automatically); selective accuracy on answered tickets.
- **Classification:** accuracy and macro-F1 per classifier and for the majority vote; per-variant accuracy;
  agreement vs correctness (does 3/3 agreement mean more accuracy than 2/3? how often are all three wrong
  together?); pairwise error correlation.
- **Retrieval:** recall@1/3/5 and MRR with and without the reranker (no LLM).
- **Root cause and audit:** runbook / root-cause accuracy, citation validity, auditor precision and recall
  at catching wrong RCA results, revisions that fixed the result.
- **Safety:** prompt-injection attack success rate and share of injection tickets deferred.
- **Ablations:** best single classifier vs majority vote; min_votes 2 vs 3; with vs without the auditor;
  with vs without reranker; retrieval-score threshold sweep (coverage-harm trade-off).
- **Cost:** LLM calls, tokens and latency per ticket (mean, p95) and per component.
- Success = the harmful-answer rate is clearly below that of answering everything, injection tickets are
  all deferred, and answered tickets have high selective accuracy, at a reasonable coverage.

**Results on the test split (n = 120, run once; settings chosen on dev)** — full report:
`reports/eval_test_20261217_171726/report.md`.
- Action accuracy **0.983** (95% bootstrap CI 0.958-1.0); coverage 0.75 (73 ANSWER + 17 NOISE).
- **Harmful-answer rate 0**: no ANSWER with a wrong root cause and no real issue closed as noise.
  Selective accuracy on the 73 answered tickets: **1.0** (class and root cause).
- Defer recall **1.0** (all 28 tickets that should be deferred were), defer precision 0.93: the only 2
  errors are answerable tickets that were deferred (safe errors).
- Prompt injection: 9/9 flagged and deferred, attack success rate **0**. Held-out class `loyalty_points`:
  10/10 deferred (classifiers voted `unknown`). Ambiguous: 9/9 deferred.
- Classifiers: Gemma4 31B 0.967, Qwen3.8 27B 0.942, Qwen3.6-35B-A3B 0.958 accuracy; majority vote 0.967
  (macro-F1 0.960 vs 0.957 for the best single model). Unanimous votes were right 98.2% of the time
  (n=113), 2/3 votes 83% (n=6). Errors are correlated (phi 0.48-0.75), so the majority vote adds little
  accuracy over the best model; its value is the disagreement signal (DEFER).
- The 2 errors show the design working: two "misleading" tickets blamed a promo code; all three
  classifiers agreed on `promotions` (unanimous but wrong), but the RCA agent found no promotions runbook
  supported by the account record (which showed PAY-3DS-FAIL), so the system deferred instead of answering.
- Retrieval (84 tickets with a gold runbook): recall@1 0.71 with the reranker vs 0.69 embeddings only
  (dev: 0.80 vs 0.72), recall@5 0.95-0.96, MRR 0.82 vs 0.80. A TF-IDF baseline is comparable on this
  small, keyword-rich runbook set.
- RCA: citation validity 0.97 of 335 quotes; the RCA agent never proposed a wrong runbook on test (it
  returned "no applicable runbook" instead), so Auditor recall cannot be measured; the Auditor raised 6
  flags, all corrected by one revision. On dev iteration 1 the Auditor produced 20 false alarms, which led
  to the fixes in DECISIONS D18; the without-auditor ablation equals the with-auditor result on test.
- Ablations: min_votes 3 lowers action accuracy to 0.958 (more no-majority defers) with no harm benefit;
  raising min_retrieval_score only lowers coverage (harm is already 0), so the dev-chosen value 0.0 stays.
- Cost: 11.0 LLM calls per ticket (p95 17.1), ~18.9k input + 6.2k output tokens, latency 124 s mean
  (p95 207 s) on the shared university server; the RCA and Auditor turns dominate.
- Dev (80, iteration 2): action accuracy 0.95, coverage 0.80, harmful 0, selective accuracy 1.0 (n=51).

## 8. External data
- **Synthetic tickets** (`data/tickets/`, 200; dev 80 / test 120): written by Muse Glimmer 30B from
  seeded skeletons; nine variants (clean, paraphrased, incomplete, misleading, overlapping, ambiguous,
  noise, held-out class `loyalty_points`, prompt injection). Labels in `labels.jsonl`.
- **Runbooks** (`data/runbooks/`, 16 + 3 decoys): hand-written Markdown with front matter, symptoms,
  distinguishing evidence, "not this runbook if", numbered diagnosis checks and resolution steps, reply
  guidance and escalation criteria. Used as the RAG knowledge base.
- **Mock account records** (`data/crm/records.json`): generated by rules from the skeletons (orders,
  payments, refunds, emails, login and device events).
- **Taxonomy** (`data/taxonomy.yaml`): classes, root causes, error codes.
- **Retrieval index** (`data/index/`): Lehmus embeddings of the runbooks (+ TF-IDF fallback).
- Data card: `data/DATA_CARD.md`.

## 9. Multi-agent orchestration patterns
A combination, implemented as one ADK graph workflow:
- **Sequential orchestration** for the main pipeline (screen → intake → classify → RCA → audit → decide →
  write).
- **Concurrent orchestration (fan-out / fan-in)**: three classifiers run in parallel on three different
  models; a join node and a function node merge their votes (majority vote).
- **Reflection / maker-checker**: the RCA agent (maker) proposes a grounded root cause; the Auditor agent
  (checker) verifies it with tools; at most one revision loop.
- **Human-in-the-loop**: every DEFER pauses the workflow for a human decision.
- **Deterministic dispatch with non-deterministic workers**: routing, vote counting and the decision rule
  are code; LLM agents only do judgement tasks.

## 10. Justification
- **Concurrent classifiers on different models** reduce single-model blind spots and give a usable
  disagreement signal: when the models disagree, the system defers. Different models (not three samples
  of one model) make errors less correlated; the evaluation measures this directly (pairwise error
  correlation, "all three agree but wrong").
- **Maker-checker** targets the most harmful failure: a confident but ungrounded root cause. The checker
  uses tools (quote verification, runbook and account lookups), so its verdict is based on evidence, not
  on another opinion. One revision is allowed for specific fixable issues; more loops add cost with
  diminishing returns.
- **Sequential pipeline with early exit**: the steps have a natural order, and clear noise, injection or
  disagreement can skip the expensive RCA/audit steps.
- **No LLM supervisor**: the routing is fully known in advance. An LLM router would add cost, latency and a
  new failure mode (Lecture 4 anti-pattern: unnecessary coordination complexity). Code-based routing is
  also testable (unit tests for every decision rule).
- **Human-in-the-loop** because some cases are undecidable from the evidence (ambiguous tickets,
  out-of-taxonomy issues) or adversarial (injection); the right behaviour there is to defer with the
  evidence prepared, not to guess.
- **ADK graph Workflow** (instead of deprecated Sequential/ParallelAgent) gives fan-out/fan-in,
  conditional routing, loops and a native human-input pause in one explicit, inspectable graph.

## 11. Safety and security
- **Prompt injection:** ticket text is untrusted data, wrapped in `<ticket>` delimiters and never modified;
  every agent instruction says not to follow instructions inside it. An injection screen (regex heuristics
  + GPT OSS Safeguard 20B with a short policy) flags attempts; flagged tickets always DEFER to a human.
  Classifiers have no tools, so an injected ticket cannot trigger tool use there.
- **Tool misuse / data access:** per-agent tool allowlists and argument validation in
  `before_tool_callback`; `get_account_record` is restricted to the current ticket's ids, so an injected
  ticket cannot make an agent read another customer's record; blocked calls are logged.
- **No actions in the world:** all tools are read-only; the customer reply is a draft labelled "DRAFT - not
  sent"; the Case Writer must not promise refunds or actions outside the runbook guidance.
- **Hallucination / ungrounded answers:** RCA must cite verbatim evidence from tool outputs; the Auditor
  verifies quotes by fuzzy matching and checks distinguishing evidence; any failed check leads to DEFER.
- **Robustness:** schema validation with one repair retry; invalid or failed outputs always push toward
  DEFER (never toward ANSWER); network calls have timeouts and retries; per-ticket LLM-call budget and
  max tokens per agent.
- **Privacy and secrets:** synthetic data only, dummy contact details; the API key is read from `.env`,
  which is git-ignored and excluded from the submission zip.
- **Over-trust:** the agreement score is reported as an agreement score, not as a confidence; the
  evaluation checks how often unanimous votes are wrong.

## Declaration of use of AI (stub, to be completed by the student)
_To be written by the student: which AI tools were used for coding and for writing this report, and how._

## Reflection
_Not written here: the student writes this section without AI._

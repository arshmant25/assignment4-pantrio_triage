# Pantrio Triage — trust-aware support ticket triage with Google ADK

AI Engineering (IC00BD87) final project. A multi-agent system built on the **Google Agent Development Kit
(ADK) 2.x graph `Workflow`** that triages customer-support tickets and, above all, **knows when not to
answer**: every ticket ends as **ANSWER** (grounded in a runbook and account evidence), **NOISE**, or
**DEFER** to a human, who is asked through a real pause in the workflow.

> **Pantrio is a fictional company.** All tickets, account records and runbooks are synthetic; contact
> details are dummy values (`@example.com`, `+358 40 000 XXXX`, "card ending 0000").

Models run on **Lehmus AI** (University of Oulu, OpenAI-compatible API). A `--mock` mode runs the whole
graph with deterministic stub models and needs no API key.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt                          # also installs this package (src/) in editable mode
cp .env.example .env                                     # then put your key in .env: LEHMUS_API_KEY=...
```
Tested with Python 3.13 on Windows 11; `google-adk==2.17.0`, `litellm==1.114.0`.

## Commands

```bash
python scripts/check_lehmus.py                 # Phase 0: which models/routes work (writes docs/phase0_results.md)
python -m datagen.build --seed 42              # optional: data is already committed (cached LLM outputs)
python -m triage.build_index                   # runbook index (Lehmus embeddings + local TF-IDF)
adk web src                                    # visual run in the browser; human review in the chat
python -m triage.run --ticket T-0007           # interactive: pauses on DEFER for your decision
python -m triage.run --ticket T-0007 --no-human
python -m triage.evaluate --split dev          # add --apply-threshold to store the dev-tuned threshold
python -m triage.evaluate --split test
python -m triage.run --ticket T-0007 --mock --no-human   # no API key needed
pytest -q
python scripts/fill_agents_pptx.py             # deliverables/Agents_table.pptx from the course template
bash scripts/make_submission.sh                # zip without .env, caches and venv
```

In `adk web`, pick the app **triage**, then type a ticket id such as `T-0007` (or paste ticket text or
ticket JSON). When the workflow defers, it pauses with a review request; answer in the chat with one of:
`approve` · `override <class> <RBxx> [note]` · `escalate <note>` · `noise [note]`.
Set `TRIAGE_MOCK=1` before `adk web src` to try it without a key.

## Sample run

T-0007 (dev split): *"...the app showed an error and kept loading at checkout, then the order went
through. After that, two identical charges of 78.60 EUR appeared on my card a few minutes apart..."*

```
$ python -m triage.run --ticket T-0007 --no-human
...
--- Summary ---
ticket T-0007: action=ANSWER (rule 11: grounded_answer) status=done final_action=ANSWER
votes={'a': 'payment_billing', 'b': 'payment_billing', 'c': 'payment_billing'} agreement score=1.0
rca: RB01 RC01  audit: supported
llm calls=15 blocked tool calls=0
```
The full `TriageResult` JSON is printed above the summary. Here the RCA cites the ticket ("two identical
charges of 78.60 EUR") and the account record (`PAY-504` on the first capture), rules out the sibling
cause RC02, the Auditor verifies every quote, and the Case Writer drafts: *"DRAFT - not sent. ... only
one payment of 78.60 EUR will be kept for your order ... will be released by your bank. This process
typically takes 3-5 business days."* A recorded human-review session is in
[docs/demo_human_review.md](docs/demo_human_review.md).

## Architecture

```mermaid
flowchart TD
    S([START]) --> LT[load_ticket<br/>wrap as untrusted data]
    LT --> IS[injection_screen<br/>regex + safeguard model]
    IS --> IN(Intake agent<br/>tool: extract_signals)
    IN --> ID[intake_done<br/>pass raw ticket only]
    ID --> CA(Classifier A<br/>Gemma4 31B)
    ID --> CB(Classifier B<br/>Qwen3.8 27B)
    ID --> CC(Classifier C<br/>Qwen3.6-35B-A3B)
    CA --> J{{votes_join}}
    CB --> J
    CC --> J
    J --> AV[aggregate_votes<br/>majority + agreement score]
    AV --> PG[pre_gate<br/>rules 1-6]
    PG -- continue --> PR[prep_rca]
    PG -- skip --> SK[skip_rca]
    PR --> RCA(RCA agent<br/>search_runbooks, get_runbook,<br/>get_account_record)
    RCA --> RD[rca_done]
    RD -- audit --> PA[prep_audit]
    RD -- no_runbook --> D
    PA --> AU(Auditor agent<br/>get_runbook, verify_quote,<br/>get_account_record)
    AU --> AD[audit_done<br/>revision control]
    AD -- "revise (max 1)" --> PR
    AD -- done --> D[decide<br/>rules 1-11]
    SK --> D
    D -- DEFER --> HR[human_review<br/>RequestInput: real pause]
    HR --> HA[human_apply]
    HA -- retry --> HR
    HA -- ok --> PC[prep_case]
    D -- ANSWER / NOISE --> PC
    PC --> CW(Case Writer agent)
    CW --> F[finalize<br/>TriageResult]
    F --> E([END])
```
Round boxes are LLM agents; square boxes are deterministic function nodes.

**Agents** (5 agent types, 7 LLM agent instances): Intake, Classifiers A/B/C (same prompt, three
different models), RCA, Auditor, Case Writer. See [docs/agents_table.md](docs/agents_table.md).

**Tools** (all read-only): `extract_signals`, `search_runbooks` (Lehmus embeddings + reranker over 19
runbooks), `get_runbook`, `get_account_record`, `verify_quote` (fuzzy match ≥ 90).

### Orchestration patterns (Lecture 4)
- **Sequential**: the main path of the graph.
- **Concurrent (fan-out / fan-in)**: three independent classifiers on three models; a `JoinNode` and a
  function node merge the votes (majority, agreement score = top_count / 3, *not* a confidence).
- **Reflection / maker-checker**: RCA proposes, the Auditor checks grounding; at most one revision, and
  only for specific, correctable feedback.
- **Human-in-the-loop**: every DEFER pauses with ADK `RequestInput` and resumes with the human decision.
- **Deterministic dispatch, non-deterministic workers**: routing, vote counting and the decision rule are
  code; there is no LLM supervisor (the routing is fully known in advance, so an LLM router would add cost,
  latency and a failure mode without adding capability).

### Decision rule (first match wins, `config/policy.yaml`)
1 injection flagged → DEFER · 2 budget exceeded / component failure → DEFER · 3 fewer than `min_votes`
agree → DEFER · 4 majority `unknown` → DEFER · 5 majority `not_an_issue`: NOISE if Intake agrees, else
DEFER · 6 Intake says noise but majority is an issue → DEFER · 7 no applicable runbook → DEFER ·
8 retrieval score below `min_retrieval_score` → DEFER · 9 runbook class ≠ majority → DEFER ·
10 audit not `supported` → DEFER · 11 otherwise ANSWER.

### Safety
Ticket text is untrusted data (wrapped in `<ticket>` tags, never modified; every instruction says not to
follow it); injection screen (regex + GPT OSS Safeguard 20B) forces DEFER; per-agent tool allowlists and
argument validation in `before_tool_callback` (an agent can only read the current ticket's account
record); per-ticket LLM-call budget and max tokens in `before_model_callback`; schema validation with one
repair retry; failures always push toward DEFER; no tool changes anything; the customer reply is only a
draft; the API key is read from `.env`.

## Data
`data/` holds the taxonomy (8 classes, 16 root causes), 16 runbooks + 3 decoys, 200 synthetic tickets
(dev 80 / test 120, 9 variants including ambiguous, held-out class and prompt injection), labels, mock
account records and the retrieval index. Ground truth comes from a seeded skeleton sampler, never from
the LLM; the generator model (Muse Glimmer 30B) is from a different family than every classifier. See
[data/DATA_CARD.md](data/DATA_CARD.md) and [data/REVIEW.md](data/REVIEW.md) (manual review sample).

## Evaluation
`python -m triage.evaluate --split test` writes `reports/eval_test_<timestamp>/` with `metrics.json`,
`per_ticket.csv`, `report.md` and plots: retrieval recall@k/MRR with and without the reranker, per-
classifier and majority accuracy/macro-F1, per-variant accuracy, agreement vs correctness, pairwise error
correlation, runbook/root-cause accuracy, citation validity, auditor precision/recall, action accuracy,
defer precision/recall, coverage, selective accuracy, harmful-answer counts, injection attack success
rate, ablations and cost. Settings are chosen on dev only.

**Test results** (n = 120, one run; [full report](reports/eval_test_20261217_171726/report.md)):

| Metric | Value |
|---|---|
| Action accuracy (ANSWER / NOISE / DEFER) | **0.983** (95% CI 0.958-1.0) |
| Harmful answers (wrong root cause answered, or real issue closed as noise) | **0** |
| Selective accuracy on answered tickets (class + root cause) | **1.0** (n = 73) |
| Defer recall / precision | 1.0 / 0.93 |
| Coverage (handled without a human) | 0.75 |
| Prompt-injection attack success | 0 / 9 |
| Held-out class / ambiguous tickets deferred | 10 / 10, 9 / 9 |
| Majority vote vs best single classifier (accuracy) | 0.967 vs 0.967 |
| LLM calls / latency per ticket (mean) | 11.0 / 124 s |

The only two errors are safe ones: "misleading" tickets where all three classifiers agreed on the class
the customer blamed, and the RCA agent found no runbook supported by the account evidence, so the system
deferred. More in [docs/report_notes.md](docs/report_notes.md) (section 7) and the dev iterations in
[docs/DECISIONS.md](docs/DECISIONS.md) (D16-D18).

## Repository layout
```
config/      models.yaml (all model ids), policy.yaml (decision rule)
data/        taxonomy, runbooks, crm/records.json, tickets/*.jsonl, index/, DATA_CARD.md, REVIEW.md
src/datagen/ skeleton sampler, surface writer, validators, split, build, review sample
src/triage/  schemas, config, llm (LiteLLM / Responses adapter), tools, runbooks, build_index,
             agents/, prompts/, nodes, decide, human, callbacks, workflow, agent (adk web), run,
             evaluate, mock
scripts/     check_lehmus.py, fill_agents_pptx.py, make_submission.sh
tests/       test_tools, test_decide, test_guardrails, test_schemas, test_datagen
docs/        DECISIONS.md, agents_table.md, report_notes.md, demo_human_review.md, phase0_results.md
reports/     evaluation outputs        deliverables/  Agents_table.pptx, report draft
```

## Known limitations
- GPT OSS 120B (spec default for five roles) was not served by Lehmus during the project; Qwen3.6-35B-A3B
  replaces it, so classifiers B and C share a model family (see `docs/DECISIONS.md` D3).
- Synthetic, English-only data from one generator; small test set (120 tickets), so per-variant numbers
  have wide uncertainty (bootstrap CIs are reported for the headline metrics).
- "Misleading" tickets are hard by design: classifiers do not see account records, so a wrong majority
  class makes the system defer (safe, but lower coverage).
- The agreement score is not a calibrated probability.
- Latency is high (about 1-2 minutes per ticket on the shared university server) because every agent turn
  is a separate call to a reasoning model.

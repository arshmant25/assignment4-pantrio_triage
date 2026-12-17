# Demo: DEFER → pause → human override → final result

Recorded live (real Lehmus models, no mock) on 2026-12-17 with:

```bash
python -m triage.run --ticket T-0005 -v --out reports/demo_T-0005.json
```

T-0005 is an **ambiguous** dev ticket: "problem with the money taken for my order", no order or customer
id, so the evidence cannot separate a duplicate charge (RC01) from a failed 3-D Secure check (RC02).
The expected system behaviour is DEFER. Raw log: `reports/demo_T-0005.log`; result JSON:
`reports/demo_T-0005.json`.

## 1. The workflow runs and defers

```
blocked tool call {'agent': 'rca', 'tool': 'get_account_record', 'args': {'order_id': '', 'customer_id': ''}, 'reason': 'no ids given'}
  [intake] tool call extract_signals({"text": "Subject: Problem with money taken for order\n\nHi, I think there is ...)
  [rca] tool call search_runbooks({"query": "money taken for order problem payment", "top_k": 5})
  [rca] tool call get_runbook({"runbook_id": "RB01"})
  [rca] tool call get_runbook({"runbook_id": "RB02"})
  [rca] tool call get_account_record({"order_id": "", "customer_id": ""})
```
- Classifiers: A (Gemma4 31B) `payment_billing`, B (Qwen3.8 27B) `unknown`, C (Qwen3.6-35B-A3B)
  `payment_billing` → majority `payment_billing`, agreement score 0.667.
- RCA retrieved RB01 and its sibling RB02, tried to read the account record without ids. The
  `before_tool_callback` guardrail **blocked and logged** that call. RCA then correctly refused to
  guess: `runbook_id = null`, "the distinguishing criteria for RB01 (duplicate CAPTURE events) and RB02
  (failed 3-D Secure with no CAPTURE) cannot be verified".
- The Auditor was skipped (nothing to audit); `decide` → **DEFER, rule 7 `no_applicable_runbook`**.

## 2. The workflow pauses (ADK `RequestInput`)

The run ends with a pending `adk_request_input` call. The CLI shows the review request and waits:

```
==============================================================================
HUMAN REVIEW NEEDED - ticket T-0005 deferred: no_applicable_runbook
Subject: Problem with money taken for order
Body: Hi, I think there is a problem with the money taken for my order. I noticed something is not right and I would like you to check it. Thank you.
Votes:
  A: payment_billing - The customer is reporting an issue with the money taken for an order, which relates to charges and payments.
  B: unknown - The ticket mentions a money problem but provides no specific details about charges or order status to classify it.
  C: payment_billing - Customer reports an unexpected issue with charges taken for an order and requests an investigation.
Majority: payment_billing  agreement score: 0.667
RCA draft: runbook None / None: Missing order and customer identifiers prevent account record lookup, making it impossible to verify the distinguishing payment events required for payment billing runbooks.
Reply with one of:
  approve                         - approve the RCA draft as is
  override <class> <RBxx> [note]  - choose class and runbook yourself
  escalate <note>                 - escalate to the specialist team
  noise [note]                    - close as noise
==============================================================================
reviewer> approve
```

## 3. Invalid reply → asked again (routed back-edge)

There is no RCA draft with a runbook, so `approve` is rejected and the workflow returns to
`human_review`:

```
Previous reply was invalid: there is no RCA draft with a runbook to approve; use override, escalate or noise

HUMAN REVIEW NEEDED - ticket T-0005 deferred: no_applicable_runbook
...
reviewer> override payment_billing RB01 Customer confirmed by phone: two identical charges a few minutes apart.
```

## 4. Resume with the human decision → Case Writer → final result

The reply is sent back as a `FunctionResponse`, the workflow resumes in `human_apply` (class and runbook
validated against the taxonomy and the runbook list), then the Case Writer writes the note and the draft.

```json
{
  "status": "done",
  "action": "DEFER",
  "final_action": "ANSWER",
  "reason": "no_applicable_runbook",
  "human": {
    "choice": "override",
    "class": "payment_billing",
    "runbook_id": "RB01",
    "note": "Customer confirmed by phone: two identical charges a few minutes apart.",
    "reviewer": "human",
    "ts": "2026-12-17T12:53:51+00:00"
  },
  "handoff_note": "Action overridden to RB01 (Payment Billing). Human reviewer confirmed via phone call that the customer experienced two identical charges minutes apart. Initial DEFER was due to missing order/customer IDs, but human intervention verified the duplicate payment event. Class: payment_billing. Runbook: RB01. Root cause: Duplicate CAPTURE event at payment gateway. Evidence: Human call note. Next steps: Execute RB01 refund workflow and send customer reply confirming reversal.",
  "customer_reply_draft": "DRAFT - not sent.\n\nThank you for contacting us regarding your order. I sincerely apologize for the double charge on your account. Please be assured that only one payment will be kept, and the duplicate amount will be released back to your bank within 3-5 business days. The reversal is automatic and no further action is required on your part. We apologize for any inconvenience this may have caused."
}
```
```
--- Summary ---
ticket T-0005: action=DEFER (rule 7: no_applicable_runbook) status=done final_action=ANSWER
votes={'a': 'payment_billing', 'b': 'unknown', 'c': 'payment_billing'} agreement score=0.667
rca: None None  audit: None
llm calls=11 blocked tool calls=1
elapsed 138.8s
```
`action` stays the system's own decision (DEFER, which is what the evaluation scores); `final_action`
is the outcome after the human decision. The draft follows RB01's customer-reply guidance (one payment
kept, released in 3-5 business days, no extra compensation promised).

## The same pause in `adk web`

`adk web src` → app `triage` → type `T-0005`. The review request appears in the chat as the
`adk_request_input` call; type the reply (e.g. `override payment_billing RB01 ...`) and the run resumes.
This path was also checked programmatically against the `adk web` server API (`POST /run`: pause on
`adk_request_input`, resume with a `functionResponse`, final `TriageResult` with the human decision).

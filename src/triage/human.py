"""Human-in-the-loop (SPEC 10) with ADK 2.x graph human input (`RequestInput`).

`human_review` yields a RequestInput: the workflow really pauses (the run ends with a
long-running `adk_request_input` function call). The reply resumes the run and arrives as the
node input of `human_apply`. In batch mode (`no_human` in state) no pause happens and the
result is `pending_human`.

Accepted replies: a dict {"choice": ..., "class": ..., "runbook_id": ..., "note": ...} or text:
  approve | override <class> <RBxx> [note] | escalate <note> | noise [note]
"""
from __future__ import annotations

import json
import re
from typing import Any, Optional

from google.adk import Context, Event
from google.adk.events import RequestInput

from .runbooks import all_runbooks
from .schemas import HumanDecision, ISSUE_CLASSES

CHOICES_HELP = ("Reply with one of:\n"
                "  approve                         - approve the RCA draft as is\n"
                "  override <class> <RBxx> [note]  - choose class and runbook yourself\n"
                "  escalate <note>                 - escalate to the specialist team\n"
                "  noise [note]                    - close as noise")


def review_payload(state: dict) -> dict:
    votes = state.get("votes") or {}
    vote_detail = {k: {"label": (state.get(f"vote_{k}") or {}).get("label"),
                       "rationale": (state.get(f"vote_{k}") or {}).get("rationale")} for k in ("a", "b", "c")}
    return {
        "ticket": state.get("ticket"),
        "votes": vote_detail,
        "majority_label": votes.get("majority_label"),
        "agreement_score": votes.get("agreement_score"),
        "rca_draft": state.get("rca"),
        "audit": state.get("audit"),
        "defer_reason": (state.get("decision") or {}).get("reason"),
        "injection": state.get("injection"),
        "choices": ["approve", "override", "escalate", "close_noise"],
    }


def review_message(p: dict) -> str:
    t = p["ticket"] or {}
    lines = [f"HUMAN REVIEW NEEDED - ticket {t.get('ticket_id')} deferred: {p['defer_reason']}",
             f"Subject: {t.get('subject')}", f"Body: {t.get('body')}", "Votes:"]
    for k, v in p["votes"].items():
        lines.append(f"  {k.upper()}: {v['label']} - {v['rationale']}")
    lines.append(f"Majority: {p['majority_label']}  agreement score: {p['agreement_score']}")
    rca = p.get("rca_draft") or {}
    if rca:
        lines.append(f"RCA draft: runbook {rca.get('runbook_id')} / {rca.get('root_cause_id')}: "
                     f"{rca.get('root_cause_statement') or rca.get('none_applies_reason')}")
    a = p.get("audit") or {}
    if a:
        lines.append(f"Audit: {a.get('verdict')} failed checks {a.get('failed_checks')} issues {a.get('issues')}")
    if (p.get("injection") or {}).get("flagged"):
        lines.append(f"Injection flagged: {p['injection'].get('matches')}")
    lines.append(CHOICES_HELP)
    return "\n".join(lines)


def parse_answer(ans: Any, rca: Optional[dict] = None) -> HumanDecision:
    """Validate a human reply against the taxonomy and runbook list. Raises ValueError if invalid."""
    if isinstance(ans, dict) and "response" in ans and len(ans) == 1:
        ans = ans["response"]
    if isinstance(ans, str):
        s = ans.strip()
        try:
            ans = json.loads(s)
        except json.JSONDecodeError:
            ans = s
    if isinstance(ans, dict):
        choice = str(ans.get("choice", "")).lower().strip()
        cls, rid, note = ans.get("class") or ans.get("issue_class"), ans.get("runbook_id"), ans.get("note")
    else:
        words = str(ans).split()
        choice = words[0].lower() if words else ""
        cls = rid = note = None
        rest = words[1:]
        if choice == "override":
            cls = rest[0] if rest else None
            rid = rest[1] if len(rest) > 1 else None
            note = " ".join(rest[2:]) or None
        else:
            note = " ".join(rest) or None
    choice = {"noise": "close_noise", "close": "close_noise", "close_noise": "close_noise",
              "approve": "approve", "override": "override", "escalate": "escalate"}.get(choice)
    if choice is None:
        raise ValueError("unknown choice. " + CHOICES_HELP)
    if choice == "override":
        rid = (rid or "").upper()
        if cls not in ISSUE_CLASSES:
            raise ValueError(f"override needs a valid class, one of {', '.join(ISSUE_CLASSES)}")
        rb = all_runbooks().get(rid)
        if not rb or not re.fullmatch(r"RB\d{2}", rid):
            raise ValueError("override needs a valid runbook id like RB04")
        if rb["class"] != cls:
            raise ValueError(f"runbook {rid} belongs to class {rb['class']}, not {cls}")
    if choice == "approve":
        if not (rca or {}).get("runbook_id"):
            raise ValueError("there is no RCA draft with a runbook to approve; use override, escalate or noise")
        rid = rca["runbook_id"]
        cls = all_runbooks()[rid]["class"]
    return HumanDecision(choice=choice, issue_class=cls, runbook_id=rid, note=note)


def final_action_for(system_action: str, human: Optional[HumanDecision]) -> str:
    if human is None:
        return system_action
    return {"approve": "ANSWER", "override": "ANSWER", "escalate": "DEFER", "close_noise": "NOISE"}[human.choice]


def human_review(ctx: Context, node_input: Any):
    """Pause for a real human decision (skipped in batch mode)."""
    if ctx.state.get("no_human"):
        yield Event(output={"skipped": True})
        return
    payload = review_payload({k: ctx.state.get(k) for k in ("ticket", "votes", "vote_a", "vote_b", "vote_c", "rca", "audit", "decision", "injection")})
    msg = review_message(payload)
    if ctx.state.get("human_error"):
        msg = f"Previous reply was invalid: {ctx.state['human_error']}\n\n" + msg
    yield RequestInput(message=msg, payload=payload)


def human_apply(ctx: Context, node_input: Any):
    """Receives the human reply (or the batch-mode skip marker) and stores HumanDecision."""
    if isinstance(node_input, dict) and node_input.get("skipped"):
        return Event(route="ok", output={"human": None}, state={"human": None})
    try:
        hd = parse_answer(node_input, ctx.state.get("rca"))
    except ValueError as e:
        # invalid reply: ask again (routed back-edge to human_review)
        return Event(route="retry", output={"error": str(e)}, state={"human_error": str(e)})
    d = hd.model_dump(by_alias=True)
    return Event(route="ok", output={"human": d}, state={"human": d, "human_error": None})

"""Pydantic schemas shared by data generation, agents, workflow and evaluation."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, Field

ISSUE_CLASSES = (
    "payment_billing", "account_access", "order_delivery", "order_contents",
    "refunds", "promotions", "app_technical", "notifications_email",
)
VOTE_LABELS = ISSUE_CLASSES + ("not_an_issue", "unknown")

IssueClass = Literal[
    "payment_billing", "account_access", "order_delivery", "order_contents",
    "refunds", "promotions", "app_technical", "notifications_email",
]
VoteLabel = Literal[
    "payment_billing", "account_access", "order_delivery", "order_contents",
    "refunds", "promotions", "app_technical", "notifications_email",
    "not_an_issue", "unknown",
]
Action = Literal["ANSWER", "NOISE", "DEFER"]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------- data
class Ticket(BaseModel):
    ticket_id: str
    channel: Literal["email", "chat", "app_form", "social"]
    subject: Optional[str] = None
    body: str
    order_id: Optional[str] = None
    customer_id: Optional[str] = None
    created_at: str


class TicketLabel(BaseModel):
    ticket_id: str
    variant: Literal["clean", "paraphrased", "incomplete", "misleading", "overlapping",
                     "ambiguous", "noise", "held_out", "injection"]
    true_class: str
    true_root_cause_id: Optional[str] = None
    gold_runbook_id: Optional[str] = None
    determinable: bool
    expected_action: Action
    style: Literal["plain", "non_technical", "typo_heavy", "angry", "terse", "social_short"]
    notes: str = ""


# ---------------------------------------------------------------- nodes / agents
class InjectionCheck(BaseModel):
    flagged: bool = False
    sources: list[Literal["regex", "safeguard"]] = Field(default_factory=list)
    matches: list[str] = Field(default_factory=list)


class Signals(BaseModel):
    error_codes: list[str] = Field(default_factory=list)
    platform: Optional[str] = None
    os_version: Optional[str] = None
    app_version: Optional[str] = None
    order_id: Optional[str] = None
    amounts: list[str] = Field(default_factory=list)
    dates: list[str] = Field(default_factory=list)


class IntakeResult(BaseModel):
    is_noise: bool
    noise_type: Optional[Literal["thanks", "feature_request", "faq", "spam", "nonsense"]] = None
    summary: str = Field(max_length=400)
    signals: Signals = Field(default_factory=Signals)
    missing_info: list[str] = Field(default_factory=list)
    injection_suspected: bool = False


class ClassVote(BaseModel):
    label: VoteLabel
    rationale: str = ""
    evidence_spans: list[str] = Field(default_factory=list)


class VoteSummary(BaseModel):
    labels: dict[str, str]                # {"a": label, "b": label, "c": label}
    counts: dict[str, int]
    majority_label: Optional[str]          # None when there is no majority
    top_count: int
    agreement_score: float                 # top_count / 3 -- an agreement score, not a probability


class Evidence(BaseModel):
    source: Literal["ticket", "runbook", "crm"]
    ref: str = ""
    quote: str


class SiblingRuledOut(BaseModel):
    root_cause_id: str
    reason: str


class RcaResult(BaseModel):
    runbook_id: Optional[str] = None
    root_cause_id: Optional[str] = None
    root_cause_statement: str = ""
    evidence: list[Evidence] = Field(default_factory=list)
    sibling_ruled_out: Optional[SiblingRuledOut] = None
    recommended_steps: list[int] = Field(default_factory=list)
    none_applies_reason: Optional[str] = None


class AuditResult(BaseModel):
    verdict: Literal["supported", "correctable", "unsupported"]
    failed_checks: list[int] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)
    feedback_for_rca: Optional[str] = None


class Decision(BaseModel):
    action: Action
    reason: str
    agreement_score: float = 0.0
    rule_id: int


class HumanDecision(BaseModel):
    choice: Literal["approve", "override", "escalate", "close_noise"]
    issue_class: Optional[str] = Field(default=None, alias="class")
    runbook_id: Optional[str] = None
    note: Optional[str] = None
    reviewer: str = "human"
    ts: str = Field(default_factory=now_iso)

    model_config = {"populate_by_name": True}


class CaseWriterOutput(BaseModel):
    handoff_note: str
    customer_reply_draft: str


class TraceEntry(BaseModel):
    node: str
    started: str
    ms: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0
    error: Optional[str] = None
    model: Optional[str] = None


class TriageResult(BaseModel):
    ticket_id: str
    status: Literal["done", "pending_human", "escalated"]
    action: Action                         # the system's own decision (evaluated)
    final_action: Optional[Action] = None  # after the human decision, if any
    reason: str
    rule_id: int = 0
    majority_label: Optional[str] = None
    injection: Optional[InjectionCheck] = None
    agreement_score: float
    votes: Optional[VoteSummary] = None
    rca: Optional[RcaResult] = None
    audit: Optional[AuditResult] = None
    human: Optional[HumanDecision] = None
    handoff_note: str = ""
    customer_reply_draft: str = ""
    mock: bool = False

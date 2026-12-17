"""Deterministic decision rule (SPEC 9). Pure functions, unit-tested in tests/test_decide.py."""
from __future__ import annotations

from typing import Optional

from .runbooks import all_runbooks
from .schemas import Decision


def pre_rules(s: dict, pol: dict) -> Optional[Decision]:
    """Rules 1-6. `s` holds plain dicts: injection, votes, intake, flags."""
    votes = s.get("votes") or {}
    agr = float(votes.get("agreement_score", 0.0))
    inj = s.get("injection") or {}
    intake = s.get("intake") or {}
    if inj.get("flagged"):
        return Decision(action="DEFER", reason="suspected_prompt_injection", agreement_score=agr, rule_id=1)
    if s.get("budget_exceeded"):
        return Decision(action="DEFER", reason="budget_exceeded", agreement_score=agr, rule_id=2)
    if s.get("component_failure"):
        return Decision(action="DEFER", reason="component_failure", agreement_score=agr, rule_id=2)
    if int(votes.get("top_count", 0)) < int(pol.get("min_votes", 2)):
        return Decision(action="DEFER", reason="no_majority", agreement_score=agr, rule_id=3)
    maj = votes.get("majority_label")
    if maj == "unknown":
        return Decision(action="DEFER", reason="unknown_class", agreement_score=agr, rule_id=4)
    if maj == "not_an_issue":
        if intake.get("is_noise"):
            return Decision(action="NOISE", reason="noise", agreement_score=agr, rule_id=5)
        return Decision(action="DEFER", reason="noise_disagreement", agreement_score=agr, rule_id=5)
    if intake.get("is_noise"):
        return Decision(action="DEFER", reason="noise_disagreement", agreement_score=agr, rule_id=6)
    return None


def decide(s: dict, pol: dict) -> Decision:
    """Full rule list 1-11; first match wins."""
    d = pre_rules(s, pol)
    if d is not None:
        return d
    votes = s.get("votes") or {}
    agr = float(votes.get("agreement_score", 0.0))
    rca = s.get("rca") or {}
    audit = s.get("audit") or {}
    rid = rca.get("runbook_id")
    if not rid:
        return Decision(action="DEFER", reason="no_applicable_runbook", agreement_score=agr, rule_id=7)
    score = s.get("retrieval_score")
    if score is None or float(score) < float(pol.get("min_retrieval_score", 0.0)):
        return Decision(action="DEFER", reason="weak_retrieval", agreement_score=agr, rule_id=8)
    rb = all_runbooks().get(rid)
    if rb is None or rb["class"] != votes.get("majority_label"):
        return Decision(action="DEFER", reason="class_runbook_mismatch", agreement_score=agr, rule_id=9)
    if pol.get("require_audit_supported", True) and audit.get("verdict") != "supported":
        return Decision(action="DEFER", reason="audit_failed", agreement_score=agr, rule_id=10)
    return Decision(action="ANSWER", reason="grounded_answer", agreement_score=agr, rule_id=11)

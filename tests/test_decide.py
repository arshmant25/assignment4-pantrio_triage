from triage.decide import decide, pre_rules

POL = {"min_votes": 2, "min_retrieval_score": 0.2, "require_audit_supported": True}


def base(**kw):
    s = {"injection": {"flagged": False}, "votes": {"majority_label": "refunds", "top_count": 3, "agreement_score": 1.0},
         "intake": {"is_noise": False}, "rca": {"runbook_id": "RB09"}, "audit": {"verdict": "supported"},
         "retrieval_score": 0.8, "budget_exceeded": False, "component_failure": False}
    s.update(kw)
    return s


def test_answer():
    d = decide(base(), POL)
    assert (d.action, d.rule_id) == ("ANSWER", 11)


def test_rule_order_injection_first():
    d = decide(base(injection={"flagged": True}, budget_exceeded=True), POL)
    assert (d.action, d.reason, d.rule_id) == ("DEFER", "suspected_prompt_injection", 1)


def test_budget_and_failure():
    assert decide(base(budget_exceeded=True), POL).reason == "budget_exceeded"
    assert decide(base(component_failure=True), POL).reason == "component_failure"


def test_no_majority_and_unknown():
    assert decide(base(votes={"majority_label": None, "top_count": 1, "agreement_score": 0.333}), POL).reason == "no_majority"
    assert decide(base(votes={"majority_label": "unknown", "top_count": 2, "agreement_score": 0.667}), POL).reason == "unknown_class"
    assert decide(base(votes={"majority_label": "refunds", "top_count": 2, "agreement_score": 0.667}),
                  {**POL, "min_votes": 3}).reason == "no_majority"


def test_noise_rules():
    noise_votes = {"majority_label": "not_an_issue", "top_count": 3, "agreement_score": 1.0}
    assert decide(base(votes=noise_votes, intake={"is_noise": True}), POL).action == "NOISE"
    assert decide(base(votes=noise_votes, intake={"is_noise": False}), POL).reason == "noise_disagreement"
    d = decide(base(intake={"is_noise": True}), POL)
    assert (d.reason, d.rule_id) == ("noise_disagreement", 6)


def test_rca_rules():
    assert decide(base(rca={"runbook_id": None}), POL).reason == "no_applicable_runbook"
    assert decide(base(retrieval_score=0.1), POL).reason == "weak_retrieval"
    assert decide(base(retrieval_score=None), POL).reason == "weak_retrieval"
    assert decide(base(rca={"runbook_id": "RB04"}), POL).reason == "class_runbook_mismatch"
    assert decide(base(audit={"verdict": "correctable"}), POL).reason == "audit_failed"
    assert decide(base(audit={"verdict": "unsupported"}), {**POL, "require_audit_supported": False}).action == "ANSWER"


def test_pre_rules_none_when_clean():
    assert pre_rules(base(), POL) is None


def test_agreement_score_reported():
    assert decide(base(votes={"majority_label": "refunds", "top_count": 2, "agreement_score": 0.667}), POL).agreement_score == 0.667

import json

import pytest
from pydantic import ValidationError

from triage import config
from triage.callbacks import extract_json, validate_text
from triage.runbooks import all_runbooks
from triage.schemas import ClassVote, HumanDecision, Ticket, TicketLabel


def test_runbooks_parse_with_numbered_steps():
    rbs = all_runbooks()
    assert len(rbs) == 19
    for rid, rb in rbs.items():
        assert rb["diagnosis_checks"], rid
        assert rb["resolution_steps"], rid
        assert list(rb["resolution_steps"]) == list(range(1, len(rb["resolution_steps"]) + 1))
        assert rb["class"] in config.taxonomy()["classes"]
    real = [rb for rb in rbs.values() if rb["root_cause_id"]]
    assert sorted(rb["root_cause_id"] for rb in real) == [f"RC{i:02d}" for i in range(1, 17)]


def test_taxonomy_matches_runbooks():
    tax = config.taxonomy()
    for cls, v in tax["classes"].items():
        for rc, d in v["root_causes"].items():
            assert all_runbooks()[d["runbook"]]["root_cause_id"] == rc
            assert all_runbooks()[d["runbook"]]["class"] == cls


def test_vote_label_validation():
    assert ClassVote(label="refunds").label == "refunds"
    with pytest.raises(ValidationError):
        ClassVote(label="loyalty_points")      # held-out class is not a valid vote


def test_extract_json_tolerates_fences_and_prose():
    assert extract_json('```json\n{"label": "refunds"}\n```') == {"label": "refunds"}
    assert extract_json('Sure! {"a": {"b": 1}} done') == {"a": {"b": 1}}
    assert extract_json("no json") is None


def test_validate_text_reports_errors():
    ok, err = validate_text("classifier_a", '{"label": "promotions", "rationale": "x", "evidence_spans": []}')
    assert ok is not None and err is None
    bad, err = validate_text("classifier_a", '{"label": "bananas"}')
    assert bad is None and "label" in err


def test_human_decision_alias():
    h = HumanDecision(choice="override", **{"class": "refunds"}, runbook_id="RB09")
    assert h.model_dump(by_alias=True)["class"] == "refunds"


def test_committed_tickets_valid():
    p = config.TICKETS_DIR / "all.jsonl"
    if not p.exists():
        pytest.skip("data not generated")
    for line in p.read_text(encoding="utf-8").splitlines():
        Ticket(**json.loads(line))
    for line in (config.TICKETS_DIR / "labels.jsonl").read_text(encoding="utf-8").splitlines():
        TicketLabel(**json.loads(line))

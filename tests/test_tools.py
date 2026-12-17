import json

from triage import config
from triage.tools import check_quote, extract_signals, get_account_record, get_runbook, search


def test_extract_signals():
    s = extract_signals("Order PT-123456 failed with PAY-504 on Android 15, app 5.2.0. Charged 54.20 EUR yesterday")
    assert s["error_codes"] == ["PAY-504"]
    assert s["order_id"] == "PT-123456"
    assert s["platform"] == "android" and s["os_version"] == "15"
    assert s["app_version"] == "5.2.0"
    assert s["amounts"] and s["dates"]


def test_extract_signals_no_false_codes():
    assert extract_signals("hello there")["error_codes"] == []


def test_get_runbook_known_and_unknown():
    rb = get_runbook("rb04")
    assert rb["runbook_id"] == "RB04" and rb["class"] == "account_access"
    assert "1" in rb["resolution_steps"]
    assert get_runbook("RB77") == {"error": "unknown runbook"}


def test_get_account_record():
    crm = json.loads(config.CRM_PATH.read_text(encoding="utf-8"))
    key, rec = next(iter(crm.items()))
    r = get_account_record(order_id=key if key.startswith("PT-") else None, customer_id=rec["customer_id"])
    assert r["found"] and r["record"]["customer_id"] == rec["customer_id"]
    assert get_account_record(order_id="PT-000000") == {"found": False}


def test_verify_quote_ticket_runbook_crm():
    ticket = {"subject": "help", "body": "I was charged twice for my groceries", "order_id": None, "customer_id": None}
    assert check_quote("ticket", "", "charged twice", ticket)["verified"]
    assert not check_quote("ticket", "", "my account is locked", ticket)["verified"]
    assert check_quote("runbook", "RB01", "Error code PAY-504 on the first capture attempt", None)["verified"]
    crm = json.loads(config.CRM_PATH.read_text(encoding="utf-8"))
    key, rec = next((k, r) for k, r in crm.items() if k.startswith("PT-"))
    t = {"order_id": key, "customer_id": rec["customer_id"]}
    assert check_quote("crm", key, rec["customer_id"], t)["verified"]
    assert check_quote("crm", key, f'customer_id: {rec["customer_id"]}', t)["verified"]   # JSON punctuation ignored
    assert not check_quote("crm", key, "PAY-3DS-FAIL and AUTH-LOCKED and PICK-SYNC-ERR", t)["verified"]


def test_search_runbooks_tfidf_caps_top_k():
    res = search("I was charged twice, two identical charges, PAY-504", top_k=50, backend="tfidf")
    assert len(res) == 5
    assert res[0]["runbook_id"] == "RB01"
    assert {"runbook_id", "title", "class", "score"} <= set(res[0])

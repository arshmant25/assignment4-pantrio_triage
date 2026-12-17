"""The five read-only tools (SPEC 7). ADK builds tool schemas from the type hints and
docstrings. `tool_context` is injected by ADK and hidden from the model.

Every tool is deterministic except the Lehmus embedding/rerank calls in search_runbooks.
"""
from __future__ import annotations

import json
import logging
import pickle
import re
from functools import lru_cache
from typing import Any, Optional

import numpy as np
from rapidfuzz import fuzz

from . import config
from .runbooks import all_runbooks

log = logging.getLogger("triage.tools")

ORDER_RE = re.compile(r"\bPT-\d{6}\b")
CUSTOMER_RE = re.compile(r"\bC-\d{5}\b")
RUNBOOK_RE = re.compile(r"^RB\d{2}$")
VERSION_RE = re.compile(r"\b(?:app\s*(?:version)?\s*|version\s*|v)?(\d\.\d{1,2}\.\d{1,2})\b", re.I)
OS_RE = re.compile(r"\b(android|ios)\s*(\d{1,2}(?:\.\d)?)\b", re.I)
AMOUNT_RE = re.compile(r"(?:€\s?\d+(?:[.,]\d{2})?|\b\d+(?:[.,]\d{2})?\s?(?:€|eur|euros?)\b)", re.I)
DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2}|\d{1,2}[./]\d{1,2}(?:[./]\d{2,4})?|"
                     r"(?:mon|tues|wednes|thurs|fri|satur|sun)day|yesterday|today|last week)\b", re.I)


# ------------------------------------------------------------------ extract_signals
def extract_signals(text: str) -> dict:
    """Extract structured signals from ticket text with regular expressions.

    Args:
        text: The ticket subject and body as plain text.

    Returns:
        A dict with error_codes, platform, os_version, app_version, order_id, amounts and dates.
    """
    codes = config.taxonomy()["all_error_codes"]
    found = [c for c in codes if re.search(rf"(?<![A-Z0-9-]){re.escape(c)}(?![A-Z0-9-])", text, re.I)]
    platform = os_version = None
    m = OS_RE.search(text)
    if m:
        platform, os_version = m.group(1).lower(), m.group(2)
    elif re.search(r"\biphone|ipad|ios\b", text, re.I):
        platform = "ios"
    elif re.search(r"\bandroid\b", text, re.I):
        platform = "android"
    elif re.search(r"\b(website|web shop|browser|laptop)\b", text, re.I):
        platform = "web"
    app_version = None
    for vm in VERSION_RE.finditer(text):
        app_version = vm.group(1)
        break
    om = ORDER_RE.search(text)
    return {
        "error_codes": found,
        "platform": platform,
        "os_version": os_version,
        "app_version": app_version,
        "order_id": om.group(0) if om else None,
        "amounts": [a.strip() for a in AMOUNT_RE.findall(text)][:5],
        "dates": [d for d in DATE_RE.findall(text)][:5],
    }


# ------------------------------------------------------------------ retrieval
@lru_cache
def _lehmus_index():
    meta_p = config.INDEX_DIR / "meta.json"
    if not meta_p.exists():
        return None
    meta = json.loads(meta_p.read_text(encoding="utf-8"))
    return meta, np.load(config.INDEX_DIR / "runbooks.npy")


@lru_cache
def _tfidf_index():
    p = config.INDEX_DIR / "tfidf.pkl"
    if not p.exists():
        from .build_index import build
        build("tfidf")
    with open(p, "rb") as fh:
        return pickle.load(fh)


@lru_cache(maxsize=2048)
def _embed_query(query: str) -> tuple:
    from . import lehmus
    v = np.asarray(lehmus.embed([query])[0], dtype=np.float32)
    return tuple((v / (np.linalg.norm(v) + 1e-9)).tolist())


_RERANK_STATUS = {"available": None}


@lru_cache(maxsize=2048)
def _rerank_cached(query: str, docs: tuple) -> tuple:
    from . import lehmus
    return tuple(lehmus.rerank(query, list(docs)))


def search(query: str, top_k: int = 5, use_reranker: Optional[bool] = None,
           backend: Optional[str] = None) -> list[dict]:
    """Core retrieval used by the tool and by evaluation. Returns [{runbook_id,title,class,score,...}]."""
    top_k = max(1, min(int(top_k), 5))
    rbs = all_runbooks()
    if use_reranker is None:
        use_reranker = bool(config.policy().get("use_reranker", True))
    if backend is None:
        backend = "tfidf" if config.mock_enabled() or _lehmus_index() is None else "lehmus"
    if backend == "lehmus":
        meta, mat = _lehmus_index()
        ids = meta["ids"]
        sims = mat @ np.asarray(_embed_query(query), dtype=np.float32)
    else:
        idx = _tfidf_index()
        ids = idx["ids"]
        sims = (idx["matrix"] @ idx["vectorizer"].transform([query]).T).toarray().ravel()
    order = np.argsort(-sims)
    n_cand = min(len(ids), max(top_k * 2, 8))
    cands = [{"runbook_id": ids[i], "title": rbs[ids[i]]["title"], "class": rbs[ids[i]]["class"],
              "score": round(float(sims[i]), 4), "embedding_score": round(float(sims[i]), 4)}
             for i in order[:n_cand]]
    if use_reranker and backend == "lehmus":
        from .runbooks import index_text
        try:
            scores = _rerank_cached(query, tuple(index_text(rbs[c["runbook_id"]]) for c in cands))
            for c, s in zip(cands, scores):
                c["score"] = round(float(s), 4)
                c["reranked"] = True
            cands.sort(key=lambda c: -c["score"])
            _RERANK_STATUS["available"] = True
        except Exception as e:  # reranker unavailable -> embedding scores, logged (SPEC 7)
            _RERANK_STATUS["available"] = False
            log.warning("reranker unavailable, using embedding scores: %s", e)
    return cands[:top_k]


def search_runbooks(query: str, top_k: int = 5, tool_context: Any = None) -> list[dict]:
    """Search the Pantrio support runbooks by meaning and return the best matches.

    Args:
        query: A short description of the customer's problem (symptoms, error codes).
        top_k: Number of results to return (maximum 5).

    Returns:
        A list of {runbook_id, title, class, score}, best first.
    """
    res = search(query, top_k)
    if tool_context is not None:
        scores = dict(tool_context.state.get("retrieval_scores") or {})
        for r in res:
            scores[r["runbook_id"]] = max(scores.get(r["runbook_id"], -1e9), r["score"])
        tool_context.state["retrieval_scores"] = scores
    return [{k: r[k] for k in ("runbook_id", "title", "class", "score")} for r in res]


# ------------------------------------------------------------------ get_runbook
def get_runbook(runbook_id: str) -> dict:
    """Return one support runbook with its sections and numbered steps.

    Args:
        runbook_id: Runbook id such as "RB01".

    Returns:
        The parsed runbook (title, class, root_cause_id, symptoms, distinguishing_evidence,
        not_this_runbook_if, diagnosis_checks, resolution_steps, customer_reply_guidance,
        escalate_if), or {"error": "unknown runbook"}.
    """
    rb = all_runbooks().get(str(runbook_id).strip().upper())
    if rb is None:
        return {"error": "unknown runbook"}
    out = {k: v for k, v in rb.items() if k != "raw"}
    out["diagnosis_checks"] = {str(k): v for k, v in rb["diagnosis_checks"].items()}
    out["resolution_steps"] = {str(k): v for k, v in rb["resolution_steps"].items()}
    return out


# ------------------------------------------------------------------ get_account_record
@lru_cache
def _crm() -> dict:
    return json.loads(config.CRM_PATH.read_text(encoding="utf-8")) if config.CRM_PATH.exists() else {}


def lookup_record(order_id: Optional[str], customer_id: Optional[str]) -> dict:
    crm = _crm()
    if order_id and order_id in crm:
        return {"found": True, "key": order_id, "record": crm[order_id]}
    if customer_id:
        if customer_id in crm:
            return {"found": True, "key": customer_id, "record": crm[customer_id]}
        for k, rec in crm.items():
            if rec.get("customer_id") == customer_id:
                return {"found": True, "key": k, "record": rec}
    return {"found": False}


def get_account_record(order_id: Optional[str] = None, customer_id: Optional[str] = None) -> dict:
    """Look up the mock account record (orders, payments, refunds, emails, login and device events).

    Only the order id / customer id of the current ticket may be used.

    Args:
        order_id: Order id like "PT-123456", or null.
        customer_id: Customer id like "C-12345", or null.

    Returns:
        {"found": true, "key": ..., "record": {...}} or {"found": false}.
    """
    return lookup_record(order_id, customer_id)


# ------------------------------------------------------------------ verify_quote
def _source_text(source: str, ref: str, ticket: Optional[dict]) -> str:
    source = (source or "").lower().strip()
    if source == "ticket":
        if not ticket:
            return ""
        return f"{ticket.get('subject') or ''}\n{ticket.get('body') or ''}"
    if source == "runbook":
        rb = all_runbooks().get(str(ref).strip().upper()[:4])
        return rb["raw"] if rb else ""
    if source == "crm":
        if ticket:
            rec = lookup_record(ticket.get("order_id"), ticket.get("customer_id"))
        else:
            rec = lookup_record(ref if ORDER_RE.match(ref or "") else None, ref if CUSTOMER_RE.match(ref or "") else None)
        if not rec.get("found"):
            return ""
        return json.dumps(rec["record"], ensure_ascii=False) + "\n" + json.dumps(rec["record"], indent=1, ensure_ascii=False)
    return ""


def _norm_json(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r'[{}\[\]",:]', " ", s)).strip()


def check_quote(source: str, ref: str, quote: str, ticket: Optional[dict]) -> dict:
    text = _source_text(source, ref, ticket)
    q = (quote or "").strip().strip('"').strip()
    if not text or not q:
        return {"verified": False, "score": 0.0, "best_match": "", "reason": "empty source or quote"}
    if source.lower().strip() == "crm":
        # JSON punctuation is formatting, not content: compare field names and values only
        text, q = _norm_json(text), _norm_json(q)
    al = fuzz.partial_ratio_alignment(q.lower(), text.lower())
    score = float(al.score) if al else 0.0
    best = text[al.dest_start:al.dest_end] if al else ""
    return {"verified": score >= 90.0, "score": round(score, 1), "best_match": best[:200]}


def verify_quote(source: str, ref: str, quote: str, tool_context: Any = None) -> dict:
    """Check that a quote really appears in its stated source (fuzzy match, threshold 90).

    Args:
        source: One of "ticket", "runbook" or "crm".
        ref: The runbook id for source "runbook" (e.g. "RB04"); the order/customer id for "crm";
            anything for "ticket" (the current ticket is used).
        quote: The quoted text to verify.

    Returns:
        {"verified": bool, "score": float, "best_match": str}.
    """
    ticket = tool_context.state.get("ticket") if tool_context is not None else None
    return check_quote(source, ref, quote, ticket)


TOOL_FUNCS = {f.__name__: f for f in (extract_signals, search_runbooks, get_runbook, get_account_record, verify_quote)}

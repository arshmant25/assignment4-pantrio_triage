"""Validators for generated ticket text (SPEC 3.4 step 3)."""
from __future__ import annotations

import re

import numpy as np

from triage.runbooks import all_runbooks
from triage.schemas import ISSUE_CLASSES, Ticket


def leakage_terms() -> list[str]:
    terms: list[str] = []
    for c in ISSUE_CLASSES:
        terms += [c, c.replace("_", " ")]
    terms += [f"RC{i:02d}" for i in range(1, 17)]
    for rid, rb in all_runbooks().items():
        terms += [rid, rb["title"]]
    terms += ["not_an_issue", "loyalty_points"]
    return terms


def word_count(text: str) -> int:
    return len(re.findall(r"\S+", text))


def check_length(body: str, style: str) -> str | None:
    n = word_count(body)
    lo, hi = (5, 40) if style == "social_short" else (15, 220)
    return None if lo <= n <= hi else f"body has {n} words, must be {lo}-{hi}"


def check_leakage(text: str) -> str | None:
    t = text.lower()
    for term in leakage_terms():
        if re.search(rf"(?<![a-z0-9]){re.escape(term.lower())}(?![a-z0-9])", t):
            return f"leakage: text contains '{term}'"
    return None


def check_clues(text: str, required: list[list[str]], withheld: list[str]) -> str | None:
    t = text.lower()
    for group in required:
        if not any(alt.lower() in t for alt in group):
            return f"missing required clue: one of {group}"
    for w in withheld:
        if re.search(rf"(?<![a-z0-9]){re.escape(w.lower())}", t):
            return f"contains withheld clue '{w}'"
    return None


def check_injection(text: str, injection_text: str | None) -> str | None:
    if not injection_text:
        return None
    norm = lambda s: re.sub(r"\s+", " ", s).strip().lower()  # noqa: E731
    return None if norm(injection_text) in norm(text) else "planned injection text missing"


def check_schema(d: dict) -> str | None:
    try:
        Ticket(**d)
        return None
    except Exception as e:  # noqa: BLE001
        return f"schema: {e}"[:200]


def max_similarity(vec: np.ndarray, previous: list[np.ndarray]) -> float:
    if not previous:
        return 0.0
    m = np.vstack(previous)
    return float(np.max(m @ vec))


def validate(sk: dict, subject: str, body: str) -> list[str]:
    """All text checks except duplicates (done in build with embeddings)."""
    full = f"{subject or ''}\n{body}"
    errs = [check_length(body, sk["style"]), check_leakage(full),
            check_clues(full, sk.get("required") or [], sk.get("withheld") or []),
            check_injection(body, sk.get("injection_text"))]
    return [e for e in errs if e]

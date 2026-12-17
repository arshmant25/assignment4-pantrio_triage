"""Runbook loader: front matter + sections + numbered steps."""
from __future__ import annotations

import re
from functools import lru_cache

import yaml

from .config import RUNBOOK_DIR


def parse_runbook(text: str) -> dict:
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    if not m:
        raise ValueError("runbook has no front matter")
    meta = yaml.safe_load(m.group(1))
    sections: dict[str, str] = {}
    for part in re.split(r"^## ", m.group(2), flags=re.M):
        if not part.strip():
            continue
        head, _, body = part.partition("\n")
        sections[head.strip()] = body.strip()

    def numbered(name: str) -> dict[int, str]:
        return {int(n): s.strip() for n, s in re.findall(r"^(\d+)\.\s+(.*)$", sections.get(name, ""), re.M)}

    def bullets(name: str) -> list[str]:
        return [b.strip() for b in re.findall(r"^-\s+(.*)$", sections.get(name, ""), re.M)]

    return {
        "runbook_id": meta["id"],
        "title": meta["title"],
        "class": meta["class"],
        "root_cause_id": meta.get("root_cause_id"),
        "error_codes": meta.get("error_codes") or [],
        "symptoms": bullets("Symptoms"),
        "distinguishing_evidence": bullets("Distinguishing evidence"),
        "not_this_runbook_if": bullets("Not this runbook if"),
        "diagnosis_checks": numbered("Diagnosis checks"),
        "resolution_steps": numbered("Resolution steps"),
        "customer_reply_guidance": bullets("Customer reply guidance"),
        "escalate_if": bullets("Escalate if"),
        "raw": text,
    }


@lru_cache
def all_runbooks() -> dict[str, dict]:
    out = {}
    for p in sorted(RUNBOOK_DIR.glob("RB*.md")):
        rb = parse_runbook(p.read_text(encoding="utf-8"))
        out[rb["runbook_id"]] = rb
    return out


def index_text(rb: dict) -> str:
    """Text that is embedded for retrieval (SPEC 7: title + symptoms + evidence + not-this)."""
    return "\n".join([rb["title"], *rb["symptoms"], *rb["distinguishing_evidence"], *rb["not_this_runbook_if"]])

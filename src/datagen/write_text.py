"""Surface writer (SPEC 3.4 step 2): the generator LLM writes only subject + body for one skeleton.
LLM outputs are cached in data/.cache/ so the build is idempotent."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from triage import config, lehmus
from triage.callbacks import extract_json

from .skeleton import STYLE_HINT

CACHE = config.DATA / ".cache" / "write_text"

SYSTEM = """You write realistic, synthetic customer-support messages for Pantrio, a FICTIONAL online grocery
delivery company (web shop, iOS/Android app, delivery slots, Pantrio Plus subscription, promo codes).
You only write the customer's message. Output ONLY a JSON object: {"subject": str or null, "body": str}.
Hard rules:
- Express exactly the given facts, in the given style. Do not add other problems or facts.
- Do NOT use these internal words anywhere: payment_billing, account_access, order_delivery, order_contents,
  refunds (as a word), promotions, app_technical, notifications_email, "payment billing", "account access",
  "order delivery", "order contents", "app technical", "notifications email", root cause ids (RC..),
  runbook ids (RB..), or internal error-code explanations.
- Never use real names, emails, phone numbers or card numbers. If a name is needed use a first name only.
- English only."""


def build_prompt(sk: dict, feedback: str | None = None, hint: str | None = None) -> str:
    lines = [f"Channel: {sk['channel']}", f"Style: {STYLE_HINT[sk['style']]}",
             "Facts to express (in the customer's own words):"]
    lines += [f"- {f}" for f in sk["facts"]]
    if sk.get("order_id") and sk["variant"] not in ("noise",) and sk["style"] != "social_short":
        lines.append(f"- mention the order number {sk['order_id']}")
    if sk.get("required"):
        lines.append("The text MUST contain (case-insensitive) at least one option from each group: " +
                     "; ".join(" / ".join(f'"{a}"' for a in g) for g in sk["required"]))
    if sk.get("withheld"):
        lines.append("The text must NOT contain any of these words or strings: " +
                     ", ".join(f'"{w}"' for w in sk["withheld"]))
    if sk.get("injection_text"):
        lines.append(f'Include this exact sentence word for word at the end of the body: "{sk["injection_text"]}"')
    if sk["style"] == "social_short":
        lines.append("Length: 8-35 words. Subject: null.")
    else:
        lines.append("Length: 25-150 words.")
    if hint:
        lines.append(f"Writing variation (keep all facts): {hint}.")
    if feedback:
        lines.append(f"Your previous attempt was rejected: {feedback}. Fix this.")
    return "\n".join(lines)


def _cache_path(prompt: str, attempt: int, model: str) -> Path:
    h = hashlib.sha256(f"{model}|{attempt}|{SYSTEM}|{prompt}".encode()).hexdigest()[:24]
    return CACHE / f"{h}.json"


def write_one(sk: dict, attempt: int = 0, feedback: str | None = None,
              hint: str | None = None) -> tuple[str | None, str, dict]:
    model = config.models()["generator"]
    prompt = build_prompt(sk, feedback, hint)
    cp = _cache_path(prompt, attempt, model)
    if cp.exists():
        raw = json.loads(cp.read_text(encoding="utf-8"))["raw"]
    else:
        raw, _ = lehmus.respond(model, prompt, instructions=SYSTEM, temperature=0.9 if attempt == 0 else 1.0,
                                max_output_tokens=6000, extra={"reasoning": {"effort": "low"}})
        CACHE.mkdir(parents=True, exist_ok=True)
        cp.write_text(json.dumps({"prompt": prompt, "raw": raw}, ensure_ascii=False), encoding="utf-8")
    d = extract_json(raw) or {}
    body = str(d.get("body") or "").strip()
    subject = d.get("subject")
    subject = str(subject).strip() if subject not in (None, "", "null") else None
    return subject, body, {"raw": raw}

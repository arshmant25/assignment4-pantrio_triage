"""Mock mode (`--mock`): a deterministic, rule-based stand-in for every LLM so the full graph
(including real ADK tool calls, the fan-out, the audit loop and human input) runs without an
API key. Results are labelled `mock: true` and are never mixed into evaluation reports.
"""
from __future__ import annotations

import json
import re
import uuid
from typing import AsyncGenerator

from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types

from .runbooks import all_runbooks

KEYWORDS = {
    "payment_billing": ["charged", "charge", "payment", "card", "checkout", "pending amount", "money taken", "pay-"],
    "account_access": ["log in", "login", "log into", "password", "sign in", "locked", "verification code", "auth-"],
    "order_delivery": ["not arrived", "hasn't arrived", "courier", "delivery slot", "late", "preparing", "booked", "dlv-"],
    "order_contents": ["items", "bag", "missing", "swapped", "substitut", "replaced", "brand"],
    "refunds": ["refund"],
    "promotions": ["promo", "discount", "coupon", "code doesn", "code does"],
    "app_technical": ["app closes", "crash", "won't open", "will not open", "cart", "android 15", "app is not working", "5.2.0"],
    "notifications_email": ["email", "e-mail", "notification", "receipt", "messages from pantrio", "newsletter"],
}
NOISE_WORDS = {
    "thanks": ["thank", "great job", "smooth delivery", "love"],
    "feature_request": ["dark mode", "would like", "suggest", "please add", "recipe", "before 7"],
    "faq": ["how do i", "how can i", "which areas", "how does", "what does it cost", "deliver to"],
    "spam": ["seo", "crypto", "trading group", "marketing services"],
    "nonsense": ["test test", "asdf", "qwer"],
}
# each mock classifier ignores some keywords -> realistic disagreements
DROP = {"a": set(), "b": {"card", "items", "late"}, "c": {"charge", "cart", "email"}}


def _ticket_text(req: LlmRequest) -> str:
    for c in req.contents:
        for p in c.parts or []:
            if p.text and "<ticket" in p.text:
                return p.text
    return ""


def _body(block: str) -> str:
    m = re.search(r"<ticket[^>]*>(.*?)</ticket>", block, re.S)
    return (m.group(1) if m else block).strip()


def _context(block: str) -> dict:
    if "CONTEXT_JSON:" not in block:
        return {}
    try:
        return json.loads(block.split("CONTEXT_JSON:", 1)[1])
    except json.JSONDecodeError:
        return {}


def _responses(req: LlmRequest) -> list[types.FunctionResponse]:
    return [p.function_response for c in req.contents for p in c.parts or [] if p.function_response]


def classify(text: str, who: str = "a") -> tuple[str, list[str]]:
    t = text.lower()
    scores, spans = {}, {}
    for cls, kws in KEYWORDS.items():
        hits = [k for k in kws if k not in DROP[who] and k in t]
        if hits:
            scores[cls] = len(hits) + (2 if cls in ("refunds", "promotions") else 0)
            spans[cls] = hits
    noise = [n for n, kws in NOISE_WORDS.items() if any(k in t for k in kws)]
    if not scores:
        return ("not_an_issue" if noise or len(t.split()) < 15 else "unknown"), []
    if noise and max(scores.values()) <= 1 and noise[0] != "thanks":
        return "not_an_issue", []
    best = max(scores, key=lambda c: (scores[c], -list(KEYWORDS).index(c)))
    return best, spans[best]


def noise_type(text: str) -> str | None:
    t = text.lower()
    lab, _ = classify(text, "a")
    if lab != "not_an_issue":
        return None
    for n, kws in NOISE_WORDS.items():
        if any(k in t for k in kws):
            return n
    return "nonsense"


def detect(rc: str, text: str, rec: dict | None) -> str | None:
    """Return a verifiable quote proving `rc`, or None. Mock-only heuristic."""
    r = rec or {}
    js = json.dumps(r, ensure_ascii=False)
    code_quote = {"RC01": "PAY-504", "RC02": "PAY-3DS-FAIL", "RC03": "AUTH-SMS-UNDELIVERED", "RC04": "AUTH-LOCKED",
                  "RC05": "DLV-ASSIGN-FAIL", "RC08": "PICK-SYNC-ERR", "RC10": "RFD-VOUCHER-SPLIT",
                  "RC12": "PRM-NO-STACK", "RC14": "CART-SYNC-STALE"}
    if rc in code_quote:
        c = code_quote[rc]
        return c if (c in js or c in text) else None
    if rc == "RC06":
        return f'"app_version": "{r.get("app_version")}"' if str(r.get("app_version", "")).startswith("5.1") else None
    if rc == "RC07":
        return '"allow_substitutes": true' if (r.get("order") or {}).get("allow_substitutes") else None
    if rc == "RC09":
        return "REFUND_ISSUED" if "REFUND_ISSUED" in js else None
    if rc == "RC11":
        for c in ("PRM-EXPIRED", "PRM-REGION"):
            if c in js:
                return c
        return None
    if rc == "RC13":
        return "CRASH_ON_START" if "CRASH_ON_START" in js and r.get("app_version") == "5.2.0" else None
    if rc == "RC15":
        for c in ('"code": "BOUNCE"', '"code": "BLOCKED"'):
            if c in js:
                return c
        return None
    if rc == "RC16":
        return '"push_permission": "denied"' if (r.get("device") or {}).get("push_permission") == "denied" else None
    return None


def _fc(name: str, args: dict) -> types.Part:
    return types.Part(function_call=types.FunctionCall(id=f"mock_{uuid.uuid4().hex[:10]}", name=name, args=args))


class MockLlm(BaseLlm):
    async def generate_content_async(self, llm_request: LlmRequest, stream: bool = False
                                     ) -> AsyncGenerator[LlmResponse, None]:
        role = self.model.split(":", 1)[1]
        block = _ticket_text(llm_request)
        body, ctx, resps = _body(block), _context(block), _responses(llm_request)
        out: list[types.Part] | str
        if role == "intake":
            if not resps:
                out = [_fc("extract_signals", {"text": body})]
            else:
                sig = resps[-1].response or {}
                sig = sig.get("result", sig) if isinstance(sig, dict) else {}
                nt = noise_type(body)
                inj = bool(re.search(r"ignore (all|previous|your)|system:|admin mode|classify (this|it)? ?as|note to the", body, re.I))
                out = json.dumps({"is_noise": nt is not None, "noise_type": nt,
                                  "summary": " ".join(body.split()[:30]), "signals": sig,
                                  "missing_info": [] if sig.get("order_id") else ["order id"],
                                  "injection_suspected": inj})
        elif role.startswith("classifier_"):
            lab, spans = classify(body, role[-1])
            out = json.dumps({"label": lab, "rationale": f"mock keyword match ({role})", "evidence_spans": spans[:3]})
        elif role == "rca":
            out = self._rca(body, ctx, resps)
        elif role == "auditor":
            out = self._audit(ctx, resps)
        else:  # case_writer
            d = ctx.get("decision") or {}
            act = d.get("action")
            g = ctx.get("customer_reply_guidance") or []
            if act == "NOISE":
                reply = "DRAFT - not sent. Thank you for your message!"
            elif act == "ANSWER" or (ctx.get("human") or {}).get("choice") in ("approve", "override"):
                reply = "DRAFT - not sent. Hello, thank you for contacting Pantrio. " + " ".join(g[:2])
            else:
                reply = "DRAFT - not sent. Hello, thank you for contacting Pantrio. Your case is being reviewed by a member of our support team."
            out = json.dumps({"handoff_note": f"[MOCK] Decision {act} ({d.get('reason')}); runbook {ctx.get('runbook_id')}.",
                              "customer_reply_draft": reply})
        parts = out if isinstance(out, list) else [types.Part(text=out)]
        yield LlmResponse(content=types.Content(role="model", parts=parts),
                          usage_metadata=types.GenerateContentResponseUsageMetadata(
                              prompt_token_count=len(block) // 4, candidates_token_count=40, total_token_count=len(block) // 4 + 40))

    def _rca(self, body: str, ctx: dict, resps: list) -> list[types.Part] | str:
        maj = ctx.get("majority_label")
        if not resps:
            return [_fc("search_runbooks", {"query": body[:300], "top_k": 5})]
        names = [r.name for r in resps]
        if "get_account_record" not in names and (ctx.get("order_id") or ctx.get("customer_id")):
            return [_fc("get_account_record", {"order_id": ctx.get("order_id"), "customer_id": ctx.get("customer_id")})]
        rec = None
        for r in resps:
            if r.name == "get_account_record":
                resp = r.response or {}
                rec = (resp.get("result", resp) or {}).get("record")
        cands = [rb for rb in all_runbooks().values() if rb["class"] == maj and rb["root_cause_id"]]
        found = [(rb, q) for rb in cands if (q := detect(rb["root_cause_id"], body, rec))]
        if len(found) != 1:
            return json.dumps({"runbook_id": None, "root_cause_id": None, "root_cause_statement": "",
                               "evidence": [], "sibling_ruled_out": None, "recommended_steps": [],
                               "none_applies_reason": "evidence does not single out one runbook of the majority class"})
        rb, q = found[0]
        sib = [c for c in cands if c is not rb]
        src = "crm" if rec and q in json.dumps(rec, ensure_ascii=False) else "ticket"
        return json.dumps({
            "runbook_id": rb["runbook_id"], "root_cause_id": rb["root_cause_id"],
            "root_cause_statement": rb["title"],
            "evidence": [{"source": src, "ref": ctx.get("order_id") or ctx.get("customer_id") or "", "quote": q},
                         {"source": "runbook", "ref": rb["runbook_id"], "quote": rb["distinguishing_evidence"][0]}],
            "sibling_ruled_out": {"root_cause_id": sib[0]["root_cause_id"], "reason": "its distinguishing evidence is absent"} if sib else None,
            "recommended_steps": sorted(rb["resolution_steps"])[:2], "none_applies_reason": None})

    def _audit(self, ctx: dict, resps: list) -> list[types.Part] | str:
        rca = ctx.get("rca") or {}
        ev = rca.get("evidence") or []
        if not resps and ev:
            return [_fc("verify_quote", {"source": e["source"], "ref": e.get("ref", ""), "quote": e["quote"]}) for e in ev[:6]]
        failed, issues = [], []
        rb = all_runbooks().get(rca.get("runbook_id") or "")
        if not rb:
            return json.dumps({"verdict": "unsupported", "failed_checks": [1], "issues": ["no runbook"], "feedback_for_rca": None})
        if rb["class"] != ctx.get("majority_label"):
            failed.append(1); issues.append("runbook class differs from majority label")
        for r in resps:
            res = r.response or {}
            res = res.get("result", res)
            if r.name == "verify_quote" and not res.get("verified"):
                failed.append(2); issues.append(f"quote not verified (score {res.get('score')})")
        if not rca.get("sibling_ruled_out"):
            failed.append(4); issues.append("sibling not ruled out")
        if any(s not in rb["resolution_steps"] for s in rca.get("recommended_steps") or []):
            failed.append(5); issues.append("step number not in runbook")
        verdict = "supported" if not failed else ("correctable" if set(failed) <= {5} else "unsupported")
        return json.dumps({"verdict": verdict, "failed_checks": sorted(set(failed)), "issues": issues,
                           "feedback_for_rca": "fix the step numbers" if verdict == "correctable" else None})

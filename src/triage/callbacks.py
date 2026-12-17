"""ADK callbacks: guardrails (SPEC 8.2, 8.3), trace logging and output validation (SPEC 6.7).

Per-ticket counters and the trace live in an in-process store keyed by session id. Concurrent
classifier branches would otherwise race on one shared `trace` list in session state; the
`finalize` node copies the trace into state at the end.
"""
from __future__ import annotations

import copy
import json
import logging
import re
import time
from datetime import datetime, timezone
from typing import Any, Optional

from google.genai import types
from pydantic import BaseModel, ValidationError

from . import config
from .runbooks import all_runbooks
from .schemas import AuditResult, CaseWriterOutput, ClassVote, IntakeResult, RcaResult

log = logging.getLogger("triage.guard")

# ---------------------------------------------------------------- per-session store
_STORE: dict[str, dict] = {}


def store(session_id: str) -> dict:
    return _STORE.setdefault(session_id, {"calls": 0, "trace": [], "budget_exceeded": False,
                                          "component_failure": [], "blocked_tools": [], "invalid_outputs": [],
                                          "pending": {}})


def reset(session_id: str) -> None:
    _STORE.pop(session_id, None)


def add_trace(session_id: str, node: str, started: float, *, tokens_in: int = 0, tokens_out: int = 0,
              error: Optional[str] = None, model: Optional[str] = None) -> None:
    store(session_id)["trace"].append({
        "node": node,
        "started": datetime.fromtimestamp(started, timezone.utc).isoformat(timespec="milliseconds"),
        "ms": round((time.time() - started) * 1000, 1), "tokens_in": tokens_in, "tokens_out": tokens_out,
        "error": error, "model": model})


# ---------------------------------------------------------------- schemas / JSON parsing
AGENT_SCHEMA: dict[str, type[BaseModel]] = {
    "intake": IntakeResult, "classifier_a": ClassVote, "classifier_b": ClassVote, "classifier_c": ClassVote,
    "rca": RcaResult, "auditor": AuditResult, "case_writer": CaseWriterOutput,
}
TOOL_ALLOW = {
    "intake": {"extract_signals"},
    "rca": {"search_runbooks", "get_runbook", "get_account_record"},
    "auditor": {"get_runbook", "verify_quote", "get_account_record"},
}


def extract_json(text: str) -> Optional[dict]:
    """Return the first JSON object in `text` (tolerates code fences and prose around it)."""
    if not text:
        return None
    t = re.sub(r"```(?:json)?", "", text).strip()
    try:
        v = json.loads(t)
        return v if isinstance(v, dict) else None
    except json.JSONDecodeError:
        pass
    start = t.find("{")
    while start != -1:
        depth, in_str, esc = 0, False, False
        for i in range(start, len(t)):
            ch = t[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
            elif ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        v = json.loads(t[start:i + 1])
                        if isinstance(v, dict):
                            return v
                    except json.JSONDecodeError:
                        break
                    break
        start = t.find("{", start + 1)
    return None


def validate_text(agent: str, text: str) -> tuple[Optional[BaseModel], Optional[str]]:
    schema = AGENT_SCHEMA.get(agent)
    if schema is None:
        return None, None
    data = extract_json(text)
    if data is None:
        return None, "Output is not a JSON object."
    try:
        return schema.model_validate(data), None
    except ValidationError as e:
        return None, str(e)[:1200]


def _response_text(resp) -> str:
    if not resp or not resp.content or not resp.content.parts:
        return ""
    return "".join(p.text for p in resp.content.parts if p.text and not getattr(p, "thought", False))


def _has_function_call(resp) -> bool:
    return bool(resp and resp.content and resp.content.parts and any(p.function_call for p in resp.content.parts))


def _text_response(text: str):
    from google.adk.models.llm_response import LlmResponse
    return LlmResponse(content=types.Content(role="model", parts=[types.Part(text=text)]))


# ---------------------------------------------------------------- model callbacks
def before_model(callback_context, llm_request):
    sid = callback_context.session.id
    st = store(sid)
    agent = callback_context.agent_name
    budget = int(config.policy().get("llm_call_budget", 12))
    # the case writer has one reserved call outside the analysis budget, so a handoff note always exists
    if agent == "case_writer" and not st.get("writer_used"):
        st["writer_used"] = True
    elif st["calls"] >= budget:
        st["budget_exceeded"] = True
        add_trace(sid, agent, time.time(), error="budget_exceeded")
        return _text_response(json.dumps({"__budget_exceeded__": True}))
    else:
        st["calls"] += 1
    cfg = config.models()["agents"].get(agent, {})
    if llm_request.config is None:
        llm_request.config = types.GenerateContentConfig()
    if cfg.get("max_tokens"):
        llm_request.config.max_output_tokens = int(cfg["max_tokens"])
    st["pending"][agent] = {"t0": time.time(), "request": llm_request}
    return None


async def after_model(callback_context, llm_response):
    sid = callback_context.session.id
    st = store(sid)
    agent = callback_context.agent_name
    pend = st["pending"].get(agent, {})
    um = llm_response.usage_metadata
    add_trace(sid, agent, pend.get("t0", time.time()),
              tokens_in=(um.prompt_token_count or 0) if um else 0,
              tokens_out=(um.candidates_token_count or 0) if um else 0,
              model=getattr(llm_response, "model_version", None) or config.models()["agents"].get(agent, {}).get("model"),
              error=llm_response.error_message if llm_response.error_message else None)
    if llm_response.partial or _has_function_call(llm_response) or agent not in AGENT_SCHEMA:
        return None
    text = _response_text(llm_response)
    if "__budget_exceeded__" in text or "__model_error__" in text:
        return None
    _, err = validate_text(agent, text)
    if err is None:
        return None
    # one repair retry with the validation error appended (SPEC 6.7)
    req = pend.get("request")
    if req is None or st["calls"] >= int(config.policy().get("llm_call_budget", 12)):
        st["invalid_outputs"].append({"agent": agent, "error": err, "repaired": False})
        return None
    st["calls"] += 1
    repair = copy.copy(req)
    repair.contents = list(req.contents) + [
        types.Content(role="model", parts=[types.Part(text=text or "(empty)")]),
        types.Content(role="user", parts=[types.Part(text=(
            "Your previous answer was invalid: " + err +
            "\nReply again with ONLY the JSON object in the required format. Do not call tools."))]),
    ]
    repair.tools_dict = {}
    if repair.config is not None:
        repair.config = repair.config.model_copy()
        repair.config.tools = None
    t0 = time.time()
    try:
        model = callback_context._invocation_context.agent.canonical_model
        new = None
        async for r in model.generate_content_async(repair, stream=False):
            new = r
        new_text = _response_text(new)
        um2 = new.usage_metadata if new else None
        add_trace(sid, f"{agent}:repair", t0, tokens_in=(um2.prompt_token_count or 0) if um2 else 0,
                  tokens_out=(um2.candidates_token_count or 0) if um2 else 0)
        _, err2 = validate_text(agent, new_text)
        st["invalid_outputs"].append({"agent": agent, "error": err, "repaired": err2 is None})
        if err2 is None:
            return _text_response(new_text)
    except Exception as e:  # noqa: BLE001 - repair failure falls back to the invalid output
        add_trace(sid, f"{agent}:repair", t0, error=str(e)[:300])
        st["invalid_outputs"].append({"agent": agent, "error": err, "repaired": False})
    return None


def on_model_error(callback_context, llm_request, error: Exception):
    """Network/model failure after LiteLLM's own retries: return a marker instead of crashing the graph."""
    sid = callback_context.session.id
    agent = callback_context.agent_name
    st = store(sid)
    st["component_failure"].append({"agent": agent, "error": str(error)[:300]})
    add_trace(sid, agent, st["pending"].get(agent, {}).get("t0", time.time()), error=str(error)[:300])
    return _text_response(json.dumps({"__model_error__": str(error)[:200]}))


# ---------------------------------------------------------------- tool callbacks
def _ids_of_ticket(tool_context) -> tuple[Optional[str], Optional[str]]:
    t = tool_context.state.get("ticket") or {}
    return t.get("order_id"), t.get("customer_id")


def before_tool(tool, args: dict[str, Any], tool_context):
    """Per-agent allowlist and argument validation. Returning a dict blocks the call."""
    agent = tool_context.agent_name
    sid = tool_context.session.id
    name = tool.name

    def block(reason: str) -> dict:
        entry = {"agent": agent, "tool": name, "args": {k: v for k, v in args.items()}, "reason": reason}
        store(sid)["blocked_tools"].append(entry)
        add_trace(sid, f"{agent}:tool:{name}", time.time(), error=f"blocked: {reason}")
        log.warning("blocked tool call %s", entry)
        return {"error": f"tool call blocked by guardrail: {reason}"}

    if name not in TOOL_ALLOW.get(agent, set()):
        return block("tool not allowed for this agent")
    if "runbook_id" in args:
        rid = str(args.get("runbook_id") or "").strip().upper()
        if not re.fullmatch(r"RB\d{2}", rid) or rid not in all_runbooks():
            return block("invalid runbook_id")
        args["runbook_id"] = rid
    if name == "search_runbooks":
        try:
            args["top_k"] = min(int(args.get("top_k", 5) or 5), 5)
        except (TypeError, ValueError):
            args["top_k"] = 5
    if name == "get_account_record":
        def _none(v):  # models sometimes send the strings "None"/"null" for a missing id
            return None if v is None or str(v).strip().lower() in ("", "none", "null") else str(v).strip()
        oid, cid = _none(args.get("order_id")), _none(args.get("customer_id"))
        args["order_id"], args["customer_id"] = oid, cid
        t_oid, t_cid = _ids_of_ticket(tool_context)
        if oid is not None and not re.fullmatch(r"PT-\d{6}", str(oid)):
            return block("invalid order_id pattern")
        if cid is not None and not re.fullmatch(r"C-\d{5}", str(cid)):
            return block("invalid customer_id pattern")
        if (oid and oid != t_oid) or (cid and cid != t_cid):
            return block("ids do not belong to the current ticket")
        if not oid and not cid:
            return block("no ids given")
    if name == "verify_quote" and str(args.get("source", "")).lower() not in ("ticket", "runbook", "crm"):
        return block("invalid source")
    store(sid)["pending"][f"tool:{name}"] = time.time()
    return None


def after_tool(tool, args, tool_context, tool_response):
    sid = tool_context.session.id
    t0 = store(sid)["pending"].pop(f"tool:{tool.name}", time.time())
    add_trace(sid, f"{tool_context.agent_name}:tool:{tool.name}", t0)
    return None


def on_tool_error(tool, args, tool_context, error: Exception):
    add_trace(tool_context.session.id, f"{tool_context.agent_name}:tool:{tool.name}", time.time(),
              error=str(error)[:300])
    return {"error": f"tool failed: {str(error)[:200]}"}

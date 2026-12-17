"""Model factory. The route to Lehmus is chosen in Phase 0 (config/models.yaml `route`):

- litellm_chat:      ADK LiteLlm wrapper, `openai/<id>` via /v1/chat/completions
- responses_adapter: ResponsesLlm below, a small ADK BaseLlm that calls /v1/responses directly
- mock:              deterministic stub (TRIAGE_MOCK=1 / --mock), no API key needed
"""
from __future__ import annotations

import json
import time
import uuid
from typing import AsyncGenerator

import httpx
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types

from . import config


def make_model(role: str):
    model_id = config.agent_model(role)["model"]
    if config.mock_enabled():
        from .mock import MockLlm
        return MockLlm(model=f"mock:{role}")
    return make_model_for_id(model_id)


def make_model_for_id(model_id: str, route: str | None = None):
    route = route or config.models().get("route", "litellm_chat")
    if route == "responses_adapter":
        return ResponsesLlm(model=model_id)
    from google.adk.models.lite_llm import LiteLlm
    return LiteLlm(model=f"openai/{model_id}", api_base=config.api_base(), api_key=config.api_key(),
                   timeout=float(config.models().get("timeout_s", 60)),
                   num_retries=int(config.models().get("retries", 3)))


# ---------------------------------------------------------------- /v1/responses adapter
def _schema_to_json(schema) -> dict:
    if schema is None:
        return {"type": "object", "properties": {}}
    d = schema.model_dump(exclude_none=True, mode="json") if hasattr(schema, "model_dump") else dict(schema)

    def fix(x):
        if isinstance(x, dict):
            out = {}
            for k, v in x.items():
                if k == "type" and isinstance(v, str):
                    out[k] = v.lower()
                elif k in ("any_of",):
                    out["anyOf"] = fix(v)
                elif k in ("property_ordering",):
                    continue
                else:
                    out[k] = fix(v)
            return out
        if isinstance(x, list):
            return [fix(i) for i in x]
        return x
    return fix(d)


class ResponsesLlm(BaseLlm):
    """Minimal ADK model adapter for an OpenAI-style /v1/responses endpoint (with function tools)."""

    async def generate_content_async(self, llm_request: LlmRequest, stream: bool = False
                                     ) -> AsyncGenerator[LlmResponse, None]:
        cfg = llm_request.config
        items: list[dict] = []
        for c in llm_request.contents:
            for p in c.parts or []:
                if p.text and not getattr(p, "thought", False):
                    items.append({"role": "assistant" if c.role == "model" else "user", "content": p.text})
                elif p.function_call:
                    items.append({"type": "function_call", "call_id": p.function_call.id or p.function_call.name,
                                  "name": p.function_call.name, "arguments": json.dumps(p.function_call.args or {})})
                elif p.function_response:
                    items.append({"type": "function_call_output",
                                  "call_id": p.function_response.id or p.function_response.name,
                                  "output": json.dumps(p.function_response.response, default=str)})
        payload: dict = {"model": self.model, "input": items}
        if cfg is not None:
            if cfg.system_instruction:
                si = cfg.system_instruction
                payload["instructions"] = si if isinstance(si, str) else "".join(
                    p.text or "" for p in getattr(si, "parts", []) or [])
            if cfg.temperature is not None:
                payload["temperature"] = cfg.temperature
            if cfg.max_output_tokens:
                payload["max_output_tokens"] = cfg.max_output_tokens
            tools = []
            for t in cfg.tools or []:
                for fd in getattr(t, "function_declarations", None) or []:
                    params = fd.parameters_json_schema or _schema_to_json(fd.parameters)
                    tools.append({"type": "function", "name": fd.name, "description": fd.description or "",
                                  "parameters": params})
            if tools:
                payload["tools"] = tools
        headers = {"Authorization": f"Bearer {config.api_key()}"}
        last = None
        for attempt in range(int(config.models().get("retries", 3))):
            try:
                async with httpx.AsyncClient(timeout=float(config.models().get("timeout_s", 60))) as cli:
                    r = await cli.post(f"{config.api_base()}/responses", json=payload, headers=headers)
                if r.status_code in (429, 500, 502, 503, 504):
                    last = RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
                    time.sleep(2 ** attempt)
                    continue
                r.raise_for_status()
                data = r.json()
                break
            except (httpx.TimeoutException, httpx.TransportError) as e:
                last = e
                time.sleep(2 ** attempt)
        else:
            raise RuntimeError(f"/responses failed: {last}")
        parts: list[types.Part] = []
        for it in data.get("output", []) or []:
            if it.get("type") == "message":
                txt = "".join(c.get("text", "") for c in it.get("content", []) or []
                              if c.get("type") in ("output_text", "text"))
                if txt:
                    parts.append(types.Part(text=txt))
            elif it.get("type") == "function_call":
                try:
                    args = json.loads(it.get("arguments") or "{}")
                except json.JSONDecodeError:
                    args = {}
                parts.append(types.Part(function_call=types.FunctionCall(
                    id=it.get("call_id") or f"call_{uuid.uuid4().hex[:8]}", name=it["name"], args=args)))
        if not parts:
            parts = [types.Part(text="")]
        u = data.get("usage") or {}
        yield LlmResponse(content=types.Content(role="model", parts=parts),
                          usage_metadata=types.GenerateContentResponseUsageMetadata(
                              prompt_token_count=u.get("input_tokens", 0),
                              candidates_token_count=u.get("output_tokens", 0),
                              total_token_count=u.get("total_tokens", 0)))

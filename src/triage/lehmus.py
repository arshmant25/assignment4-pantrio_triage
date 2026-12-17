"""Thin httpx client for Lehmus AI endpoints used outside ADK agents:
plain Responses calls (data generation, safeguard), embeddings and rerank.

Timeout 60 s; 3 tries with exponential backoff on 429/5xx and network errors (SPEC 8.6).
"""
from __future__ import annotations

import time
from typing import Any

import httpx

from . import config

_RETRY_STATUS = {429, 500, 502, 503, 504}


class LehmusError(RuntimeError):
    pass


def _post(path: str, payload: dict, timeout: float | None = None) -> dict:
    cfg = config.models()
    tries = int(cfg.get("retries", 3))
    timeout = timeout or float(cfg.get("timeout_s", 60))
    url = f"{config.api_base()}{path}"
    headers = {"Authorization": f"Bearer {config.api_key()}", "Content-Type": "application/json"}
    last: Exception | None = None
    for attempt in range(tries):
        try:
            r = httpx.post(url, json=payload, headers=headers, timeout=timeout)
            if r.status_code in _RETRY_STATUS:
                last = LehmusError(f"{path} HTTP {r.status_code}: {r.text[:300]}")
            elif r.status_code >= 400:
                raise LehmusError(f"{path} HTTP {r.status_code}: {r.text[:500]}")
            else:
                return r.json()
        except (httpx.TimeoutException, httpx.TransportError) as e:
            last = e
        time.sleep(2 ** attempt)
    raise LehmusError(f"{path} failed after {tries} tries: {last}")


def responses_text(data: dict) -> str:
    """Extract the assistant text from a /v1/responses payload."""
    if isinstance(data.get("output_text"), str) and data["output_text"]:
        return data["output_text"]
    parts: list[str] = []
    for item in data.get("output", []) or []:
        if item.get("type") == "message":
            for c in item.get("content", []) or []:
                if c.get("type") in ("output_text", "text") and c.get("text"):
                    parts.append(c["text"])
    if parts:
        return "".join(parts)
    # chat-completions style fallback
    ch = data.get("choices")
    if ch:
        return ch[0].get("message", {}).get("content") or ""
    return ""


def respond(model: str, messages: list[dict] | str, instructions: str | None = None,
            temperature: float | None = 0.0, max_output_tokens: int | None = None,
            extra: dict | None = None) -> tuple[str, dict]:
    """POST /v1/responses. Returns (text, usage)."""
    payload: dict[str, Any] = {"model": model,
                               "input": messages if isinstance(messages, list) else [{"role": "user", "content": messages}]}
    if instructions:
        payload["instructions"] = instructions
    if temperature is not None:
        payload["temperature"] = temperature
    if max_output_tokens:
        payload["max_output_tokens"] = max_output_tokens
    if extra:
        payload.update(extra)
    data = _post("/responses", payload, timeout=300)
    return responses_text(data), data.get("usage") or {}


def embed(texts: list[str]) -> list[list[float]]:
    out: list[list[float]] = []
    model = config.models()["embedding"]
    for i in range(0, len(texts), 32):
        data = _post("/embeddings", {"model": model, "input": texts[i:i + 32]})
        rows = sorted(data["data"], key=lambda d: d.get("index", 0))
        out += [r["embedding"] for r in rows]
    return out


def rerank(query: str, documents: list[str]) -> list[float]:
    """Return one relevance score per document (same order). Tries /rerank then /v1/rerank shapes."""
    model = config.models()["reranker"]
    data = _post("/rerank", {"model": model, "query": query, "documents": documents})
    results = data.get("results") or data.get("data") or []
    scores = [0.0] * len(documents)
    for r in results:
        idx = r.get("index", 0)
        scores[idx] = float(r.get("relevance_score", r.get("score", 0.0)))
    return scores

"""Phase 0 connectivity check (SPEC 12): which route to Lehmus AI works?

  (a) plain call to each configured model, via /v1/responses and via /v1/chat/completions (LiteLLM)
  (b) a one-tool ADK agent (tool add(a, b)) on GPT OSS 120B and Qwen, per route
  (c) embeddings   (d) rerank

Prints a pass/fail table with latency and writes docs/phase0_results.md.
Usage: python scripts/check_lehmus.py [--quick]
"""
from __future__ import annotations

import asyncio
import json
import sys
import time
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
warnings.filterwarnings("ignore")

from triage import config, lehmus  # noqa: E402

RESULTS: list[tuple[str, str, bool, float, str, bool]] = []


def record(test: str, target: str, fn, required: bool = True) -> object:
    t0 = time.time()
    try:
        out = fn()
        ok, info = (out if isinstance(out, tuple) else (True, str(out)))
    except Exception as e:  # noqa: BLE001
        ok, info = False, f"{type(e).__name__}: {e}"
    dt = time.time() - t0
    RESULTS.append((test, target, bool(ok), dt, str(info).replace("\n", " ")[:110], required))
    print(f"{'PASS' if ok else ('FAIL' if required else 'fail (info)')}  {test:<26} {target:<26} {dt:6.1f}s  {str(info)[:90]!r}", flush=True)
    return ok


def chat_responses(model: str):
    txt, usage = lehmus.respond(model, "What is the capital of France? Answer in one word.", max_output_tokens=300)
    return ("paris" in txt.lower(), txt.strip()[:60])


def chat_completions(model: str):
    import litellm
    r = litellm.completion(model=f"openai/{model}", api_base=config.api_base(), api_key=config.api_key(),
                           messages=[{"role": "user", "content": "What is the capital of France? Answer in one word."}],
                           max_tokens=300, timeout=60)
    txt = r.choices[0].message.content or ""
    return ("paris" in txt.lower(), txt.strip()[:60])


def add(a: int, b: int) -> int:
    """Add two integers and return the sum.

    Args:
        a: first integer
        b: second integer
    """
    return a + b


def adk_tool_agent(model_id: str, route: str):
    from google.adk import Agent
    from google.adk.runners import InMemoryRunner
    from google.genai import types
    from triage.llm import make_model_for_id

    calls = []

    def add_tool(a: int, b: int) -> int:
        """Add two integers and return the sum.

        Args:
            a: first integer
            b: second integer
        """
        calls.append((a, b))
        return a + b

    agent = Agent(name="adder", model=make_model_for_id(model_id, route), tools=[add_tool],
                  instruction="You must use the add_tool tool to add numbers. Then answer with the number only.")

    async def go():
        r = InMemoryRunner(agent=agent, app_name="check")
        s = await r.session_service.create_session(app_name="check", user_id="u")
        text = ""
        async for ev in r.run_async(user_id="u", session_id=s.id, new_message=types.Content(
                role="user", parts=[types.Part(text="What is 1234 + 4321? Use the tool.")])):
            if ev.content and ev.content.parts:
                text += "".join(p.text or "" for p in ev.content.parts if not getattr(p, "thought", False))
        return text
    text = asyncio.run(go())
    return (bool(calls) and "5555" in text.replace(",", ""), f"tool_calls={calls} answer={text.strip()[:40]!r}")


def embeddings():
    v = lehmus.embed(["duplicate charge on my card", "app crashes on start"])
    return (len(v) == 2 and len(v[0]) > 10, f"dim={len(v[0])}")


def rerank():
    s = lehmus.rerank("I was charged twice", ["Duplicate charge after payment gateway timeout",
                                              "Push notifications stopped after OS update"])
    return (s[0] > s[1], f"scores={[round(x, 3) for x in s]}")


def main() -> int:
    quick = "--quick" in sys.argv
    cfg = config.models()
    route = cfg.get("route", "litellm_chat")
    print(f"Lehmus base: {config.api_base()}  configured route: {route}")
    config.api_key()
    configured = {a["model"] for a in cfg["agents"].values()} | {cfg["generator"], cfg["safeguard"]}
    spec_default = "azsydsttjnlbfjbgqnwd"   # GPT OSS 120B, spec default; informational if not configured
    for m in sorted(configured | {spec_default}):
        req = m in configured
        record("chat /v1/responses", config.model_name(m), lambda m=m: chat_responses(m),
               required=req and m in (cfg["generator"], cfg["safeguard"]))
        if not quick:
            record("chat /v1/chat/completions", config.model_name(m), lambda m=m: chat_completions(m),
                   required=req and route == "litellm_chat")
    tool_models = sorted({cfg["agents"][r]["model"] for r in ("intake", "rca", "auditor")} | {spec_default})
    for r in ("litellm_chat", "responses_adapter"):
        for m in tool_models:
            record(f"ADK tool agent [{r}]", config.model_name(m), lambda m=m, r=r: adk_tool_agent(m, r),
                   required=(r == route and m in configured))
    record("embeddings", config.model_name(cfg["embedding"]), embeddings)
    record("rerank", config.model_name(cfg["reranker"]), rerank)

    lines = ["# Phase 0 results (scripts/check_lehmus.py)", "",
             f"Run: {time.strftime('%Y-%m-%d %H:%M')}. Configured route: `{route}`. "
             "'Required' = needed by the current configuration; other rows are informational "
             "(alternative route, or the spec-default GPT OSS 120B that Lehmus did not serve).", "",
             "| Test | Model | Result | Required | Latency (s) | Detail |", "|---|---|---|---|---|---|"]
    for t, m, ok, dt, info, req in RESULTS:
        lines.append(f"| {t} | {m} | {'PASS' if ok else 'FAIL'} | {'yes' if req else 'no'} | {dt:.1f} | {info.replace('|', '/')} |")
    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "docs" / "phase0_results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    req_rows = [r for r in RESULTS if r[5]]
    n_ok = sum(r[2] for r in req_rows)
    print(f"\nrequired checks: {n_ok}/{len(req_rows)} passed ({sum(r[2] for r in RESULTS)}/{len(RESULTS)} overall). "
          "Table written to docs/phase0_results.md")
    return 0 if n_ok == len(req_rows) else 1


if __name__ == "__main__":
    sys.exit(main())

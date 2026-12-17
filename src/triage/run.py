"""Run the triage workflow for one ticket from the command line.

    python -m triage.run --ticket T-0007               # interactive: pauses on DEFER for a human
    python -m triage.run --ticket T-0007 --no-human    # batch: no pause, status pending_human
    python -m triage.run --ticket T-0007 --mock        # deterministic stub models, no API key
    python -m triage.run --text "my promo code ..."    # ad-hoc ticket text
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
import warnings


def _setup(mock: bool) -> None:
    if mock:
        os.environ["TRIAGE_MOCK"] = "1"
    warnings.filterwarnings("ignore")
    import logging
    logging.getLogger("google_adk").setLevel(logging.ERROR)
    logging.getLogger("LiteLLM").setLevel(logging.ERROR)


async def run_ticket(message: str, *, no_human: bool, human_reply=None, runner=None, workflow=None,
                     verbose: bool = False) -> dict:
    """Run one ticket through the workflow. `human_reply(payload_message) -> str|dict` answers pauses.

    Returns {"result": TriageResult dict | None, "state": final session state, "paused": n}.
    """
    from google.adk.runners import InMemoryRunner
    from google.genai import types

    if runner is None:
        if workflow is None:
            from .workflow import build_workflow
            workflow = build_workflow()
        runner = InMemoryRunner(agent=workflow, app_name="triage")
    sess = await runner.session_service.create_session(app_name="triage", user_id="cli",
                                                       state={"no_human": no_human})
    msg = types.Content(role="user", parts=[types.Part(text=message)])
    result, paused = None, 0
    while True:
        pending = None
        async for ev in runner.run_async(user_id="cli", session_id=sess.id, new_message=msg):
            for fc in ev.get_function_calls():
                if fc.name == "adk_request_input":
                    pending = fc
            if verbose and ev.author and ev.content and ev.content.parts:
                for p in ev.content.parts:
                    if p.function_call and p.function_call.name != "adk_request_input":
                        print(f"  [{ev.author}] tool call {p.function_call.name}({json.dumps(p.function_call.args)[:120]})")
            out = getattr(ev, "output", None)
            if isinstance(out, dict) and "ticket_id" in out and "action" in out:
                result = out
        if pending is None:
            break
        paused += 1
        if human_reply is None:
            raise RuntimeError("workflow paused for human input but no human_reply handler given")
        answer = human_reply((pending.args or {}).get("message", ""), (pending.args or {}).get("payload"))
        msg = types.Content(role="user", parts=[types.Part(function_response=types.FunctionResponse(
            id=pending.id, name=pending.name, response=answer if isinstance(answer, dict) else {"response": answer}))])
    final = await runner.session_service.get_session(app_name="triage", user_id="cli", session_id=sess.id)
    return {"result": result, "state": dict(final.state), "paused": paused}


def console_reply(message: str, payload) -> str:
    print("\n" + "=" * 78)
    print(message)
    print("=" * 78)
    return input("reviewer> ").strip()


def print_summary(res: dict) -> None:
    r = res["result"]
    if r is None:
        print("No result produced.")
        return
    v = r.get("votes") or {}
    print("\n--- TriageResult ---")
    print(json.dumps(r, indent=2, ensure_ascii=False))
    print("\n--- Summary ---")
    print(f"ticket {r['ticket_id']}: action={r['action']} (rule {r['rule_id']}: {r['reason']}) "
          f"status={r['status']} final_action={r.get('final_action')}")
    print(f"votes={v.get('labels')} agreement score={r['agreement_score']}")
    if r.get("rca"):
        print(f"rca: {r['rca'].get('runbook_id')} {r['rca'].get('root_cause_id')}  audit: {(r.get('audit') or {}).get('verdict')}")
    gl = res["state"].get("guard_log") or {}
    print(f"llm calls={gl.get('llm_calls')} blocked tool calls={len(gl.get('blocked_tools') or [])} "
          f"{'[MOCK MODE]' if r.get('mock') else ''}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--ticket", help="ticket id, e.g. T-0007")
    g.add_argument("--text", help="ad-hoc ticket text")
    ap.add_argument("--no-human", action="store_true", help="batch mode: no pause, DEFER -> pending_human")
    ap.add_argument("--mock", action="store_true", help="deterministic stub models; no API key needed")
    ap.add_argument("--verbose", "-v", action="store_true")
    ap.add_argument("--out", help="write the TriageResult JSON to this file")
    a = ap.parse_args(argv)
    _setup(a.mock)
    t0 = time.time()
    res = asyncio.run(run_ticket(a.ticket or a.text, no_human=a.no_human, human_reply=console_reply,
                                 verbose=a.verbose))
    print_summary(res)
    print(f"elapsed {time.time() - t0:.1f}s")
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            json.dump(res["result"], fh, indent=2, ensure_ascii=False)
    return 0 if res["result"] else 1


if __name__ == "__main__":
    sys.exit(main())

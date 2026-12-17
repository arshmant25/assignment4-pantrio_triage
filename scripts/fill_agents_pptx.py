"""Fill the course template `AI Engineering - Agents.pptx` (keeps the original layout) and save
deliverables/Agents_table.pptx. Rows come from docs/agents_table.md.

Usage: python scripts/fill_agents_pptx.py [path/to/template.pptx]
"""
from __future__ import annotations

import copy
import re
import sys
from pathlib import Path

from pptx import Presentation
from pptx.util import Pt

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / "AI Engineering - Agents.pptx"
OUT = ROOT / "deliverables" / "Agents_table.pptx"

# Shorter cell texts than docs/agents_table.md so the table fits one slide.
ROWS = [
    ["Intake\n(Qwen3.6-35B-A3B)",
     "Read ticket as untrusted data; extract signals; flag noise and likely injection; note missing info. Does not classify.",
     "Ticket wrapped in <ticket> tags",
     "Valid IntakeResult JSON (noise flag, ≤40-word summary, signals, missing info)",
     "Tool: extract_signals (regex codes, versions, order id, amounts, dates)",
     "No",
     "Session state (intake)",
     "Untrusted-data rule; tool allowlist; schema check + 1 repair; call budget"],
    ["Classifiers A/B/C\n(Gemma4 31B, Qwen3.8 27B, Qwen3.6-35B-A3B)",
     "Independently label the ticket: 8 classes, not_an_issue or unknown. Run in parallel; votes merged by code (majority, agreement score).",
     "Raw ticket + taxonomy + 3 dev few-shot examples (not Intake output)",
     "Valid ClassVote (label, ≤30-word rationale, verbatim spans); failure → unknown",
     "None (no tools)",
     "Taxonomy in prompt",
     "Distinct keys vote_a/b/c",
     "No tools; untrusted-data rule; schema check; invalid → unknown → DEFER"],
    ["RCA\n(Qwen3.6-35B-A3B)",
     "Find runbook for majority class; pick root cause from ticket + account evidence, or say none applies (maker).",
     "Ticket, majority label, signals, ids; auditor feedback on revision",
     "Grounded RcaResult with quotes, sibling ruled out, step numbers; or null runbook. Max 1 revision",
     "Tools: search_runbooks, get_runbook, get_account_record",
     "Yes: RAG over 19 runbooks (embeddings + reranker) + mock CRM",
     "Session state (rca, history, retrieval scores)",
     "Allowlist; id/arg validation (own ticket ids only); cite tool output only; invalid → DEFER"],
    ["Auditor\n(Qwen3.6-35B-A3B)",
     "Check RCA grounding with 5 checks (checker). Never proposes its own cause.",
     "Ticket, RCA result, majority label, ids",
     "AuditResult: supported / correctable (1 revision) / unsupported",
     "Tools: get_runbook, verify_quote (fuzzy ≥90), get_account_record",
     "Yes: runbooks + CRM (read-only)",
     "Session state (audit, history)",
     "Allowlist; id validation; invalid → unsupported → DEFER"],
    ["Case Writer\n(Qwen3.6-35B-A3B)",
     "Write internal handoff note + customer reply DRAFT (never sent).",
     "Ticket, decision, RCA, audit, human decision, runbook reply guidance",
     "Valid JSON; draft starts \"DRAFT - not sent.\"",
     "None",
     "Runbook reply guidance",
     "Reads final state",
     "No promises beyond runbook; DEFER → 'a person is reviewing'; reserved call"],
    ["Injection screen\n(function node + GPT OSS Safeguard 20B; not an agent)",
     "Flag prompt-injection attempts; text is not changed.",
     "Ticket subject + body",
     "InjectionCheck {flagged, sources, matches}",
     "Regex heuristics + safeguard policy call",
     "No",
     "Session state (injection)",
     "Flagged → DEFER → human review"],
    ["Workflow coordinator\n(ADK graph Workflow; not an LLM)",
     "Deterministic dispatch: sequence, fan-out/fan-in, routing, revision control, decision rule, human pause.",
     "Node outputs, session state",
     "TriageResult: ANSWER / NOISE / DEFER (pending_human in batch)",
     "Graph edges, JoinNode, routed edges, RequestInput",
     "No",
     "Session state contract",
     "Rules in code, no LLM router; human-in-the-loop on every DEFER"],
]


def set_cell(cell, text: str, size: float, bold_first_line: bool = False) -> None:
    tf = cell.text_frame
    # keep the first paragraph's formatting as the template
    first = tf.paragraphs[0]
    tmpl_rpr = None
    if first.runs:
        tmpl_rpr = copy.deepcopy(first.runs[0]._r.get_or_add_rPr())
    for p in list(tf.paragraphs)[1:]:
        p._p.getparent().remove(p._p)
    for r in list(first.runs):
        r._r.getparent().remove(r._r)
    lines = text.split("\n")
    for i, line in enumerate(lines):
        p = first if i == 0 else tf.add_paragraph()
        run = p.add_run()
        run.text = line
        if tmpl_rpr is not None:
            run._r.insert(0, copy.deepcopy(tmpl_rpr))
        run.font.size = Pt(size)
        run.font.bold = bool(bold_first_line and i == 0)
    tf.word_wrap = True


def main() -> None:
    prs = Presentation(str(TEMPLATE))
    table = next(sh.table for sh in prs.slides[0].shapes if sh.has_table)
    assert len(table.rows) - 1 >= len(ROWS), "template has fewer rows than agents"
    for i, row in enumerate(ROWS, start=1):
        for j, text in enumerate(row):
            set_cell(table.cell(i, j), text, 8 if j else 8.5, bold_first_line=(j == 0))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(OUT))
    print(f"saved {OUT}")


if __name__ == "__main__":
    main()

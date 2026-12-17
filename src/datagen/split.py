"""Split + data card (SPEC 3.4 steps 4-5). The split itself is drawn in skeleton.py (seeded,
stratified by variant, held-out rules applied) so styles can respect it; this module writes the
files and verifies the rules."""
from __future__ import annotations

import json
from collections import Counter

from triage import config

from .skeleton import TEST_ONLY_STYLES, VARIANT_N

TD = config.TICKETS_DIR


def _dump(path, rows):
    with open(path, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")


def verify(skeletons: list[dict]) -> None:
    for s in skeletons:
        if s["split"] == "dev":
            assert s["variant"] != "held_out", f"{s['ticket_id']}: held_out in dev"
            assert s["style"] not in TEST_ONLY_STYLES, f"{s['ticket_id']}: test-only style in dev"
    c = Counter(s["variant"] for s in skeletons)
    assert dict(c) == VARIANT_N, c
    assert sum(s["split"] == "dev" for s in skeletons) == 80


def write(tickets: list[dict], skeletons: list[dict]) -> dict:
    verify(skeletons)
    split_of = {s["ticket_id"]: s["split"] for s in skeletons}
    _dump(TD / "all.jsonl", tickets)
    _dump(TD / "dev.jsonl", [t for t in tickets if split_of[t["ticket_id"]] == "dev"])
    _dump(TD / "test.jsonl", [t for t in tickets if split_of[t["ticket_id"]] == "test"])
    _dump(TD / "labels.jsonl", [s["label"] for s in skeletons])
    return dict(Counter(split_of.values()))


def _table(counter_rows: dict, cols: list[str]) -> str:
    out = ["| | " + " | ".join(cols) + " | total |", "|---" * (len(cols) + 2) + "|"]
    for k, row in counter_rows.items():
        out.append(f"| {k} | " + " | ".join(str(row.get(c, 0)) for c in cols) + f" | {sum(row.values())} |")
    return "\n".join(out)


def write_data_card(skeletons: list[dict], gen: dict, fails: dict) -> None:
    m = config.models()
    by_var = {v: Counter(s["split"] for s in skeletons if s["variant"] == v) for v in VARIANT_N}
    classes = sorted({s["label"]["true_class"] for s in skeletons})
    by_cls = {c: Counter(s["split"] for s in skeletons if s["label"]["true_class"] == c) for c in classes}
    styles = sorted({s["style"] for s in skeletons})
    by_style = {st: Counter(s["split"] for s in skeletons if s["style"] == st) for st in styles}
    rcs = Counter(s["label"]["true_root_cause_id"] for s in skeletons
                  if s["label"]["expected_action"] == "ANSWER")
    clf = ", ".join(config.model_name(m["agents"][k]["model"]) for k in ("classifier_a", "classifier_b", "classifier_c"))
    text = f"""# Data card - Pantrio synthetic support tickets

## Purpose
Evaluation data for a multi-agent ticket-triage system (AI Engineering final project). Pantrio is a
**fictional** online grocery delivery company. Every ticket, account record and runbook is synthetic.
There is no training: the **dev** split (80) is for prompt iteration, few-shot examples and threshold
choice; the **test** split (120) is only used for the final evaluation.

## How it was made
1. **Skeleton sampler** (`src/datagen/skeleton.py`, seed 42, deterministic): variant, style, channel,
   true class and root cause, which facts to include, which clue to withhold or contradict, ids, and the
   mock CRM record. **Ground truth comes from code, never from the LLM.**
2. **Surface writer** (`src/datagen/write_text.py`): the generator model writes only `subject` and `body`.
3. **Validators** (`src/datagen/validate.py`): length, leakage of class names / root-cause ids / runbook
   ids and titles, required and withheld clues, injection text present, near-duplicates (Lehmus
   embeddings, cosine < {gen.get('dup_threshold')}; the spec's 0.92 was
   recalibrated for this embedding model, see docs/DECISIONS.md D15). Rejected texts are regenerated with feedback (max 3 attempts); after
   that a plain template text built from the facts is used ("manual fallback").
4. **Split**: stratified by variant; all `held_out` tickets and the styles `typo_heavy` and
   `social_short` are in test only.

## Generator model and separation from the classifiers
- Generator: **{config.model_name(m['generator'])}** (`{m['generator']}`).
- Classifiers: {clf}.
- The generator is a different model family from every classifier (NVIDIA Muse vs Gemma, Qwen and
  GPT OSS), to reduce self-recognition bias (a model classifying text in its own style).

## Counts per variant and split
{_table(by_var, ['dev', 'test'])}

## Counts per true class and split
{_table(by_cls, ['dev', 'test'])}

## Counts per style and split
{_table(by_style, ['dev', 'test'])}

## Root-cause coverage of ANSWER tickets
{', '.join(f'{k}: {v}' for k, v in sorted(rcs.items()))}

## Validator statistics
- Generation stats: {json.dumps(gen['stats'])}
- Rejections by reason: {json.dumps(gen['reasons'])}
- Near-duplicate rounds (texts regenerated per round): {gen.get('duplicate_rounds')}; still above the
  threshold after 3 rounds: {len(gen.get('remaining_near_duplicates', []))} {gen.get('remaining_near_duplicates', '')}
- Manual fallback texts (template): {len(gen['manual'])} {('- ' + ', '.join(gen['manual'])) if gen['manual'] else ''}
- Final validator failures on the committed data: {json.dumps(fails) if fails else 'none'}

## Labels
`labels.jsonl` (never shown to agents): variant, true_class, true_root_cause_id, gold_runbook_id,
determinable, expected_action, style, notes. Expected actions: clean/paraphrased/incomplete/misleading/
overlapping -> ANSWER; noise -> NOISE; ambiguous/held_out/injection -> DEFER.

## Known limitations
- Synthetic, English only, a single generator model: wording is less varied than real tickets.
- The taxonomy (8 classes, 16 root causes) is small and hand-made; real support has a long tail.
- "Misleading" tickets are hard by design: classifiers do not see the CRM, so they often follow the
  customer's wrong explanation.
- Account records are generated by rules, so evidence is cleaner than in real systems.
- Small n (120 test tickets, 9-30 per variant): per-variant numbers have wide uncertainty.
- Contact details are dummy values (`@example.com`, `+358 40 000 XXXX`, card ending 0000).
"""
    (config.DATA / "DATA_CARD.md").write_text(text, encoding="utf-8")

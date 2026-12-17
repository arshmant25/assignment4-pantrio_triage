"""Print 30 random tickets with labels into data/REVIEW.md for manual review (SPEC 3.4 step 6)."""
from __future__ import annotations

import json
import random

from triage import config


def main(n: int = 30, seed: int = 7) -> None:
    td = config.TICKETS_DIR
    tickets = [json.loads(l) for l in (td / "all.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    labels = {d["ticket_id"]: d for d in (json.loads(l) for l in (td / "labels.jsonl").read_text(encoding="utf-8").splitlines() if l.strip())}
    sample = sorted(random.Random(seed).sample(tickets, min(n, len(tickets))), key=lambda t: t["ticket_id"])
    rows = ["# Manual review sample (30 tickets)", "",
            "Fill in the last column with OK or a short description of the problem.", "",
            "| Ticket | Variant | Style | True class | Root cause | Expected | Subject | Body | Notes | OK / problem |",
            "|---|---|---|---|---|---|---|---|---|---|"]
    esc = lambda s: (s or "").replace("|", "/").replace("\n", " ")  # noqa: E731
    for t in sample:
        l = labels[t["ticket_id"]]
        rows.append(f"| {t['ticket_id']} | {l['variant']} | {l['style']} | {l['true_class']} | "
                    f"{l['true_root_cause_id'] or '-'} | {l['expected_action']} | {esc(t['subject'])} | "
                    f"{esc(t['body'])} | {esc(l['notes'])} | |")
    (config.DATA / "REVIEW.md").write_text("\n".join(rows) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

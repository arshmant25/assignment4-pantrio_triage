"""Three independent classifiers: same instruction, three different models (SPEC 6.2)."""
import json

from .. import config
from .common import make_agent, render


def class_list() -> str:
    tax = config.taxonomy()
    return "\n".join(f"- {c}: {v['description']} Typical symptoms: {', '.join(v['symptoms'])}."
                     for c, v in tax["classes"].items())


def few_shot_block(k: int = 3) -> str:
    """k examples from the DEV split only (never test)."""
    if not config.policy().get("few_shot", True):
        return ""
    dev = config.TICKETS_DIR / "dev.jsonl"
    labels = config.TICKETS_DIR / "labels.jsonl"
    if not dev.exists() or not labels.exists():
        return ""
    lab = {}
    for line in labels.read_text(encoding="utf-8").splitlines():
        d = json.loads(line)
        lab[d["ticket_id"]] = d
    chosen, seen = [], set()
    for line in dev.read_text(encoding="utf-8").splitlines():
        t = json.loads(line)
        l = lab.get(t["ticket_id"], {})
        want = l.get("variant") in ("clean", "noise") and l.get("true_class") not in seen
        if want and len(t["body"].split()) < 90:
            seen.add(l["true_class"])
            chosen.append((t, l["true_class"]))
        if len(chosen) >= k:
            break
    if not chosen:
        return ""
    ex = "\n".join(f'Example ticket: "{t["body"]}"\nlabel: {c}\n' for t, c in chosen)
    return "\nExamples (from the development set):\n" + ex


def instruction() -> str:
    tax = config.taxonomy()
    return render("classifier", class_list=class_list(), not_an_issue=tax["extra_labels"]["not_an_issue"],
                  unknown=tax["extra_labels"]["unknown"], few_shot=few_shot_block())


def build():
    ins = instruction()
    return [make_agent(f"classifier_{x}", f"classifier_{x}", ins,
                       description=f"Independent classifier {x.upper()} ({config.model_name(config.agent_model('classifier_' + x)['model'])}).")
            for x in ("a", "b", "c")]

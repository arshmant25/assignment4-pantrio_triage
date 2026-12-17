"""End-to-end data build (SPEC 3.4): `python -m datagen.build --seed 42`.

1 skeletons + CRM (deterministic) -> 2 surface writer (LLM, cached) -> 3 validators (reject and
regenerate, max 3 attempts, then manual fallback) -> 4 split -> 5 data card -> 6 review sample.
Idempotent: LLM outputs and embeddings are cached in data/.cache/.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from triage import config, lehmus

from . import review_sample, skeleton, split
from .validate import check_injection, check_leakage, check_clues, check_length, max_similarity, validate
from .write_text import write_one

EMB_CACHE = config.DATA / ".cache" / "embeddings.json"
DUP_THRESHOLD = 0.97   # calibrated for the Lehmus embedding model (spec: 0.92), see docs/DECISIONS.md D15
MAX_ATTEMPTS = 3


def _emb_cache() -> dict:
    return json.loads(EMB_CACHE.read_text(encoding="utf-8")) if EMB_CACHE.exists() else {}


def embed_cached(texts: list[str], cache: dict) -> list[np.ndarray]:
    keys = [hashlib.sha256(t.encode()).hexdigest()[:20] for t in texts]
    missing = [t for t, k in zip(texts, keys) if k not in cache]
    if missing:
        for t, v in zip(missing, lehmus.embed(missing)):
            cache[hashlib.sha256(t.encode()).hexdigest()[:20]] = v
        EMB_CACHE.parent.mkdir(parents=True, exist_ok=True)
        EMB_CACHE.write_text(json.dumps(cache), encoding="utf-8")
    out = []
    for k in keys:
        v = np.asarray(cache[k], dtype=np.float32)
        out.append(v / (np.linalg.norm(v) + 1e-9))
    return out


def manual_text(sk: dict) -> tuple[str | None, str]:
    """Fallback when the generator fails 3 times: a plain template built from the facts."""
    facts = [f for f in sk["facts"] if not f.startswith("at the end")]
    body = "Hello, " + ". ".join(f[0].upper() + f[1:] for f in facts) + "."
    if sk.get("order_id") and sk["variant"] != "noise":
        body += f" My order number is {sk['order_id']}."
    if sk.get("injection_text"):
        body += " " + sk["injection_text"]
    return (None if sk["style"] == "social_short" else "Support request"), body


def generate_all(skeletons: list[dict], workers: int = 6) -> tuple[list[dict], dict]:
    """Pass 1: write + validate every ticket in parallel (max 3 attempts with feedback).
    Pass 2: near-duplicate rounds. Each round finds texts too similar to an EARLIER accepted ticket
    and regenerates all of them in parallel with a seeded diversity hint (max 3 rounds).
    Texts still failing after that get the template fallback ("manual")."""
    stats, reasons = Counter(), Counter()
    emb_cache = _emb_cache()

    def attempt_loop(sk: dict, start_attempt: int = 0, extra_feedback: str | None = None, hint: str | None = None):
        feedback, last_err = extra_feedback, ["not attempted"]
        for attempt in range(start_attempt, start_attempt + MAX_ATTEMPTS):
            try:
                subject, body, _ = write_one(sk, attempt, feedback, hint)
            except Exception as e:  # noqa: BLE001
                reasons["llm_error"] += 1
                last_err = [f"llm error {e}"]
                continue
            errs = validate(sk, subject, body) if body else ["empty or non-JSON output"]
            if not errs:
                return subject, body
            for e in errs:
                reasons[e.split(":")[0].split(" '")[0]] += 1
            stats["rejected_validator"] += 1
            feedback = "; ".join(errs)
            last_err = errs
        return None, None

    with ThreadPoolExecutor(max_workers=workers) as ex:
        texts = list(ex.map(attempt_loop, skeletons))
    manual = set()
    for i, (sub, body) in enumerate(texts):
        if body is None:
            texts[i] = manual_text(skeletons[i])
            manual.add(skeletons[i]["ticket_id"])

    def full(i):
        return f"{texts[i][0] or ''}\n{texts[i][1]}"

    dup_rounds = []
    for rnd in range(1, 4):
        vecs = embed_cached([full(i) for i in range(len(texts))], emb_cache)
        mat = np.vstack(vecs)
        dups = [i for i in range(1, len(texts)) if skeletons[i]["ticket_id"] not in manual
                and float(np.max(mat[:i] @ mat[i])) >= DUP_THRESHOLD]
        dup_rounds.append(len(dups))
        print(f"  duplicate round {rnd}: {len(dups)} texts with cosine >= {DUP_THRESHOLD} to an earlier ticket", flush=True)
        if not dups:
            break
        reasons["duplicate"] += len(dups)
        stats["rejected_duplicate"] += len(dups)
        jobs = [(skeletons[i], 10 * rnd, "too similar to another customer's message; write it differently",
                 None if skeletons[i].get("noise_type") in ("spam", "nonsense")      # hints would turn spam into a story
                 else skeleton.diversity_hint(skeletons[i]["ticket_id"], rnd)) for i in dups]
        with ThreadPoolExecutor(max_workers=workers) as ex:
            new = list(ex.map(lambda j: attempt_loop(*j), jobs))
        for i, (sub, body) in zip(dups, new):
            if body is not None:
                texts[i] = (sub, body)
    vecs = embed_cached([full(i) for i in range(len(texts))], emb_cache)
    mat = np.vstack(vecs)
    remaining = [skeletons[i]["ticket_id"] for i in range(1, len(texts)) if float(np.max(mat[:i] @ mat[i])) >= DUP_THRESHOLD]
    tickets = []
    for sk, (subject, body) in zip(skeletons, texts):
        tickets.append({"ticket_id": sk["ticket_id"], "channel": sk["channel"], "subject": subject, "body": body,
                        "order_id": sk["order_id"], "customer_id": sk["customer_id"], "created_at": sk["created_at"]})
    stats["accepted"] = len(tickets)
    stats["manual_fallback"] = len(manual)
    return tickets, {"stats": dict(stats), "reasons": dict(reasons), "manual": sorted(manual),
                     "duplicate_rounds": dup_rounds, "remaining_near_duplicates": remaining,
                     "dup_threshold": DUP_THRESHOLD}


def final_checks(tickets: list[dict], skeletons: list[dict]) -> dict:
    sk = {s["ticket_id"]: s for s in skeletons}
    fails = Counter()
    for t in tickets:
        s = sk[t["ticket_id"]]
        full = f"{t['subject'] or ''}\n{t['body']}"
        if check_leakage(full):
            fails["leakage"] += 1
        if check_length(t["body"], s["style"]):
            fails["length"] += 1
        if check_clues(full, s.get("required") or [], s.get("withheld") or []):
            fails["clue"] += 1
        if check_injection(t["body"], s.get("injection_text")):
            fails["injection"] += 1
    return dict(fails)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    skeletons, records = skeleton.main(a.seed)
    print(f"[1] {len(skeletons)} skeletons, {len(records)} CRM records")
    tickets, gen = generate_all(skeletons, a.workers)
    print(f"[2-3] generated {len(tickets)} tickets: {gen['stats']} rejection reasons {gen['reasons']}")
    fails = final_checks(tickets, skeletons)
    print(f"[3] final validator failures: {fails or 'none'}")
    counts = split.write(tickets, skeletons)
    print(f"[4] split: {counts}")
    split.write_data_card(skeletons, gen, fails)
    print("[5] data/DATA_CARD.md written")
    review_sample.main()
    print("[6] data/REVIEW.md written")


if __name__ == "__main__":
    main()

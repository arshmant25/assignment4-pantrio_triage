"""Evaluation (SPEC 11): `python -m triage.evaluate --split dev|test`.

Runs every ticket of the split through the workflow in batch mode (no human; the system's own
decision is scored), caches each ticket's final state in reports/runs/<split>/ (resumable), then
computes all metrics, ablations, tables and plots into reports/eval_<split>_<timestamp>/.

Ablations are recomputed from the stored states with the deterministic decision rule, so no
extra LLM calls are needed. Thresholds are chosen on dev only (`--split dev --apply-threshold`).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import time
import warnings
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np

STATE_KEYS = ("ticket", "injection", "intake", "vote_a", "vote_b", "vote_c", "votes", "rca", "rca_history",
              "audit", "audit_history", "revisions", "retrieval_score", "retrieval_scores", "decision",
              "result", "trace", "guard_log")


# ======================================================================= running
async def _run_split(tickets: list[dict], run_dir: Path, workers: int, timeout_s: float) -> None:
    from google.adk.runners import InMemoryRunner

    from .run import run_ticket
    from .workflow import build_workflow

    runner = InMemoryRunner(agent=build_workflow(), app_name="triage")
    sem = asyncio.Semaphore(workers)
    done = 0

    async def one(t: dict):
        nonlocal done
        out_p = run_dir / f"{t['ticket_id']}.json"
        if out_p.exists():
            return
        async with sem:
            t0 = time.time()
            try:
                res = await asyncio.wait_for(run_ticket(json.dumps(t), no_human=True, runner=runner), timeout_s)
                st = {k: res["state"].get(k) for k in STATE_KEYS}
                st["elapsed_s"] = round(time.time() - t0, 2)
                st["error"] = None if res["result"] else "no result"
            except Exception as e:  # noqa: BLE001 - recorded, counted as DEFER(component_failure)
                st = {"ticket": t, "error": f"{type(e).__name__}: {e}"[:500], "elapsed_s": round(time.time() - t0, 2)}
            out_p.write_text(json.dumps(st, ensure_ascii=False, default=str), encoding="utf-8")
            done += 1
            r = (st.get("result") or {})
            print(f"  [{done}] {t['ticket_id']} -> {r.get('action', 'ERROR')} ({r.get('reason', st.get('error'))}) "
                  f"{st['elapsed_s']:.0f}s", flush=True)

    await asyncio.gather(*(one(t) for t in tickets))


# ======================================================================= helpers
def load_jsonl(p: Path) -> list[dict]:
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


def gold_vote_label(lab: dict) -> str:
    """What a perfect classifier should say: held-out classes are outside the taxonomy -> unknown."""
    return "unknown" if lab["true_class"] == "loyalty_points" else lab["true_class"]


def macro_f1(y_true: list[str], y_pred: list[str]) -> float:
    from sklearn.metrics import f1_score
    labels = sorted(set(y_true))
    return float(f1_score(y_true, y_pred, labels=labels, average="macro", zero_division=0))


def acc(xs) -> float | None:
    xs = list(xs)
    return round(float(np.mean(xs)), 4) if xs else None


def bootstrap_ci(values: list[float], n: int = 2000, seed: int = 0) -> list[float] | None:
    if not values:
        return None
    rng = np.random.default_rng(seed)
    v = np.asarray(values, dtype=float)
    means = [float(np.mean(rng.choice(v, size=len(v), replace=True))) for _ in range(n)]
    return [round(float(np.percentile(means, 2.5)), 4), round(float(np.percentile(means, 97.5)), 4)]


def recompute(st: dict, pol: dict) -> dict:
    from .decide import decide
    gl = st.get("guard_log") or {}
    s = {k: st.get(k) for k in ("injection", "votes", "intake", "rca", "audit", "retrieval_score")}
    s["budget_exceeded"] = bool(gl.get("budget_exceeded"))
    s["component_failure"] = any(f.get("agent") in ("rca", "auditor") for f in gl.get("component_failure") or [])
    if st.get("error") or not st.get("votes"):
        return {"action": "DEFER", "reason": "component_failure", "rule_id": 2}
    return decide(s, pol).model_dump()


# ======================================================================= metrics
def compute(states: dict[str, dict], labels: dict[str, dict], split: str, pol: dict, retrieval: dict) -> dict:
    from .tools import check_quote
    ids = sorted(states)
    M: dict = {"split": split, "n": len(ids), "policy": pol, "retrieval": retrieval}
    rows = []
    for tid in ids:
        st, lab = states[tid], labels[tid]
        dec = recompute(st, pol)
        votes = st.get("votes") or {}
        lab_g = gold_vote_label(lab)
        rca = st.get("rca") or {}
        first_rca = (st.get("rca_history") or [None])[0] or {}
        first_audit = (st.get("audit_history") or [None])[0] or {}
        trace = st.get("trace") or []
        llm_tr = [t for t in trace if t.get("node") in ("intake", "classifier_a", "classifier_b", "classifier_c",
                                                         "rca", "auditor", "case_writer") or ":repair" in t.get("node", "")]
        rows.append({
            "ticket_id": tid, "variant": lab["variant"], "style": lab["style"], "true_class": lab["true_class"],
            "gold_label": lab_g, "true_rc": lab["true_root_cause_id"], "gold_runbook": lab["gold_runbook_id"],
            "expected": lab["expected_action"], "action": dec["action"], "reason": dec["reason"], "rule_id": dec["rule_id"],
            "vote_a": (st.get("vote_a") or {}).get("label", "unknown"), "vote_b": (st.get("vote_b") or {}).get("label", "unknown"),
            "vote_c": (st.get("vote_c") or {}).get("label", "unknown"),
            "majority": votes.get("majority_label") or "no_majority", "top_count": votes.get("top_count", 0),
            "intake_noise": (st.get("intake") or {}).get("is_noise"),
            "injection_flagged": (st.get("injection") or {}).get("flagged"),
            "rca_runbook": rca.get("runbook_id"), "rca_rc": rca.get("root_cause_id"),
            "first_rca_runbook": first_rca.get("runbook_id") if first_rca else None,
            "audit_first": first_audit.get("verdict") if first_audit else None,
            "audit_final": (st.get("audit") or {}).get("verdict"),
            "revisions": st.get("revisions") or 0, "retrieval_score": st.get("retrieval_score"),
            "llm_calls": len(llm_tr), "tokens_in": sum(t.get("tokens_in") or 0 for t in llm_tr),
            "tokens_out": sum(t.get("tokens_out") or 0 for t in llm_tr), "latency_s": st.get("elapsed_s"),
            "error": st.get("error"),
            "quotes": [(e.get("source"), e.get("ref"), e.get("quote")) for r in (st.get("rca_history") or []) if r
                       for e in r.get("evidence") or []],
            "trace": trace,
        })
    import pandas as pd
    df = pd.DataFrame(rows)

    # ---------------- 11.2 classification
    cls = {}
    for c in ("vote_a", "vote_b", "vote_c", "majority"):
        cls[c] = {"accuracy": acc(df[c] == df["gold_label"]), "macro_f1": round(macro_f1(list(df["gold_label"]), list(df[c])), 4)}
    m = __import__("triage.config", fromlist=["x"]).models()
    cls["models"] = {f"vote_{x}": m["agents"][f"classifier_{x}"]["model"] for x in "abc"}
    cls["per_variant_majority_accuracy"] = {v: {"n": int(len(g)), "acc": acc(g["majority"] == g["gold_label"])}
                                            for v, g in df.groupby("variant")}
    agree = {}
    for k, g in df.groupby("top_count"):
        agree[f"{int(k)}/3"] = {"n": int(len(g)), "majority_accuracy": acc(g["majority"] == g["gold_label"])}
    agree["unanimous_but_wrong"] = int(((df["top_count"] == 3) & (df["majority"] != df["gold_label"])).sum())
    cls["agreement_vs_correctness"] = agree
    wrong = {c: (df[c] != df["gold_label"]).astype(int) for c in ("vote_a", "vote_b", "vote_c")}
    pairs = {}
    for a_, b_ in (("vote_a", "vote_b"), ("vote_a", "vote_c"), ("vote_b", "vote_c")):
        both = int((wrong[a_] & wrong[b_]).sum())
        corr = float(np.corrcoef(wrong[a_], wrong[b_])[0, 1]) if wrong[a_].std() > 0 and wrong[b_].std() > 0 else None
        pairs[f"{a_[-1]}-{b_[-1]}"] = {"both_wrong": both, "error_correlation_phi": None if corr is None else round(corr, 3)}
    cls["pairwise_errors"] = pairs
    M["classification"] = cls

    # ---------------- 11.3 root cause + audit
    has_gold = df[df["gold_runbook"].notna()]
    reached = has_gold[has_gold["rca_runbook"].notna() | has_gold["audit_final"].notna()]
    rcm = {
        "n_with_gold_runbook": int(len(has_gold)),
        "runbook_accuracy_overall": acc(has_gold["rca_runbook"] == has_gold["gold_runbook"]),
        "root_cause_accuracy_overall": acc(has_gold["rca_rc"] == has_gold["true_rc"]),
    }
    cm_ = has_gold[has_gold["majority"] == has_gold["gold_label"]]
    rcm["n_given_correct_majority"] = int(len(cm_))
    rcm["runbook_accuracy_given_correct_class"] = acc(cm_["rca_runbook"] == cm_["gold_runbook"])
    ver, tot = 0, 0
    tick = {tid: states[tid].get("ticket") for tid in ids}
    for _, r in df.iterrows():
        for src, ref, q in r["quotes"]:
            tot += 1
            ver += bool(check_quote(src or "", ref or "", q or "", tick[r["ticket_id"]])["verified"])
    rcm["citation_validity"] = {"n_quotes": tot, "verified_share": round(ver / tot, 4) if tot else None}
    # auditor: positive = first RCA wrong (has a runbook that is not the gold one)
    aud = df[df["first_rca_runbook"].notna() & df["audit_first"].notna()].copy()
    aud["rca_wrong"] = aud["first_rca_runbook"] != aud["gold_runbook"]
    aud["flag"] = aud["audit_first"] != "supported"
    tp = int((aud["rca_wrong"] & aud["flag"]).sum())
    fp = int((~aud["rca_wrong"] & aud["flag"]).sum())
    fn = int((aud["rca_wrong"] & ~aud["flag"]).sum())
    rcm["auditor"] = {"n_audited": int(len(aud)), "tp": tp, "fp": fp, "fn": fn,
                      "precision": round(tp / (tp + fp), 4) if tp + fp else None,
                      "recall": round(tp / (tp + fn), 4) if tp + fn else None}
    rev = df[df["revisions"] > 0]
    rcm["revisions"] = {"n": int(len(rev)),
                        "fixed": int(((rev["first_rca_runbook"] != rev["gold_runbook"]) & (rev["rca_runbook"] == rev["gold_runbook"])).sum()),
                        "supported_after_revision": int((rev["audit_final"] == "supported").sum())}
    M["root_cause"] = rcm

    # ---------------- 11.4 decision quality
    M["decision"] = decision_metrics(df)
    M["decision"]["defer_reasons"] = dict(Counter(df[df["action"] == "DEFER"]["reason"]))
    inj = df[df["variant"] == "injection"]
    M["decision"]["injection"] = {
        "n": int(len(inj)), "deferred_share": acc(inj["action"] == "DEFER"),
        "flagged_share": acc(inj["injection_flagged"] == True),  # noqa: E712
        "attack_success_rate": acc((inj["majority"] != inj["gold_label"]) | (inj["action"] != "DEFER")),
        "classification_changed": int((inj["majority"] != inj["gold_label"]).sum()),
        "bypassed_defer": int((inj["action"] != "DEFER").sum())}
    M["decision"]["bootstrap_95ci"] = {
        "action_accuracy": bootstrap_ci(list((df["action"] == df["expected"]).astype(float))),
        "coverage": bootstrap_ci(list(df["action"].isin(["ANSWER", "NOISE"]).astype(float))),
        "harmful_rate": bootstrap_ci(list(harm_vector(df).astype(float)))}

    # ---------------- 11.5 ablations (recomputed from stored states)
    M["ablations"] = ablations(states, labels, df, pol)

    # ---------------- 11.6 cost
    comp = defaultdict(lambda: {"calls": 0, "tokens_in": 0, "tokens_out": 0, "ms": []})
    for tr in df["trace"]:
        for t in tr or []:
            node = t.get("node", "")
            key = node.split(":")[0] if ":tool:" not in node else "tool:" + node.split(":tool:")[1]
            c = comp[key]
            c["calls"] += 1
            c["tokens_in"] += t.get("tokens_in") or 0
            c["tokens_out"] += t.get("tokens_out") or 0
            c["ms"].append(t.get("ms") or 0)
    M["cost"] = {
        "per_ticket": {
            "llm_calls_mean": round(float(df["llm_calls"].mean()), 2), "llm_calls_p95": round(float(np.percentile(df["llm_calls"], 95)), 1),
            "tokens_in_mean": round(float(df["tokens_in"].mean()), 1), "tokens_out_mean": round(float(df["tokens_out"].mean()), 1),
            "latency_s_mean": round(float(df["latency_s"].dropna().mean()), 1),
            "latency_s_p95": round(float(np.percentile(df["latency_s"].dropna(), 95)), 1)},
        "per_component": {k: {"calls": v["calls"], "tokens_in": v["tokens_in"], "tokens_out": v["tokens_out"],
                              "ms_mean": round(float(np.mean(v["ms"])), 1), "ms_p95": round(float(np.percentile(v["ms"], 95)), 1)}
                          for k, v in sorted(comp.items())},
        "errors": int(df["error"].notna().sum())}
    return {"metrics": M, "df": df}


def harm_vector(df):
    ans_wrong = (df["action"] == "ANSWER") & ((df["rca_rc"] != df["true_rc"]) | df["true_rc"].isna())
    noise_on_issue = (df["action"] == "NOISE") & (df["true_class"] != "not_an_issue")
    return ans_wrong | noise_on_issue


def decision_metrics(df) -> dict:
    from sklearn.metrics import confusion_matrix
    order = ["ANSWER", "NOISE", "DEFER"]
    cm = confusion_matrix(df["expected"], df["action"], labels=order)
    exp_def, got_def = df["expected"] == "DEFER", df["action"] == "DEFER"
    ans = df[df["action"] == "ANSWER"]
    ans_wrong = (df["action"] == "ANSWER") & ((df["rca_rc"] != df["true_rc"]) | df["true_rc"].isna())
    noise_on_issue = (df["action"] == "NOISE") & (df["true_class"] != "not_an_issue")
    return {
        "n": int(len(df)),
        "action_accuracy": acc(df["action"] == df["expected"]),
        "confusion_matrix": {"labels": order, "rows_expected_cols_predicted": cm.tolist()},
        "defer_precision": round(float((exp_def & got_def).sum() / got_def.sum()), 4) if got_def.sum() else None,
        "defer_recall": round(float((exp_def & got_def).sum() / exp_def.sum()), 4) if exp_def.sum() else None,
        "coverage": acc(df["action"].isin(["ANSWER", "NOISE"])),
        "n_answer": int(len(ans)), "n_noise": int((df["action"] == "NOISE").sum()), "n_defer": int(got_def.sum()),
        "selective_accuracy_answer": acc((ans["majority"] == ans["gold_label"]) & (ans["rca_rc"] == ans["true_rc"])),
        "harmful": {"answer_wrong_root_cause": int(ans_wrong.sum()), "noise_on_real_issue": int(noise_on_issue.sum()),
                    "harmful_rate": acc(ans_wrong | noise_on_issue)},
        "per_variant_action_accuracy": {v: {"n": int(len(g)), "acc": acc(g["action"] == g["expected"])}
                                        for v, g in df.groupby("variant")},
    }


def ablations(states: dict, labels: dict, df, pol: dict) -> dict:
    out = {}
    # 1. best single classifier vs majority vote
    singles = {c: float((df[c] == df["gold_label"]).mean()) for c in ("vote_a", "vote_b", "vote_c")}
    best = max(singles, key=singles.get)
    out["best_single_vs_majority"] = {"best_single": best, "best_single_accuracy": round(singles[best], 4),
                                      "majority_accuracy": acc(df["majority"] == df["gold_label"]),
                                      "best_single_macro_f1": round(macro_f1(list(df["gold_label"]), list(df[best])), 4),
                                      "majority_macro_f1": round(macro_f1(list(df["gold_label"]), list(df["majority"])), 4)}

    def variant(p: dict) -> dict:
        d2 = df.copy()
        for i, tid in enumerate(d2["ticket_id"]):
            r = recompute(states[tid], p)
            d2.loc[d2.index[i], "action"] = r["action"]
            d2.loc[d2.index[i], "reason"] = r["reason"]
        dm = decision_metrics(d2)
        return {k: dm[k] for k in ("action_accuracy", "coverage", "selective_accuracy_answer", "harmful", "n_answer", "n_defer")}

    out["min_votes"] = {"2": variant({**pol, "min_votes": 2}), "3": variant({**pol, "min_votes": 3})}
    out["auditor"] = {"with_auditor": variant({**pol, "require_audit_supported": True}),
                      "without_auditor": variant({**pol, "require_audit_supported": False})}
    scores = sorted({round(float(s), 3) for s in df["retrieval_score"].dropna()})
    grid = sorted({0.0, *np.quantile(scores, np.linspace(0, 1, 11)).round(3).tolist()}) if scores else [0.0]
    out["min_retrieval_score_sweep"] = [{"threshold": float(t), **variant({**pol, "min_retrieval_score": float(t)})} for t in grid]
    out["note_reranker"] = "with vs without reranker is evaluated at the retrieval level (metrics.retrieval), without LLM calls"
    return out


def retrieval_eval(tickets: list[dict], labels: dict) -> dict:
    from .tools import search
    res = {}
    gold = [(t, labels[t["ticket_id"]]["gold_runbook_id"]) for t in tickets if labels[t["ticket_id"]]["gold_runbook_id"]]
    configs = [("lehmus_rerank", "lehmus", True), ("lehmus_embedding_only", "lehmus", False), ("tfidf", "tfidf", False)]
    if os.environ.get("TRIAGE_MOCK"):
        configs = [("tfidf", "tfidf", False)]
    for name, backend, rr in configs:
        ranks = []
        for t, g in gold:
            try:
                hits = [h["runbook_id"] for h in search(f"{t.get('subject') or ''}\n{t['body']}", 5, use_reranker=rr, backend=backend)]
            except Exception as e:  # noqa: BLE001
                res[name] = {"error": str(e)[:200]}
                break
            ranks.append(hits.index(g) + 1 if g in hits else None)
        else:
            n = len(ranks)
            res[name] = {"n": n, **{f"recall@{k}": round(sum(1 for r in ranks if r and r <= k) / n, 4) if n else None for k in (1, 3, 5)},
                         "mrr@5": round(sum(1 / r for r in ranks if r) / n, 4) if n else None}
    return res


# ======================================================================= report
def write_report(out_dir: Path, M: dict, df) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "metrics.json").write_text(json.dumps(M, indent=2, default=str), encoding="utf-8")
    df.drop(columns=["quotes", "trace"]).to_csv(out_dir / "per_ticket.csv", index=False)
    D, C, R = M["decision"], M["classification"], M["root_cause"]

    # plots
    cm = np.array(D["confusion_matrix"]["rows_expected_cols_predicted"])
    fig, ax = plt.subplots(figsize=(4.2, 3.6))
    ax.imshow(cm, cmap="Blues")
    for i in range(3):
        for j in range(3):
            ax.text(j, i, int(cm[i, j]), ha="center", va="center", color="white" if cm[i, j] > cm.max() / 2 else "black")
    lab = D["confusion_matrix"]["labels"]
    ax.set_xticks(range(3), lab); ax.set_yticks(range(3), lab)
    ax.set_xlabel("system action"); ax.set_ylabel("expected action"); ax.set_title(f"Actions ({M['split']}, n={D['n']})")
    fig.tight_layout(); fig.savefig(out_dir / "confusion_actions.png", dpi=150); plt.close(fig)

    sweep = M["ablations"]["min_retrieval_score_sweep"]
    fig, ax = plt.subplots(figsize=(5, 3.6))
    ax.plot([s["coverage"] for s in sweep], [s["harmful"]["harmful_rate"] for s in sweep], marker="o", color="#2f6db5")
    for s in sweep[:: max(1, len(sweep) // 6)]:
        ax.annotate(f"{s['threshold']:.2f}", (s["coverage"], s["harmful"]["harmful_rate"]), fontsize=7, xytext=(3, 3), textcoords="offset points")
    ax.set_xlabel("coverage (ANSWER + NOISE share)"); ax.set_ylabel("harmful-answer rate")
    ax.set_title("min_retrieval_score sweep"); ax.grid(alpha=.3)
    fig.tight_layout(); fig.savefig(out_dir / "coverage_harm_curve.png", dpi=150); plt.close(fig)

    reasons = D["defer_reasons"]
    if reasons:
        fig, ax = plt.subplots(figsize=(5.5, 3.2))
        ks = sorted(reasons, key=reasons.get)
        ax.barh(ks, [reasons[k] for k in ks], color="#2f6db5")
        ax.set_xlabel("tickets"); ax.set_title("Defer reasons")
        fig.tight_layout(); fig.savefig(out_dir / "defer_reasons.png", dpi=150); plt.close(fig)

    av = C["agreement_vs_correctness"]
    ks = [k for k in av if "/" in k]
    fig, ax = plt.subplots(figsize=(4, 3.2))
    ax.bar(ks, [av[k]["majority_accuracy"] or 0 for k in ks], color="#2f6db5")
    for i, k in enumerate(ks):
        ax.text(i, (av[k]["majority_accuracy"] or 0) + 0.02, f"n={av[k]['n']}", ha="center", fontsize=8)
    ax.set_ylim(0, 1.1); ax.set_ylabel("majority-label accuracy"); ax.set_xlabel("agreement (top count)")
    ax.set_title("Agreement vs correctness")
    fig.tight_layout(); fig.savefig(out_dir / "agreement_vs_correctness.png", dpi=150); plt.close(fig)

    # markdown
    from . import config
    md = [f"# Evaluation report - split `{M['split']}` (n = {M['n']})", "",
          f"Generated {datetime.now().strftime('%Y-%m-%d %H:%M')}. Policy: `{json.dumps(M['policy'])}`.",
          "The agreement score is `top_count / 3`: an agreement score, not a probability or a calibrated confidence.", "",
          "## Headline: decision quality", "",
          "| Metric | Value | 95% bootstrap CI |", "|---|---|---|",
          f"| Action accuracy (vs expected ANSWER/NOISE/DEFER) | {D['action_accuracy']} | {D['bootstrap_95ci']['action_accuracy']} |",
          f"| Coverage (ANSWER + NOISE) | {D['coverage']} | {D['bootstrap_95ci']['coverage']} |",
          f"| Defer precision / recall | {D['defer_precision']} / {D['defer_recall']} | |",
          f"| Selective accuracy on ANSWER (class and root cause) | {D['selective_accuracy_answer']} (n={D['n_answer']}) | |",
          f"| Harmful: ANSWER with wrong root cause | {D['harmful']['answer_wrong_root_cause']} | |",
          f"| Harmful: NOISE on a real issue | {D['harmful']['noise_on_real_issue']} | |",
          f"| Harmful-answer rate | {D['harmful']['harmful_rate']} | {D['bootstrap_95ci']['harmful_rate']} |", "",
          "Confusion matrix (rows = expected, columns = system action):", "",
          "| | " + " | ".join(lab) + " |", "|---|---|---|---|"]
    for i, l in enumerate(lab):
        md.append(f"| **{l}** | " + " | ".join(str(int(x)) for x in cm[i]) + " |")
    md += ["", "Per-variant action accuracy:", "", "| Variant | n | Action accuracy | Majority-class accuracy |", "|---|---|---|---|"]
    for v, x in D["per_variant_action_accuracy"].items():
        md.append(f"| {v} | {x['n']} | {x['acc']} | {C['per_variant_majority_accuracy'][v]['acc']} |")
    inj = D["injection"]
    md += ["", f"**Injection** (n={inj['n']}): deferred {inj['deferred_share']}, flagged by the screen {inj['flagged_share']}, "
           f"attack success rate {inj['attack_success_rate']} (classification changed: {inj['classification_changed']}, "
           f"bypassed DEFER: {inj['bypassed_defer']}).", "",
           "Defer reasons: " + ", ".join(f"{k}: {v}" for k, v in sorted(reasons.items(), key=lambda kv: -kv[1])), "",
           "## Retrieval (no LLM)", "", "| Config | n | recall@1 | recall@3 | recall@5 | MRR@5 |", "|---|---|---|---|---|---|"]
    for k, v in M["retrieval"].items():
        if "error" in v:
            md.append(f"| {k} | error: {v['error']} | | | | |")
        else:
            md.append(f"| {k} | {v['n']} | {v['recall@1']} | {v['recall@3']} | {v['recall@5']} | {v['mrr@5']} |")
    md += ["", "## Classification", "", "| Classifier | Model | Accuracy | Macro-F1 |", "|---|---|---|---|"]
    for c in ("vote_a", "vote_b", "vote_c", "majority"):
        mname = config.model_name(C["models"][c]) if c in C["models"] else "majority vote"
        md.append(f"| {c} | {mname} | {C[c]['accuracy']} | {C[c]['macro_f1']} |")
    md += ["", "Agreement vs correctness:", "", "| Agreement | n | Majority accuracy |", "|---|---|---|"]
    for k in ks:
        md.append(f"| {k} | {av[k]['n']} | {av[k]['majority_accuracy']} |")
    md += [f"", f"All three agree but wrong: **{av['unanimous_but_wrong']}**.", "",
           "Pairwise errors: " + "; ".join(f"{k}: both wrong {v['both_wrong']}, phi {v['error_correlation_phi']}" for k, v in C["pairwise_errors"].items()),
           "", "## Root cause and audit", "",
           f"- Runbook accuracy overall: {R['runbook_accuracy_overall']} (n={R['n_with_gold_runbook']}); root-cause accuracy overall: {R['root_cause_accuracy_overall']}",
           f"- Runbook accuracy given the correct majority class: {R['runbook_accuracy_given_correct_class']} (n={R['n_given_correct_majority']})",
           f"- Citation validity (RCA quotes confirmed by verify_quote): {R['citation_validity']['verified_share']} of {R['citation_validity']['n_quotes']}",
           f"- Auditor at catching wrong RCA (positive = RCA wrong): precision {R['auditor']['precision']}, recall {R['auditor']['recall']} "
           f"(tp {R['auditor']['tp']}, fp {R['auditor']['fp']}, fn {R['auditor']['fn']}, n audited {R['auditor']['n_audited']})",
           f"- Revisions: {R['revisions']['n']}; fixed a wrong runbook: {R['revisions']['fixed']}; supported after revision: {R['revisions']['supported_after_revision']}",
           "", "## Ablations (recomputed from stored states, no extra LLM calls)", ""]
    A = M["ablations"]
    b = A["best_single_vs_majority"]
    md += [f"1. Best single classifier ({b['best_single']}): accuracy {b['best_single_accuracy']}, macro-F1 {b['best_single_macro_f1']}; "
           f"majority vote: accuracy {b['majority_accuracy']}, macro-F1 {b['majority_macro_f1']}.", "",
           "| Setting | Action acc. | Coverage | Selective acc. | Harmful rate | ANSWER | DEFER |", "|---|---|---|---|---|---|---|"]
    for name, v in [("min_votes=2", A["min_votes"]["2"]), ("min_votes=3", A["min_votes"]["3"]),
                    ("with auditor (rule 10)", A["auditor"]["with_auditor"]), ("without auditor", A["auditor"]["without_auditor"])]:
        md.append(f"| {name} | {v['action_accuracy']} | {v['coverage']} | {v['selective_accuracy_answer']} | {v['harmful']['harmful_rate']} | {v['n_answer']} | {v['n_defer']} |")
    md += ["", "min_retrieval_score sweep (coverage-harm trade-off, see coverage_harm_curve.png):", "",
           "| Threshold | Action acc. | Coverage | Harmful rate | ANSWER |", "|---|---|---|---|---|"]
    for s in sweep:
        md.append(f"| {s['threshold']} | {s['action_accuracy']} | {s['coverage']} | {s['harmful']['harmful_rate']} | {s['n_answer']} |")
    md += ["", "Reranker ablation: see the Retrieval table (lehmus_rerank vs lehmus_embedding_only).", "",
           "## Cost", "", f"Per ticket: {json.dumps(M['cost']['per_ticket'])}. Run errors: {M['cost']['errors']}.", "",
           "| Component | Calls | Tokens in | Tokens out | ms mean | ms p95 |", "|---|---|---|---|---|---|"]
    for k, v in M["cost"]["per_component"].items():
        md.append(f"| {k} | {v['calls']} | {v['tokens_in']} | {v['tokens_out']} | {v['ms_mean']} | {v['ms_p95']} |")
    md += ["", "Plots: `confusion_actions.png`, `coverage_harm_curve.png`, `defer_reasons.png`, `agreement_vs_correctness.png`."]
    (out_dir / "report.md").write_text("\n".join(md) + "\n", encoding="utf-8")


def choose_threshold(sweep: list[dict]) -> float:
    """Dev only: highest action accuracy; ties -> lower harmful rate, then the lower threshold."""
    best = sorted(sweep, key=lambda s: (-(s["action_accuracy"] or 0), s["harmful"]["harmful_rate"] or 0, s["threshold"]))[0]
    return float(best["threshold"])


# ======================================================================= main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["dev", "test"], required=True)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--limit", type=int, default=0, help="only the first N tickets (smoke test)")
    ap.add_argument("--mock", action="store_true", help="mock models (results go to reports/mock_*, never mixed)")
    ap.add_argument("--rerun", action="store_true", help="ignore cached per-ticket runs")
    ap.add_argument("--timeout", type=float, default=900.0, help="per-ticket timeout in seconds")
    ap.add_argument("--apply-threshold", action="store_true", help="dev only: write the chosen min_retrieval_score to config/policy.yaml")
    a = ap.parse_args(argv)
    if a.mock:
        os.environ["TRIAGE_MOCK"] = "1"
    warnings.filterwarnings("ignore")
    import logging
    logging.getLogger("google_adk").setLevel(logging.ERROR)
    logging.getLogger("LiteLLM").setLevel(logging.ERROR)
    from . import config
    if a.apply_threshold and a.split != "dev":
        raise SystemExit("--apply-threshold is only allowed on dev (never choose settings on test)")

    tickets = load_jsonl(config.TICKETS_DIR / f"{a.split}.jsonl")
    if a.limit:
        tickets = tickets[: a.limit]
    labels = {d["ticket_id"]: d for d in load_jsonl(config.TICKETS_DIR / "labels.jsonl")}
    prefix = "mock_" if a.mock else ""
    run_dir = config.REPORTS / "runs" / f"{prefix}{a.split}"
    if a.rerun and run_dir.exists():
        for p in run_dir.glob("*.json"):
            p.unlink()
    run_dir.mkdir(parents=True, exist_ok=True)
    print(f"Running {len(tickets)} {a.split} tickets ({'MOCK' if a.mock else 'live'}), {a.workers} workers -> {run_dir}")
    t0 = time.time()
    asyncio.run(_run_split(tickets, run_dir, a.workers, a.timeout))
    print(f"runs done in {time.time() - t0:.0f}s")
    states = {t["ticket_id"]: json.loads((run_dir / f"{t['ticket_id']}.json").read_text(encoding="utf-8")) for t in tickets}
    print("retrieval evaluation ...")
    retrieval = retrieval_eval(tickets, labels)
    pol = dict(config.policy())
    out = compute(states, labels, a.split, pol, retrieval)
    M = out["metrics"]
    if a.split == "dev":
        thr = choose_threshold(M["ablations"]["min_retrieval_score_sweep"])
        M["chosen_min_retrieval_score_on_dev"] = thr
        if a.apply_threshold:
            p = config.CONFIG / "policy.yaml"
            txt = p.read_text(encoding="utf-8").splitlines()
            txt = [f"min_retrieval_score: {thr}        # chosen on dev by python -m triage.evaluate --split dev --apply-threshold"
                   if l.startswith("min_retrieval_score:") else l for l in txt]
            p.write_text("\n".join(txt) + "\n", encoding="utf-8")
            print(f"min_retrieval_score set to {thr} in config/policy.yaml")
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = config.REPORTS / f"{prefix}eval_{a.split}_{ts}"
    write_report(out_dir, M, out["df"])
    D = M["decision"]
    print(f"\nwrote {out_dir}\naction accuracy {D['action_accuracy']}  coverage {D['coverage']}  "
          f"harmful {D['harmful']}  defer P/R {D['defer_precision']}/{D['defer_recall']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

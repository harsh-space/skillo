"""
Skillo AI v2 — Experiments 1 & 2 Benchmark Runner
=================================================

Compares v2 dense embeddings (sentence-transformers/all-MiniLM-L6-v2)
against the frozen v1.1 TF-IDF baseline on the exact same datasets:
  - Experiment 1: Goal Classification (30 queries, Top-1 Acc, Macro F1, Latency)
  - Experiment 2: Hybrid Skill Gap Matching (14 binary + 10 PARTIAL_MATCH pairs)

Usage:
    python evaluation/experiments/run_v2_experiments.py
"""

import json
import os
import re
import statistics
import sys
import time
from pathlib import Path

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

PROJECT_ROOT = Path(__file__).parent.parent.parent
DATA_DIR = PROJECT_ROOT / "backend" / "app" / "data"
DATASETS_DIR = PROJECT_ROOT / "evaluation" / "datasets"
RESULTS_DIR = PROJECT_ROOT / "evaluation" / "results"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)


def load_json(path: Path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def compute_macro_metrics(role_ids, confusion):
    per_role = {}
    ps, rs, f1s = [], [], []
    for rid in role_ids:
        tp = confusion[rid].get(rid, 0)
        fn = sum(v for k, v in confusion[rid].items() if k != rid)
        fp = sum(confusion[o].get(rid, 0) for o in role_ids if o != rid)
        p = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        r = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = 2 * p * r / (p + r) if (p + r) > 0 else 0.0
        ps.append(p)
        rs.append(r)
        f1s.append(f1)
        per_role[rid] = {"tp": tp, "fp": fp, "fn": fn, "precision": round(p, 4), "recall": round(r, 4), "f1": round(f1, 4)}
    return {
        "macro_precision": round(sum(ps) / len(ps), 4),
        "macro_recall": round(sum(rs) / len(rs), 4),
        "macro_f1": round(sum(f1s) / len(f1s), 4),
        "per_role": per_role,
    }


def main():
    import numpy as np
    from sentence_transformers import SentenceTransformer

    print("=" * 64)
    print("  Skillo AI v2 — Experiments 1 & 2 (all-MiniLM-L6-v2)")
    print("=" * 64)

    t_load = time.perf_counter()
    model = SentenceTransformer("all-MiniLM-L6-v2", local_files_only=True)
    load_ms = (time.perf_counter() - t_load) * 1000
    print(f"\nModel loaded (offline cache) in {load_ms:.0f} ms")

    roles = load_json(DATA_DIR / "seed_roles.json")
    skills = load_json(DATA_DIR / "seed_skills.json")
    skill_by_id = {s["skill_id"]: s for s in skills}
    skill_by_name = {s["name"].lower(): s for s in skills}

    goal_cases = [
        c for c in load_json(DATASETS_DIR / "goal_classification_benchmark.json")
        if isinstance(c.get("expected_role_id"), str) and c.get("expected_role_id")
    ]
    skill_cases = load_json(DATASETS_DIR / "skill_gap_benchmark.json")

    # ── Experiment 1: Dense Goal Classification ──────────────────────────────
    print("\n[Experiment 1] Dense Goal Classification (pure MiniLM cosine)...")
    role_ids = [r["role_id"] for r in roles]
    role_texts = []
    for r in roles:
        req_names = [skill_by_id[sid]["name"] for sid in r.get("required_skills", []) if sid in skill_by_id]
        role_texts.append(
            f"{r['name']}. {r.get('description', '')} Key skills: {', '.join(req_names)}."
        )
    role_embs = model.encode(role_texts, normalize_embeddings=True)

    # Warm-up
    _ = model.encode(["warm up query"], normalize_embeddings=True)

    exp_role_ids = sorted({c["expected_role_id"] for c in goal_cases})
    confusion = {e: {p: 0 for p in exp_role_ids} for e in exp_role_ids}
    latencies = []
    correct = 0
    results = []

    for c in goal_cases:
        t0 = time.perf_counter()
        qv = model.encode([c["query"]], normalize_embeddings=True)[0]
        sims = role_embs @ qv
        best_idx = int(np.argmax(sims))
        pred_id = role_ids[best_idx]
        best_score = float(sims[best_idx])
        lat_ms = (time.perf_counter() - t0) * 1000
        latencies.append(lat_ms)

        ok = pred_id == c["expected_role_id"]
        if ok:
            correct += 1
        confusion[c["expected_role_id"]][pred_id] = confusion[c["expected_role_id"]].get(pred_id, 0) + 1
        results.append({
            "query": c["query"],
            "type": c.get("type", "clear"),
            "expected": c["expected_role_id"],
            "predicted": pred_id,
            "score": round(best_score, 4),
            "status": "PASS" if ok else "FAIL",
            "latency_ms": round(lat_ms, 2),
        })
        print(f"  [{'PASS' if ok else 'FAIL'}] ({best_score:.3f}) '{c['query'][:52]}' -> {pred_id}")

    macro = compute_macro_metrics(exp_role_ids, confusion)
    p50 = statistics.median(latencies)
    p95 = sorted(latencies)[min(int(0.95 * len(latencies)), len(latencies) - 1)]
    print(f"\n  → Pure MiniLM Acc: {correct}/{len(goal_cases)} ({correct/len(goal_cases)*100:.1f}%) | Macro F1: {macro['macro_f1']:.3f}")
    print(f"  → Latency P50: {p50:.1f}ms  P95: {p95:.1f}ms")

    # ── Experiment 2: Skill Gap Dense Cosine + Alias Inspection ─────────────
    print("\n[Experiment 2] Skill Gap Similarity Distribution (MiniLM)...")
    binary_cases = [c for c in skill_cases if c["expected_relationship"] in ("MATCH", "GAP")]
    partial_cases = [c for c in skill_cases if c["expected_relationship"] == "PARTIAL_MATCH"]

    def skill_text(name_or_id: str) -> str:
        s = skill_by_id.get(name_or_id) or skill_by_name.get(name_or_id.lower())
        if s:
            return f"{s['name']}: {s.get('description', '')}"
        return name_or_id

    for label, group in [("BINARY", binary_cases), ("PARTIAL_MATCH", partial_cases)]:
        print(f"\n  --- {label} ---")
        for c in group:
            embs = model.encode([skill_text(c["required_skill_id"]), skill_text(c["learner_skill"])], normalize_embeddings=True)
            sim = float(embs[0] @ embs[1])
            print(f"  [{c['expected_relationship']:13s}] sim={sim:.3f}  {c['required_skill']!r} vs {c['learner_skill']!r}")

    # Sweep thresholds on binary pairs (pure dense cosine, no alias boost)
    pair_scores = []
    for c in binary_cases:
        embs = model.encode([skill_text(c["required_skill_id"]), skill_text(c["learner_skill"])], normalize_embeddings=True)
        pair_scores.append((c["expected_relationship"], float(embs[0] @ embs[1])))

    print("\n  --- Threshold Sweep (Pure MiniLM Binary) ---")
    best_sweep = None
    for tau in [0.65, 0.70, 0.75, 0.78, 0.80, 0.82, 0.85]:
        tp = sum(1 for e, s in pair_scores if e == "MATCH" and s >= tau)
        fp = sum(1 for e, s in pair_scores if e == "GAP" and s >= tau)
        tn = sum(1 for e, s in pair_scores if e == "GAP" and s < tau)
        fn = sum(1 for e, s in pair_scores if e == "MATCH" and s < tau)
        p = tp / (tp + fp) if (tp + fp) else 0.0
        r = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = 2 * p * r / (p + r) if (p + r) else 0.0
        print(f"  tau={tau:.2f}  TP={tp} FP={fp} TN={tn} FN={fn}  P={p:.3f} R={r:.3f} F1={f1:.3f}")
        if best_sweep is None or f1 > best_sweep["f1"]:
            best_sweep = {"tau": tau, "precision": round(p, 4), "recall": round(r, 4), "f1": round(f1, 4)}

    out = {
        "model": "sentence-transformers/all-MiniLM-L6-v2",
        "model_load_ms": round(load_ms, 1),
        "experiment_1_goal_classification": {
            "total": len(goal_cases),
            "correct": correct,
            "accuracy": round(correct / len(goal_cases), 4),
            **macro,
            "p50_latency_ms": round(p50, 2),
            "p95_latency_ms": round(p95, 2),
            "results": results,
        },
        "experiment_2_best_threshold_pure_dense": best_sweep,
    }
    out_path = RESULTS_DIR / "v2_experiments_raw.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(f"\nSaved raw experiment results to: {out_path}")


if __name__ == "__main__":
    main()

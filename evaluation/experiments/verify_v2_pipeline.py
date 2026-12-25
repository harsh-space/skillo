"""
Skillo AI v2 — End-to-End Pipeline Evaluation & Gate Verification
==================================================================

Evaluates the actual v2 backend services:
  - `goal_parser._semantic_embed_parse` (MiniLM dense + fallback)
  - `gap_analysis.run_gap_analysis` (3-tier Hybrid Matcher, ADR-0002)
  - `path_generator.generate_learning_path` + `resource_ranker` (ADR-0003)

Saves results to `evaluation/results/v2_baseline_results.json` without
overwriting the frozen `v1.1_baseline_results.json`.
"""

import json
import os
import statistics
import sys
import time
from pathlib import Path

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from backend.app.services.db import db
from backend.app.services.embedding_service import get_embedding_backend
from backend.app.services.goal_parser import _semantic_embed_parse
from backend.app.services.gap_analysis import run_gap_analysis
from backend.app.services.path_generator import generate_learning_path

DATASETS_DIR = PROJECT_ROOT / "evaluation" / "datasets"
RESULTS_DIR = PROJECT_ROOT / "evaluation" / "results"


def eval_goals():
    cases = [
        c for c in json.load(open(DATASETS_DIR / "goal_classification_benchmark.json", encoding="utf-8"))
        if isinstance(c.get("expected_role_id"), str) and c.get("expected_role_id")
    ]
    roles = db.list_documents("roles")
    skills = db.list_documents("skills")

    # Warm-up
    _semantic_embed_parse(cases[0]["query"], roles, skills)

    role_ids = sorted({c["expected_role_id"] for c in cases})
    confusion = {e: {p: 0 for p in role_ids} for e in role_ids}
    latencies = []
    correct = 0

    for c in cases:
        t0 = time.perf_counter()
        parsed = _semantic_embed_parse(c["query"], roles, skills)
        latencies.append((time.perf_counter() - t0) * 1000)
        pred = parsed.target_role_id
        exp = c["expected_role_id"]
        if pred == exp:
            correct += 1
        confusion[exp][pred] = confusion[exp].get(pred, 0) + 1

    ps, rs, f1s = [], [], []
    for rid in role_ids:
        tp = confusion[rid].get(rid, 0)
        fn = sum(v for k, v in confusion[rid].items() if k != rid)
        fp = sum(confusion[o].get(rid, 0) for o in role_ids if o != rid)
        p = tp / (tp + fp) if (tp + fp) else 0.0
        r = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = 2 * p * r / (p + r) if (p + r) else 0.0
        ps.append(p)
        rs.append(r)
        f1s.append(f1)

    p50 = statistics.median(latencies)
    p95 = sorted(latencies)[min(int(0.95 * len(latencies)), len(latencies) - 1)]
    return {
        "total": len(cases),
        "correct": correct,
        "accuracy": round(correct / len(cases), 4),
        "macro_precision": round(sum(ps) / len(ps), 4),
        "macro_recall": round(sum(rs) / len(rs), 4),
        "macro_f1": round(sum(f1s) / len(f1s), 4),
        "p50_latency_ms": round(p50, 2),
        "p95_latency_ms": round(p95, 2),
    }


def eval_skill_gaps():
    cases = json.load(open(DATASETS_DIR / "skill_gap_benchmark.json", encoding="utf-8"))
    roles = db.list_documents("roles")
    skill_to_role = {}
    for r in roles:
        for sid in r.get("required_skills", []):
            skill_to_role.setdefault(sid, r["role_id"])

    binary = [c for c in cases if c["expected_relationship"] in ("MATCH", "GAP")]
    partial = [c for c in cases if c["expected_relationship"] == "PARTIAL_MATCH"]

    tp = fp = tn = fn = 0
    latencies = []
    for c in binary:
        rid = skill_to_role[c["required_skill_id"]]
        t0 = time.perf_counter()
        gap = run_gap_analysis([c["learner_skill"]], rid)
        latencies.append((time.perf_counter() - t0) * 1000)
        detail = next(d for d in gap.details if d.skill_id == c["required_skill_id"])
        pred = "MATCH" if detail.status == "matched" else "GAP"
        exp = c["expected_relationship"]
        if exp == "MATCH" and pred == "MATCH":
            tp += 1
        elif exp == "GAP" and pred == "GAP":
            tn += 1
        elif exp == "MATCH" and pred == "GAP":
            fn += 1
        else:
            fp += 1

    partial_flagged = 0
    partial_obs = []
    for c in partial:
        rid = skill_to_role[c["required_skill_id"]]
        gap = run_gap_analysis([c["learner_skill"]], rid)
        detail = next(d for d in gap.details if d.skill_id == c["required_skill_id"])
        if detail.is_partial_match:
            partial_flagged += 1
        partial_obs.append({
            "required_skill": c["required_skill"],
            "learner_skill": c["learner_skill"],
            "similarity": detail.similarity_score,
            "match_tier": detail.match_tier,
            "is_partial_match": detail.is_partial_match,
        })

    p = tp / (tp + fp) if (tp + fp) else 0.0
    r = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * p * r / (p + r) if (p + r) else 0.0
    p50 = statistics.median(latencies)
    p95 = sorted(latencies)[min(int(0.95 * len(latencies)), len(latencies) - 1)]
    return {
        "tp": tp, "fp": fp, "tn": tn, "fn": fn,
        "precision": round(p, 4),
        "recall": round(r, 4),
        "f1": round(f1, 4),
        "p50_latency_ms": round(p50, 2),
        "p95_latency_ms": round(p95, 2),
        "partial_flagged": partial_flagged,
        "partial_total": len(partial),
        "partial_observations": partial_obs,
    }


def eval_roadmaps():
    roles = db.list_documents("roles")
    skills = db.list_documents("skills")
    resources = db.list_documents("resources")
    prereqs = db.list_documents("prerequisites")
    skill_ids = {s["skill_id"] for s in skills}
    res_urls = {r["url"] for r in resources}
    prereq_map = {}
    for p in prereqs:
        prereq_map.setdefault(p["to_skill_id"], set()).add(p["from_skill_id"])

    violations = 0
    invalid_urls = 0
    latencies = []
    for role in roles:
        t0 = time.perf_counter()
        gap = run_gap_analysis([], role["role_id"])
        steps = generate_learning_path(
            missing_skill_ids=gap.missing_skills,
            current_skill_ids=[],
            gap_scores={d.name: d.similarity_score for d in gap.details},
        )
        latencies.append((time.perf_counter() - t0) * 1000)

        ids = [s.skill_id for s in steps]
        if len(ids) != len(set(ids)):
            violations += 1
        for i, s in enumerate(steps):
            if s.skill_id not in skill_ids:
                violations += 1
            if s.resource.url not in res_urls:
                invalid_urls += 1
            for pre in prereq_map.get(s.skill_id, set()):
                if pre in ids and ids.index(pre) > i:
                    violations += 1

    return {
        "roles_checked": len(roles),
        "total_violations": violations,
        "invalid_catalog_urls": invalid_urls,
        "p50_latency_ms": round(statistics.median(latencies), 2),
    }


def main():
    backend_name = get_embedding_backend()
    print("=" * 62)
    print(f"  Skillo AI v2 Pipeline Verification ({backend_name})")
    print("=" * 62)

    gc = eval_goals()
    sg = eval_skill_gaps()
    rm = eval_roadmaps()

    gates = {
        "goal_accuracy_ge_0_90": gc["accuracy"] >= 0.90,
        "goal_macro_f1_ge_0_90": gc["macro_f1"] >= 0.90,
        "goal_p50_lt_25ms": gc["p50_latency_ms"] < 25.0,
        "goal_p95_lt_50ms": gc["p95_latency_ms"] < 50.0,
        "skill_precision_ge_0_95": sg["precision"] >= 0.95,
        "skill_recall_ge_0_95": sg["recall"] >= 0.95,
        "skill_f1_ge_0_95": sg["f1"] >= 0.95,
        "roadmap_zero_violations": rm["total_violations"] == 0,
        "catalog_100pct_valid_urls": rm["invalid_catalog_urls"] == 0,
    }

    report = {
        "version": "v2.0.0-alpha",
        "embedding_backend": backend_name,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "goal_classification": gc,
        "skill_gap_analysis": sg,
        "roadmap_invariants": rm,
        "gates": gates,
        "all_gates_passed": all(gates.values()),
    }

    out_path = RESULTS_DIR / "v2_baseline_results.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    print(f"\n  Goal Classification : {gc['correct']}/{gc['total']} ({gc['accuracy']*100:.1f}%) | Macro F1: {gc['macro_f1']:.3f} | P50: {gc['p50_latency_ms']}ms | P95: {gc['p95_latency_ms']}ms")
    print(f"  Skill Gap (binary)  : P={sg['precision']:.3f} R={sg['recall']:.3f} F1={sg['f1']:.3f} | P50: {sg['p50_latency_ms']}ms | Partial flagged: {sg['partial_flagged']}/{sg['partial_total']}")
    print(f"  Roadmaps & Catalog  : {rm['total_violations']} violations | {rm['invalid_catalog_urls']} invalid URLs | P50: {rm['p50_latency_ms']}ms")
    print("\n  Gate Status:")
    for k, ok in gates.items():
        print(f"    [{'PASS' if ok else 'FAIL'}] {k}")
    print(f"\n  Saved to: {out_path}")


if __name__ == "__main__":
    main()

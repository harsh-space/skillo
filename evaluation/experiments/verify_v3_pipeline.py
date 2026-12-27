"""
Skillo AI v3 — End-to-End Pipeline Evaluation & Acceptance Gates
=================================================================

Evaluates the actual stateless v3 backend services with full provenance:
  - Goal Classification: ALL 40 cases (supported, ambiguous, out-of-scope separately)
  - Skill Gap Analysis: Binary P/R/F1 + Partial-match recall
  - Resource Ranking: MRR@3 & Precision@1 over curated relevance judgments
  - Roadmap DAG Invariants: cycles, unknown nodes, duplicates, closure, catalog URLs
  - Adversarial XAI Grounding: 100% rejection of ungrounded/malformed LLM payloads

Writes `evaluation/results/v3_baseline_results.json` with git SHA, dataset
hashes, embedding backend, and threshold configuration.
"""

import hashlib
import json
import os
import platform
import statistics
import subprocess
import sys
import time
from pathlib import Path

import networkx as nx

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from backend.app.services.db import db
from backend.app.services.embedding_service import get_embedding_backend
from backend.app.services.goal_parser import (
    DENSE_AMBIGUITY_MARGIN,
    DENSE_CONFIDENCE_THRESHOLD,
    _semantic_embed_parse,
)
from backend.app.services.gap_analysis import (
    DENSE_MATCH_THRESHOLD,
    DENSE_PARTIAL_THRESHOLD,
    run_gap_analysis,
)
from backend.app.services.path_generator import build_prerequisite_graph, generate_learning_path
from backend.app.services.resource_ranker import rank_resources_for_skill
from backend.app.services.xai import _validate_and_parse_xai_output

DATASETS_DIR = PROJECT_ROOT / "evaluation" / "datasets"
RESULTS_DIR = PROJECT_ROOT / "evaluation" / "results"


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def _git_sha() -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], cwd=PROJECT_ROOT, stderr=subprocess.DEVNULL
        )
        return out.decode().strip()
    except Exception:
        return "unknown"


def eval_goals():
    dataset = json.load(open(DATASETS_DIR / "goal_classification_benchmark.json", encoding="utf-8"))
    roles = db.list_documents("roles")
    skills = db.list_documents("skills")

    # Warm-up
    _semantic_embed_parse(dataset[0]["query"], roles, skills)

    supported = [c for c in dataset if isinstance(c.get("expected_role_id"), str) and c.get("expected_role_id")]
    ambiguous = [c for c in dataset if c.get("type") == "ambiguous"]
    out_of_scope = [c for c in dataset if c.get("expected_role_id") is None and c.get("type") != "ambiguous"]

    # 1. Supported single-label classification
    role_ids = sorted({c["expected_role_id"] for c in supported})
    confusion = {e: {p: 0 for p in role_ids} for e in role_ids}
    latencies = []
    correct = 0
    for c in supported:
        t0 = time.perf_counter()
        parsed = _semantic_embed_parse(c["query"], roles, skills)
        latencies.append((time.perf_counter() - t0) * 1000)
        pred = parsed.target_role_id
        exp = c["expected_role_id"]
        if pred == exp:
            correct += 1
        if pred in confusion[exp]:
            confusion[exp][pred] += 1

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

    # 2. Ambiguous cases (detected as ambiguous OR returned >=2 candidates)
    amb_detected = 0
    for c in ambiguous:
        parsed = _semantic_embed_parse(c["query"], roles, skills)
        if parsed.is_ambiguous or parsed.status == "ambiguous":
            amb_detected += 1

    # 3. Out-of-scope / null rejection
    oos_rejected = 0
    for c in out_of_scope:
        parsed = _semantic_embed_parse(c["query"], roles, skills)
        if parsed.status == "out_of_scope" or parsed.target_role_id is None:
            oos_rejected += 1

    p50 = statistics.median(latencies)
    p95 = sorted(latencies)[min(int(0.95 * len(latencies)), len(latencies) - 1)]
    return {
        "total_dataset_cases": len(dataset),
        "supported_total": len(supported),
        "supported_correct": correct,
        "accuracy": round(correct / len(supported), 4),
        "macro_precision": round(sum(ps) / len(ps), 4),
        "macro_recall": round(sum(rs) / len(rs), 4),
        "macro_f1": round(sum(f1s) / len(f1s), 4),
        "p50_latency_ms": round(p50, 2),
        "p95_latency_ms": round(p95, 2),
        "ambiguous_total": len(ambiguous),
        "ambiguous_detected": amb_detected,
        "out_of_scope_total": len(out_of_scope),
        "out_of_scope_rejected": oos_rejected,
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
    partial_details = []
    for c in partial:
        rid = skill_to_role[c["required_skill_id"]]
        gap = run_gap_analysis([c["learner_skill"]], rid)
        detail = next(d for d in gap.details if d.skill_id == c["required_skill_id"])
        if detail.is_partial_match:
            partial_flagged += 1
        partial_details.append({
            "required_skill": c["required_skill"],
            "learner_skill": c["learner_skill"],
            "similarity": detail.similarity_score,
            "match_tier": detail.match_tier,
            "is_partial_match": detail.is_partial_match,
        })

    p = tp / (tp + fp) if (tp + fp) else 0.0
    r = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * p * r / (p + r) if (p + r) else 0.0
    return {
        "tp": tp, "fp": fp, "tn": tn, "fn": fn,
        "precision": round(p, 4),
        "recall": round(r, 4),
        "f1": round(f1, 4),
        "p50_latency_ms": round(statistics.median(latencies), 2),
        "partial_flagged": partial_flagged,
        "partial_total": len(partial),
        "partial_recall": round(partial_flagged / max(len(partial), 1), 4),
        "partial_observations": partial_details,
    }


def eval_resource_ranking():
    cases = json.load(open(DATASETS_DIR / "resource_ranking_benchmark.json", encoding="utf-8"))
    all_res = db.list_documents("resources")
    skills = {s["skill_id"]: s for s in db.list_documents("skills")}

    rr_scores = []
    p1_hits = 0
    for c in cases:
        skill_res = [r for r in all_res if r.get("skill_id") == c["skill_id"]]
        if not skill_res:
            continue
        ranked = rank_resources_for_skill(
            skill_res,
            skill_name=c["skill_name"],
            skill_desc=skills.get(c["skill_id"], {}).get("description", ""),
            gap_score=c.get("gap_score", 0.0),
            prefer_remedial=c.get("prefer_remedial", False),
            preferred_type=c.get("preferred_type", "course"),
            use_dense=True,
        )
        expected = set(c["expected_top_resource_ids"])
        rr = 0.0
        for rank_idx, item in enumerate(ranked[:3], start=1):
            if item.get("resource_id") in expected:
                rr = 1.0 / rank_idx
                if rank_idx == 1:
                    p1_hits += 1
                break
        rr_scores.append(rr)

    total = len(rr_scores)
    return {
        "queries_evaluated": total,
        "mrr_at_3": round(sum(rr_scores) / max(total, 1), 4),
        "precision_at_1": round(p1_hits / max(total, 1), 4),
    }


def eval_roadmaps():
    g = build_prerequisite_graph()
    is_dag = nx.is_directed_acyclic_graph(g)
    roles = db.list_documents("roles")
    skills = db.list_documents("skills")
    resources = db.list_documents("resources")
    skill_ids = {s["skill_id"] for s in skills}
    res_urls = {r["url"] for r in resources if r.get("url")}
    prereq_map = {}
    for p in db.list_documents("prerequisites"):
        prereq_map.setdefault(p["to_skill_id"], set()).add(p["from_skill_id"])

    violations = 0 if is_dag else 1
    invalid_urls = 0
    missing_stage_or_hours = 0
    for role in roles:
        gap = run_gap_analysis([], role["role_id"])
        steps = generate_learning_path(
            missing_skill_ids=gap.missing_skills,
            current_skill_ids=[],
            gap_scores={d.name: d.similarity_score for d in gap.details},
        )
        ids = [s.skill_id for s in steps]
        if len(ids) != len(set(ids)):
            violations += 1
        for i, s in enumerate(steps):
            if s.skill_id not in skill_ids:
                violations += 1
            if s.resource.url is not None and s.resource.url not in res_urls:
                invalid_urls += 1
            if not s.difficulty_stage or s.estimated_hours <= 0:
                missing_stage_or_hours += 1
            for pre in prereq_map.get(s.skill_id, set()):
                if pre in ids and ids.index(pre) > i:
                    violations += 1

    return {
        "is_dag": is_dag,
        "roles_checked": len(roles),
        "total_violations": violations,
        "invalid_catalog_urls": invalid_urls,
        "missing_stage_or_hours": missing_stage_or_hours,
    }


def eval_xai_grounding():
    adversarial_payloads = [
        'not json at all',
        '{"explanation": "Too short"}',
        json.dumps({
            "explanation": "Recommended after Quantum Computing and before Blockchain Architecture for your backend role.",
            "referenced_prerequisites": ["Quantum Computing"],
            "referenced_downstream": [],
        }),
        json.dumps({
            "explanation": "Recommended after Python (basic) and before Invented Framework Mastery for your backend role.",
            "referenced_prerequisites": ["Python (basic)"],
            "referenced_downstream": ["Invented Framework Mastery"],
        }),
    ]
    rejected = sum(
        1 for p in adversarial_payloads
        if _validate_and_parse_xai_output(p, ["Python (basic)"], ["REST APIs"]) is None
    )
    valid = _validate_and_parse_xai_output(
        json.dumps({
            "explanation": "Recommended after Python (basic) and before REST APIs to strengthen your backend foundation.",
            "referenced_prerequisites": ["Python (basic)"],
            "referenced_downstream": ["REST APIs"],
        }),
        ["Python (basic)"],
        ["REST APIs"],
    )
    return {
        "adversarial_total": len(adversarial_payloads),
        "adversarial_rejected": rejected,
        "valid_accepted": valid is not None,
    }


def main():
    backend_name = get_embedding_backend()
    print("=" * 64)
    print(f"  Skillo AI v3 Pipeline Verification ({backend_name})")
    print("=" * 64)

    gc = eval_goals()
    sg = eval_skill_gaps()
    rr = eval_resource_ranking()
    rm = eval_roadmaps()
    xai = eval_xai_grounding()

    gates = {
        "goal_accuracy_ge_0_90": gc["accuracy"] >= 0.90,
        "goal_macro_f1_ge_0_90": gc["macro_f1"] >= 0.90,
        "skill_f1_ge_0_95": sg["f1"] >= 0.95,
        "resource_mrr_at_3_ge_0_85": rr["mrr_at_3"] >= 0.85,
        "roadmap_zero_violations": rm["total_violations"] == 0,
        "roadmap_is_dag": rm["is_dag"],
        "catalog_100pct_valid_urls": rm["invalid_catalog_urls"] == 0,
        "roadmap_stages_and_hours_present": rm["missing_stage_or_hours"] == 0,
        "xai_100pct_adversarial_rejected": xai["adversarial_rejected"] == xai["adversarial_total"],
    }

    report = {
        "version": "v3.0.0",
        "provenance": {
            "git_sha": _git_sha(),
            "embedding_backend": backend_name,
            "python_version": platform.python_version(),
            "platform": platform.platform(),
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "thresholds": {
                "dense_confidence": DENSE_CONFIDENCE_THRESHOLD,
                "dense_ambiguity_margin": DENSE_AMBIGUITY_MARGIN,
                "dense_match": DENSE_MATCH_THRESHOLD,
                "dense_partial": DENSE_PARTIAL_THRESHOLD,
            },
            "dataset_hashes": {
                "goal_benchmark": _sha256_file(DATASETS_DIR / "goal_classification_benchmark.json"),
                "skill_gap_benchmark": _sha256_file(DATASETS_DIR / "skill_gap_benchmark.json"),
                "resource_ranking_benchmark": _sha256_file(DATASETS_DIR / "resource_ranking_benchmark.json"),
            },
        },
        "goal_classification": gc,
        "skill_gap_analysis": sg,
        "resource_ranking": rr,
        "roadmap_invariants": rm,
        "xai_grounding": xai,
        "gates": gates,
        "all_gates_passed": all(gates.values()),
    }

    out_path = RESULTS_DIR / "v3_baseline_results.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    print(f"\n  Goal (supported)    : {gc['supported_correct']}/{gc['supported_total']} ({gc['accuracy']*100:.1f}%) | Macro F1: {gc['macro_f1']:.3f} | P50: {gc['p50_latency_ms']}ms")
    print(f"  Goal (ambiguous)    : {gc['ambiguous_detected']}/{gc['ambiguous_total']} detected")
    print(f"  Goal (out-of-scope) : {gc['out_of_scope_rejected']}/{gc['out_of_scope_total']} rejected")
    print(f"  Skill Gap (binary)  : P={sg['precision']:.3f} R={sg['recall']:.3f} F1={sg['f1']:.3f} | Partial: {sg['partial_flagged']}/{sg['partial_total']} ({sg['partial_recall']*100:.0f}%)")
    print(f"  Resource Ranking    : MRR@3={rr['mrr_at_3']:.3f} | P@1={rr['precision_at_1']:.3f} ({rr['queries_evaluated']} queries)")
    print(f"  Roadmaps & DAG      : DAG={rm['is_dag']} | {rm['total_violations']} violations | {rm['invalid_catalog_urls']} invalid URLs | {rm['missing_stage_or_hours']} missing stage/hrs")
    print(f"  XAI Grounding       : {xai['adversarial_rejected']}/{xai['adversarial_total']} adversarial rejected | valid accepted={xai['valid_accepted']}")
    print("\n  Gate Status:")
    for k, ok in gates.items():
        print(f"    [{'PASS' if ok else 'FAIL'}] {k}")
    print(f"\n  Saved to: {out_path}")


if __name__ == "__main__":
    main()

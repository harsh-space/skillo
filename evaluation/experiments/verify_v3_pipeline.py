"""
Skillo AI v3 — End-to-End Pipeline Evaluation & Acceptance Gates
=================================================================

Evaluates the actual stateless v3 backend services with full provenance:
  - Goal Classification: expanded benchmark (supported, ambiguous, OOS gated separately)
  - Goal Holdout Split: independent unseen queries (not used for tuning)
  - Failure Cases (`failure_cases.json`): edge cases, typos, overspecified, OOS (M9)
  - Skill Gap Analysis: binary P/R/F1, partial recall, per-tier breakdown &
    threshold calibration sweep (M2)
  - Resource Ranking: MRR@3 & Precision@1 across multi-resource skills (M1)
  - Roadmap DAG Invariants: acyclicity, duplicates, unknown nodes, full recursive
    prerequisite closure, catalog URL membership, and stage/hours presence
  - XAI Adversarial Grounding (`xai_adversarial_benchmark.json`): schema conformity
    and prose/reference hallucination leak rate (H9)
  - Operational HTTP Costs (`TestClient`): model load time + full HTTP P50/P95
    across `/goal`, `/recommend`, `/feedback`, and `/explain` (M7)

Writes `evaluation/results/v3_baseline_results.json` with git SHA, full
line-ending-normalized SHA-256 dataset & taxonomy hashes, embedding backend,
and threshold configuration.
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
from fastapi.testclient import TestClient

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from backend.app.main import app
from backend.app.services.db import db
from backend.app.services.embedding_service import get_embedding_diagnostics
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
    """Line-ending-normalized SHA-256 so hashes match across Windows CRLF and Unix LF."""
    normalized = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(normalized).hexdigest()


def _current_hashes() -> tuple[dict[str, str], dict[str, str]]:
    dataset_hashes = {
        "goal_benchmark": _sha256_file(DATASETS_DIR / "goal_classification_benchmark.json"),
        "goal_holdout_benchmark": _sha256_file(DATASETS_DIR / "goal_holdout_benchmark.json"),
        "failure_cases": _sha256_file(DATASETS_DIR / "failure_cases.json"),
        "skill_gap_benchmark": _sha256_file(DATASETS_DIR / "skill_gap_benchmark.json"),
        "resource_ranking_benchmark": _sha256_file(DATASETS_DIR / "resource_ranking_benchmark.json"),
        "xai_adversarial_benchmark": _sha256_file(DATASETS_DIR / "xai_adversarial_benchmark.json"),
    }
    data_dir = PROJECT_ROOT / "backend" / "app" / "data"
    taxonomy_hashes = {
        "seed_roles": _sha256_file(data_dir / "seed_roles.json"),
        "seed_skills": _sha256_file(data_dir / "seed_skills.json"),
        "seed_prerequisites": _sha256_file(data_dir / "seed_prerequisites.json"),
        "seed_resources": _sha256_file(data_dir / "seed_resources.json"),
    }
    return dataset_hashes, taxonomy_hashes


def verify_provenance(artifact_path: Path) -> int:
    """Exit 0 iff every dataset and taxonomy hash in artifact matches current files."""
    if not artifact_path.exists():
        print(f"[FAIL] Artifact not found: {artifact_path}")
        return 1
    report = json.load(open(artifact_path, encoding="utf-8"))
    prov = report.get("provenance", {})
    cur_ds, cur_tx = _current_hashes()
    mismatches = []
    for k, expected in cur_ds.items():
        got = prov.get("dataset_hashes", {}).get(k)
        if got != expected:
            mismatches.append(f"dataset.{k}: recorded={got} current={expected}")
    for k, expected in cur_tx.items():
        got = prov.get("taxonomy_hashes", {}).get(k)
        if got != expected:
            mismatches.append(f"taxonomy.{k}: recorded={got} current={expected}")
    if mismatches:
        print("[FAIL] Provenance hash mismatch:")
        for m in mismatches:
            print(f"  - {m}")
        return 1
    print("[PASS] All dataset and taxonomy SHA-256 hashes match current source files.")
    return 0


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

    _semantic_embed_parse(dataset[0]["query"], roles, skills)

    supported = [c for c in dataset if isinstance(c.get("expected_role_id"), str) and c.get("expected_role_id")]
    ambiguous = [c for c in dataset if c.get("type") == "ambiguous"]
    out_of_scope = [c for c in dataset if c.get("expected_role_id") is None and c.get("type") != "ambiguous"]

    role_ids = sorted({c["expected_role_id"] for c in supported})
    confusion = {e: {p: 0 for p in role_ids} for e in role_ids}
    latencies = []
    correct = 0
    supported_failures = []
    for c in supported:
        t0 = time.perf_counter()
        parsed = _semantic_embed_parse(c["query"], roles, skills)
        latencies.append((time.perf_counter() - t0) * 1000)
        pred = parsed.target_role_id
        exp = c["expected_role_id"]
        if pred == exp:
            correct += 1
        else:
            supported_failures.append({"query": c["query"], "expected": exp, "predicted": pred, "status": parsed.status})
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

    amb_detected = 0
    amb_misses = []
    for c in ambiguous:
        parsed = _semantic_embed_parse(c["query"], roles, skills)
        if parsed.is_ambiguous or parsed.status == "ambiguous":
            amb_detected += 1
        else:
            amb_misses.append({"query": c["query"], "status": parsed.status, "confidence": parsed.confidence})

    oos_rejected = 0
    oos_misses = []
    for c in out_of_scope:
        parsed = _semantic_embed_parse(c["query"], roles, skills)
        if parsed.status == "out_of_scope" or parsed.target_role_id is None:
            oos_rejected += 1
        else:
            oos_misses.append({"query": c["query"], "predicted": parsed.target_role_id, "confidence": parsed.confidence})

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
        "ambiguous_detection_rate": round(amb_detected / max(len(ambiguous), 1), 4),
        "out_of_scope_total": len(out_of_scope),
        "out_of_scope_rejected": oos_rejected,
        "out_of_scope_rejection_rate": round(oos_rejected / max(len(out_of_scope), 1), 4),
        "supported_failures": supported_failures,
        "ambiguous_misses": amb_misses,
        "out_of_scope_misses": oos_misses,
    }


def eval_goal_holdout():
    holdout_path = DATASETS_DIR / "goal_holdout_benchmark.json"
    if not holdout_path.exists():
        return None
    dataset = json.load(open(holdout_path, encoding="utf-8"))
    roles = db.list_documents("roles")
    skills = db.list_documents("skills")

    supported = [c for c in dataset if isinstance(c.get("expected_role_id"), str)]
    oos = [c for c in dataset if c.get("expected_role_id") is None]

    sup_correct = 0
    sup_failures = []
    for c in supported:
        parsed = _semantic_embed_parse(c["query"], roles, skills)
        if parsed.target_role_id == c["expected_role_id"]:
            sup_correct += 1
        else:
            sup_failures.append({
                "query": c["query"],
                "expected": c["expected_role_id"],
                "predicted": parsed.target_role_id,
                "status": parsed.status,
                "confidence": parsed.confidence,
            })

    oos_rejected = 0
    oos_failures = []
    for c in oos:
        parsed = _semantic_embed_parse(c["query"], roles, skills)
        if parsed.status == "out_of_scope":
            oos_rejected += 1
        else:
            oos_failures.append({
                "query": c["query"],
                "predicted": parsed.target_role_id,
                "status": parsed.status,
                "confidence": parsed.confidence,
            })

    return {
        "note": "Independent held-out split NOT used for threshold tuning (small sample).",
        "supported_correct": sup_correct,
        "supported_total": len(supported),
        "supported_accuracy": round(sup_correct / max(len(supported), 1), 4),
        "out_of_scope_rejected": oos_rejected,
        "out_of_scope_total": len(oos),
        "out_of_scope_rejection_rate": round(oos_rejected / max(len(oos), 1), 4),
        "supported_failures": sup_failures,
        "out_of_scope_failures": oos_failures,
    }


def eval_failure_cases():
    """Evaluate `failure_cases.json` directly inside the main gate runner (M9)."""
    path = DATASETS_DIR / "failure_cases.json"
    cases = json.load(open(path, encoding="utf-8"))
    roles = db.list_documents("roles")
    skills = db.list_documents("skills")

    passed = 0
    failures = []
    for c in cases:
        parsed = _semantic_embed_parse(c["query"], roles, skills)
        ctype = c.get("type", "")
        if "expected_role_ids" in c:
            ok = parsed.status == "ambiguous" or parsed.target_role_id in c["expected_role_ids"]
        elif c.get("expected_role_id") is None:
            ok = parsed.status in ("out_of_scope", "ambiguous") or parsed.target_role_id is None
        else:
            ok = parsed.target_role_id == c["expected_role_id"]

        if ok:
            passed += 1
        else:
            failures.append({
                "type": ctype,
                "query": c["query"],
                "expected": c.get("expected_role_ids", c.get("expected_role_id")),
                "predicted": parsed.target_role_id,
                "status": parsed.status,
            })

    total = len(cases)
    return {
        "total": total,
        "passed": passed,
        "pass_rate": round(passed / max(total, 1), 4),
        "failures": failures,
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
    tier_counts: dict[str, int] = {}
    latencies = []
    for c in binary:
        rid = skill_to_role[c["required_skill_id"]]
        t0 = time.perf_counter()
        gap = run_gap_analysis([c["learner_skill"]], rid)
        latencies.append((time.perf_counter() - t0) * 1000)
        detail = next(d for d in gap.details if d.skill_id == c["required_skill_id"])
        tier = detail.match_tier or "unknown"
        tier_counts[tier] = tier_counts.get(tier, 0) + 1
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
        tier = detail.match_tier or "unknown"
        tier_counts[tier] = tier_counts.get(tier, 0) + 1
        if detail.is_partial_match:
            partial_flagged += 1
        partial_details.append({
            "required_skill": c["required_skill"],
            "learner_skill": c["learner_skill"],
            "similarity": detail.similarity_score,
            "match_tier": tier,
            "is_partial_match": detail.is_partial_match,
        })

    # Partial-match threshold calibration evidence (M2)
    sweep = []
    for th in (0.40, 0.44, 0.48, 0.52, 0.56):
        hits = sum(
            1 for d in partial_details
            if d["match_tier"] == "related_skill" or d["similarity"] >= th
        )
        sweep.append({
            "partial_threshold": th,
            "partial_flagged": hits,
            "partial_recall": round(hits / max(len(partial_details), 1), 4),
        })

    p = tp / (tp + fp) if (tp + fp) else 0.0
    r = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * p * r / (p + r) if (p + r) else 0.0
    return {
        "binary_total": len(binary),
        "tp": tp, "fp": fp, "tn": tn, "fn": fn,
        "precision": round(p, 4),
        "recall": round(r, 4),
        "f1": round(f1, 4),
        "p50_latency_ms": round(statistics.median(latencies), 2),
        "partial_flagged": partial_flagged,
        "partial_total": len(partial),
        "partial_recall": round(partial_flagged / max(len(partial), 1), 4),
        "tier_breakdown": tier_counts,
        "partial_threshold_sweep": sweep,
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

    violations = 0 if is_dag else 1
    closure_violations = 0
    non_catalog_urls = 0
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
                non_catalog_urls += 1
            if not s.difficulty_stage or s.estimated_hours <= 0:
                missing_stage_or_hours += 1
            if s.skill_id in g:
                for anc in nx.ancestors(g, s.skill_id):
                    if anc not in ids[:i]:
                        closure_violations += 1
                        violations += 1

    return {
        "is_dag": is_dag,
        "roles_checked": len(roles),
        "total_violations": violations,
        "prerequisite_closure_violations": closure_violations,
        "non_catalog_urls": non_catalog_urls,
        "missing_stage_or_hours": missing_stage_or_hours,
    }


def eval_xai_grounding():
    """Adversarial schema, reference, and prose-level entity grounding benchmark (H9)."""
    cases = json.load(open(DATASETS_DIR / "xai_adversarial_benchmark.json", encoding="utf-8"))
    all_skill_names = [s["name"] for s in db.list_documents("skills")]

    adv_total = adv_rejected = 0
    valid_total = valid_accepted = 0
    leaks = []
    for c in cases:
        res = _validate_and_parse_xai_output(
            c["payload"],
            c["allowed_prereqs"],
            c["allowed_downstream"],
            current_skill_name="Python (advanced)",
            taxonomy_skill_names=all_skill_names,
        )
        accepted = res is not None
        if c["expected_accept"]:
            valid_total += 1
            if accepted:
                valid_accepted += 1
        else:
            adv_total += 1
            if not accepted:
                adv_rejected += 1
            else:
                leaks.append(c["id"])

    return {
        "scope_note": "Validates JSON schema, approved prerequisite/downstream references, and unapproved taxonomy skill mentions in prose.",
        "adversarial_total": adv_total,
        "adversarial_rejected": adv_rejected,
        "hallucination_leak_rate": round((adv_total - adv_rejected) / max(adv_total, 1), 4),
        "schema_conformity_rate": round((adv_rejected + valid_accepted) / max(adv_total + valid_total, 1), 4),
        "valid_total": valid_total,
        "valid_accepted": valid_accepted,
        "leaks": leaks,
    }


def eval_operational_costs(emb_diag: dict):
    """Measure full end-to-end HTTP request latencies via FastAPI TestClient (M7)."""
    client = TestClient(app)

    def _bench(fn, n: int = 5) -> dict:
        fn()  # warm-up
        times = []
        for _ in range(n):
            t0 = time.perf_counter()
            fn()
            times.append((time.perf_counter() - t0) * 1000)
        s = sorted(times)
        return {
            "p50_ms": round(statistics.median(s), 2),
            "p95_ms": round(s[min(int(0.95 * len(s)), len(s) - 1)], 2),
        }

    goal_cost = _bench(lambda: client.post("/api/v1/goal", json={"goal_text": "I want to become a backend developer"}))
    rec_cost = _bench(
        lambda: client.post(
            "/api/v1/recommend",
            json={"target_role_id": "role_backend_developer", "current_skills": ["HTML", "CSS", "Python (basic)"]},
        )
    )
    sample_rec = client.post(
        "/api/v1/recommend",
        json={"target_role_id": "role_backend_developer", "current_skills": ["HTML", "CSS", "Python (basic)"]},
    ).json()
    steps = sample_rec["roadmap"]
    fb_cost = _bench(
        lambda: client.post(
            "/api/v1/feedback",
            json={"steps": steps, "step_id": steps[0]["step_id"], "event": "quiz_score", "value": 75},
        )
    )
    exp_cost = _bench(
        lambda: client.post(
            "/api/v1/explain",
            json={"step": steps[0], "target_role": sample_rec["target_role"], "all_steps": steps},
        )
    )
    return {
        "model_load_duration_ms": emb_diag.get("load_duration_ms"),
        "http_goal": goal_cost,
        "http_recommend": rec_cost,
        "http_feedback": fb_cost,
        "http_explain_template": exp_cost,
        "note": "Measured via in-process FastAPI TestClient (includes routing, validation, JSON serialization; excludes network RTT and live LLM calls).",
    }


def main():
    out_path = RESULTS_DIR / "v3_baseline_results.json"
    if "--verify-provenance" in sys.argv:
        sys.exit(verify_provenance(out_path))

    emb_diag = get_embedding_diagnostics()
    backend_name = emb_diag["backend"]
    print("=" * 68)
    print(f"  Skillo AI v3 Pipeline Verification ({backend_name})")
    if emb_diag["fallback_active"]:
        print("  WARNING: Running in TF-IDF fallback mode (not dense release backend).")
    print("=" * 68)

    gc = eval_goals()
    gh = eval_goal_holdout()
    fc = eval_failure_cases()
    sg = eval_skill_gaps()
    rr = eval_resource_ranking()
    rm = eval_roadmaps()
    xai = eval_xai_grounding()
    ops = eval_operational_costs(emb_diag)

    gates = {
        "goal_accuracy_ge_0_90": gc["accuracy"] >= 0.90,
        "goal_macro_f1_ge_0_90": gc["macro_f1"] >= 0.90,
        "goal_ambiguous_detection_ge_0_50": gc["ambiguous_detection_rate"] >= 0.50,
        "goal_out_of_scope_rejection_ge_0_50": gc["out_of_scope_rejection_rate"] >= 0.50,
        "holdout_supported_ge_0_75": (gh is None) or (gh["supported_accuracy"] >= 0.75),
        "holdout_oos_ge_0_50": (gh is None) or (gh["out_of_scope_rejection_rate"] >= 0.50),
        "failure_cases_pass_rate_ge_0_75": fc["pass_rate"] >= 0.75,
        "skill_f1_ge_0_95": sg["f1"] >= 0.95,
        "resource_mrr_at_3_ge_0_85": rr["mrr_at_3"] >= 0.85,
        "roadmap_zero_violations": rm["total_violations"] == 0,
        "roadmap_is_dag": rm["is_dag"],
        "roadmap_prerequisite_closure_valid": rm["prerequisite_closure_violations"] == 0,
        "catalog_url_membership_100pct": rm["non_catalog_urls"] == 0,
        "roadmap_stages_and_hours_present": rm["missing_stage_or_hours"] == 0,
        "xai_zero_hallucination_leaks": xai["hallucination_leak_rate"] == 0.0,
    }

    cur_dataset_hashes, cur_taxonomy_hashes = _current_hashes()
    report = {
        "version": "v3.1.0",
        "provenance": {
            "git_sha": _git_sha(),
            "embedding_backend": backend_name,
            "dense_embeddings_active": emb_diag["dense_embeddings_active"],
            "fallback_active": emb_diag["fallback_active"],
            "python_version": platform.python_version(),
            "platform": platform.platform(),
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "thresholds": {
                "dense_confidence": DENSE_CONFIDENCE_THRESHOLD,
                "dense_ambiguity_margin": DENSE_AMBIGUITY_MARGIN,
                "dense_match": DENSE_MATCH_THRESHOLD,
                "dense_partial": DENSE_PARTIAL_THRESHOLD,
            },
            "dataset_hashes": cur_dataset_hashes,
            "taxonomy_hashes": cur_taxonomy_hashes,
        },
        "goal_classification": gc,
        "goal_holdout": gh,
        "failure_cases": fc,
        "skill_gap_analysis": sg,
        "resource_ranking": rr,
        "roadmap_invariants": rm,
        "xai_grounding": xai,
        "operational_costs": ops,
        "gates": gates,
        "all_gates_passed": all(gates.values()),
    }

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    print(f"\n  Goal (supported)    : {gc['supported_correct']}/{gc['supported_total']} ({gc['accuracy']*100:.1f}%) | Macro F1: {gc['macro_f1']:.3f} | P50: {gc['p50_latency_ms']}ms")
    print(f"  Goal (ambiguous)    : {gc['ambiguous_detected']}/{gc['ambiguous_total']} ({gc['ambiguous_detection_rate']*100:.0f}%)")
    print(f"  Goal (out-of-scope) : {gc['out_of_scope_rejected']}/{gc['out_of_scope_total']} ({gc['out_of_scope_rejection_rate']*100:.0f}%)")
    if gh:
        print(f"  Goal (holdout)      : {gh['supported_correct']}/{gh['supported_total']} ({gh['supported_accuracy']*100:.1f}%) supported | {gh['out_of_scope_rejected']}/{gh['out_of_scope_total']} OOS rejected")
    print(f"  Failure Cases (M9)  : {fc['passed']}/{fc['total']} ({fc['pass_rate']*100:.1f}%)")
    print(f"  Skill Gap (binary)  : {sg['binary_total']} pairs | P={sg['precision']:.3f} R={sg['recall']:.3f} F1={sg['f1']:.3f} | Partial: {sg['partial_flagged']}/{sg['partial_total']} ({sg['partial_recall']*100:.0f}%)")
    print(f"  Resource Ranking    : MRR@3={rr['mrr_at_3']:.3f} | P@1={rr['precision_at_1']:.3f} ({rr['queries_evaluated']} queries)")
    print(f"  Roadmaps & DAG      : DAG={rm['is_dag']} | {rm['total_violations']} violations | closure={rm['prerequisite_closure_violations']} | non-catalog URLs={rm['non_catalog_urls']} | missing stage/hrs={rm['missing_stage_or_hours']}")
    print(f"  XAI Adversarial (H9): {xai['adversarial_rejected']}/{xai['adversarial_total']} rejected | leak_rate={xai['hallucination_leak_rate']:.3f} | valid={xai['valid_accepted']}/{xai['valid_total']}")
    print(f"  HTTP Ops P50 (M7)   : goal={ops['http_goal']['p50_ms']}ms | rec={ops['http_recommend']['p50_ms']}ms | fb={ops['http_feedback']['p50_ms']}ms | exp={ops['http_explain_template']['p50_ms']}ms")
    print("\n  Gate Status:")
    for k, ok in gates.items():
        print(f"    [{'PASS' if ok else 'FAIL'}] {k}")
    print(f"\n  Saved to: {out_path}")
    if not all(gates.values()):
        sys.exit(1)


if __name__ == "__main__":
    main()

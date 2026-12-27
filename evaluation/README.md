# Skillo AI — Evaluation & Benchmark Suite

Contains curated benchmark datasets, the current **v3 release-gate evaluator**, historical v1.1/v2 baselines, and recorded JSON artifacts with provenance.

---

## 1. Directory Structure

```
evaluation/
├── README.md                                  # This documentation
├── datasets/
│   ├── goal_classification_benchmark.json     # 40 cases: 30 supported, 4 ambiguous, 6 out-of-scope
│   ├── skill_gap_benchmark.json               # 14 binary pairs + 10 PARTIAL_MATCH pairs
│   ├── resource_ranking_benchmark.json        # 8 curated relevance queries for MRR@3 / P@1
│   └── failure_cases.json                     # Historical edge-case dataset
├── baselines/
│   └── run_baseline_evaluation.py             # Historical v1.1 baseline runner (frozen)
├── experiments/
│   ├── verify_v3_pipeline.py                  # CURRENT v3 acceptance-gate evaluator
│   ├── verify_v2_pipeline.py                  # Historical v2 evaluator (frozen)
│   └── run_v2_experiments.py                  # Historical v2 experiment script (frozen)
└── results/
    ├── v3_baseline_results.json               # Current v3 metrics + provenance
    ├── v2_baseline_results.json               # Historical v2 results (frozen)
    ├── v2_experiments_raw.json                # Historical v2 raw experiment output
    └── v1.1_baseline_results.json             # Historical v1.1 baseline (frozen)
```

---

## 2. Running the Current v3 Evaluation

```bash
pip install -r backend/requirements.txt
python evaluation/experiments/verify_v3_pipeline.py
```

### Important Runtime Note (Dense vs. Fallback Modes)
`verify_v3_pipeline.py` records the **actual active embedding backend** (`dense_embeddings_active`, `fallback_active`):
- **Dense mode** (`fastembed:sentence-transformers/all-MiniLM-L6-v2` or `sentence-transformers:all-MiniLM-L6-v2`): Primary operating mode.
- **Fallback mode** (`fallback_tfidf`): Degraded mode when no dense embedding package is available. Ambiguity detection and out-of-scope rejection behave materially differently in fallback mode and should **not** be compared directly to dense release benchmarks.

---

## 3. v3 Acceptance Gates (`verify_v3_pipeline.py`)

| Gate | Threshold | What It Actually Verifies |
| :--- | :---: | :--- |
| `goal_accuracy_ge_0_90` | `≥ 0.90` | 30 supported single-label goal queries |
| `goal_macro_f1_ge_0_90` | `≥ 0.90` | Macro F1 across all 6 target roles |
| `goal_ambiguous_detection_ge_0_50` | `≥ 0.50` | 4 ambiguous multi-role queries |
| `goal_out_of_scope_rejection_ge_0_50` | `≥ 0.50` | 6 out-of-scope / nonsense queries |
| `holdout_supported_ge_0_75` | `≥ 0.75` | 8 independent held-out supported queries (`goal_holdout_benchmark.json`, small sample) |
| `holdout_oos_ge_0_50` | `≥ 0.50` | 2 independent held-out out-of-scope queries (`goal_holdout_benchmark.json`) |
| `skill_f1_ge_0_95` | `≥ 0.95` | 14 binary skill-gap pairs (10 partial pairs tracked separately) |
| `resource_mrr_at_3_ge_0_85` | `≥ 0.85` | 8 curated resource relevance queries (`MRR@3`) |
| `roadmap_is_dag` | `True` | Full prerequisite graph is acyclic |
| `roadmap_zero_violations` | `0` violations | Zero duplicate skills, unknown skill IDs, or DAG/closure violations across all 6 roles |
| `roadmap_prerequisite_closure_valid` | `0` violations | Recursive prerequisite closure and ordering across all 6 roles |
| `catalog_url_membership_100pct` | `0` violations | Non-null URLs belong to `seed_resources.json` (not a live HTTP check) |
| `roadmap_stages_and_hours_present` | `0` missing | Every step carries `difficulty_stage` and `estimated_hours > 0` |
| `xai_structured_adversarial_rejected` | `100%` | Malformed JSON, too-short text, and unapproved prerequisite/downstream references rejected (does not prove arbitrary free-text entailment) |

---

## 4. Benchmark Limitations (Honest Scope)
- The goal dataset (40 cases), skill-gap dataset (14 binary + 10 partial), and resource-ranking dataset (8 queries) are curated regression benchmarks, not large-scale production logs.
- `catalog_url_membership` verifies membership in the curated catalog, not live HTTP reachability.
- `v3_baseline_results.json` records `git_sha`, dataset SHA-256 hashes, Python version, active embedding backend, and threshold configuration for reproducibility.

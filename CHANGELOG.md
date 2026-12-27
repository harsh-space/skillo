# Changelog

All notable changes to this project are documented here, organized by release.

---

## [v3.0.1] — Review Hardening & Independent Holdout

### Changed
- **Taxonomy Alias/Keyword Separation (`backend/app/data/seed_roles.json`, `goal_parser.py`)**: Separated true role synonyms (`aliases`, high weight) from technology evidence terms (`keywords`, lower weight) so generic tech terms (`sql`, `docker`, `cloud`) do not distort fallback classification.
- **Explicit Browser Save Status (`frontend/app/page.tsx`, `frontend/lib/localStorage.ts`)**: Switched `page.tsx` to `saveRoadmapResult()`, displaying a visible warning banner if storage is read-only (newer schema) or unavailable.
- **Holdout Evaluation & Provenance (`evaluation/experiments/verify_v3_pipeline.py`)**: Added `goal_holdout_benchmark.json` SHA-256 hash to provenance, per-case failure logging, and explicit holdout gates (`14/14` total gates).
- **Previous Hardening Included**: Cached TF-IDF role vectors, canonical `skill_name` validation in `feedback.py`, `REQUEST_CANCELLED` vs `BACKEND_TIMEOUT` error separation, and `/goal` vs `/recommend` contract tests.
- **CI & Final Release Polish**: Enforced nonzero exit code (`sys.exit(1)`) on failed release gates in `verify_v3_pipeline.py`; added `.github/workflows/ci.yml` running `pytest`, provenance verification, FastEmbed backend assertion, and release evaluation gates on Python 3.11 plus `npm test`, `tsc --noEmit`, and `npm run build` on Node 24; stabilized `QuizModal` `onClose` via ref; added `fallbackEntry` persistence test (`6/6` frontend tests); tightened ML Engineer fallback test to exact `ambiguous` status.

---

## [v3.0.0] — Stateless Architecture, Browser-Local Storage & Compliance Release

> Simplifies Skillo to a **stateless, privacy-first AI engine** with zero accounts and zero Firebase, while closing the evaluation, ranking, roadmap-pacing, and explainability gaps identified in the Phase 2 compliance review.

### Removed (Breaking — Intentional Simplification)
- **Firebase & Firestore Removed**: Deleted `firebase.json`, `firestore.rules`, `firestore.indexes.json`, `backend/firebase-key.json` (verified never committed to git history), `backend/app/data/db_storage.json`, `scripts/seed_db.py`, `scripts/rebuild_db.py`, and removed `firebase-admin` from `backend/requirements.txt`.
- **Accounts & Login Removed**: Deleted `backend/app/api/auth.py`, `backend/app/api/profile.py`, `frontend/components/AuthCard.tsx`, backend `/history/*` endpoints, and removed `bcrypt` from `backend/requirements.txt`.

### Added
- **Read-Only In-Memory Taxonomy Store (`backend/app/services/db.py`)**: Replaced `DatabaseClient` with `TaxonomyStore`, loading curated `seed_*.json` files directly into memory with zero external database dependency.
- **Browser-Local Roadmap Persistence (`frontend/lib/localStorage.ts`)**: Versioned, SSR-safe `localStorage` store (`skillo_v3_roadmaps`) keeping up to 30 recent roadmaps, progress, and quiz updates privately in the user's browser.
- **Repurposed `HistoryDrawer.tsx`**: Manages saved roadmaps directly from `localStorage` with zero backend requests.
- **Ambiguity & Out-of-Scope Classification**: Added `status` (`matched` | `ambiguous` | `out_of_scope`) and `candidate_roles` to `GoalParseResponse` (`DENSE_CONFIDENCE_THRESHOLD = 0.21`, `DENSE_AMBIGUITY_MARGIN = 0.06`). Added clickable disambiguation role buttons and out-of-scope messaging in `GoalInput.tsx`.
- **Curated Competency-Transfer Partial Matching (`gap_analysis.py`)**: Added explicit `related_skill` partial-match rules (e.g., `FastAPI → REST APIs`, `Kubernetes → Docker`, `Deep Learning & PyTorch → LLM/RAG`) while keeping level distinctions (`Python (basic)` → `Python (advanced)`) strictly as `GAP`. Improved partial-match detection from **5/10 to 8/10 (80%)**.
- **Explicit Resource Metadata & Roadmap Pacing**: Enriched all 49 resources in `seed_resources.json` with explicit `difficulty` and `estimated_hours`. Added `difficulty_stage` (`foundations` | `core` | `advanced` | `remedial`), `estimated_hours`, and `total_estimated_hours` to roadmap schemas and `Dashboard.tsx`.
- **Dense Resource Ranking Enabled in Production**: Updated `resource_ranker.py` with cached resource embeddings and enabled `use_dense=True` in `path_generator.py`.
- **v3 Evaluation Suite & Resource MRR@3 Benchmark**: Added `evaluation/datasets/resource_ranking_benchmark.json` and `evaluation/experiments/verify_v3_pipeline.py` evaluating all 40 goal cases separately (supported, ambiguous, out-of-scope), binary + partial skill gaps, resource `MRR@3`, DAG invariants, stage/hours presence, and adversarial XAI rejection — with full provenance recorded in `evaluation/results/v3_baseline_results.json`.
- **Dependency-Aware Health Check**: `/health` now reports `version: "3.0.0"`, `taxonomy_loaded`, `taxonomy_counts`, and active `embedding_backend`.
- **Stateless Test Suite**: Added `backend/tests/test_v3_stateless.py` (7/7 passing, including adversarial XAI rejection and 404 checks for removed auth/profile/history routes).

### Fixed
- **Fabricated Remedial Fallback URL Removed (`feedback.py`)**: Replaced `https://developer.mozilla.org` fallback with `url=None`, `resource_status="unavailable"` to strictly enforce ADR-0003 closed-catalog guarantees.
- **Git History Secret Audit**: Audited all branches for `firebase-key.json`, private keys, `AIza...`, and `sk-...` tokens — none found in history.

### Verified Metrics (`evaluation/results/v3_baseline_results.json`)
- **All 9/9 quantitative gates PASS**:
  - Goal (supported): `27/30 (90.0%)` | Macro F1: `0.921`
  - Goal (ambiguous): `3/4 detected` | Goal (out-of-scope): `4/6 rejected`
  - Skill Gap (binary): `P=1.000, R=1.000, F1=1.000` | Partial: `8/10 (80%)`
  - Resource Ranking: `MRR@3 = 0.875` | `P@1 = 0.750`
  - Roadmaps & DAG: `DAG=True`, `0 violations`, `0 invalid URLs`, `0 missing stage/hrs`
  - XAI Grounding: `4/4 adversarial rejected` | valid accepted = `True`

---

## [v2] — Dense Embeddings & Hybrid Matching (Archived Branch `v2`)

> Previously developed on branch `v2-development` (renamed to `v2`).

### Added
- **Dense Embedding Service (`backend/app/services/embedding_service.py`)**: Cached local `all-MiniLM-L6-v2` encoder with ONNX (`fastembed`) priority, `sentence-transformers` fallback, and offline TF-IDF fallback (`SKILLO_DISABLE_DENSE_EMBEDDINGS=1`).
- **Dense Goal Classification (`backend/app/services/goal_parser.py`)**: Replaced primary TF-IDF role matching with dense MiniLM cosine similarity (`93.3%` accuracy on 30 single-label queries, Macro F1 `0.924`).
- **3-Tier Hybrid Skill Gap Matcher (`backend/app/services/gap_analysis.py`)**: Exact/alias → dense cosine `≥ 0.78` → partial band `0.48–0.77` (`F1 = 1.000` on 14 binary pairs; `5/10` partial pairs flagged).
- **Constrained Multi-Factor Resource Ranker (`backend/app/services/resource_ranker.py`)**: Added multi-factor scoring over verified catalog entries.
- **v2 Planning & ADRs**: Added `docs/v2-planning/` and `docs/adr/0001`–`0004`.

---

## [v1.1.0] — Stabilization Release

> Final corrected baseline of the original hackathon architecture (Phase 1 freeze point).

### Fixed
- Bounded cosine similarity scores to `[0.0, 1.0]`.
- Removed hardcoded Python similarity exception.
- Explicit `low confidence` label for unrecognized goal queries.
- Explicit DAG cycle error handling instead of silent fallback.
- Fixed roadmap deletion lifecycle, `GET /roadmap` auto-generation, bcrypt hashing, ownership checks, and CORS allowlist.

### Documentation & Evaluation
- Added `docs/v1.1-architecture-snapshot.md`, `docs/v1.1-limitations.md`, `evaluation/baselines/run_baseline_evaluation.py`, and `evaluation/results/v1.1_baseline_results.json`.

---

## [v1.0-hackathon] — Original Hackathon Submission

- Initial prototype with TF-IDF goal parsing, cosine skill-gap analysis, NetworkX DAG path generation, template XAI explanations, rule-based quiz adaptation, Next.js frontend, FastAPI backend, Firestore persistence, and Docker support.

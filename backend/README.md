# Skillo AI v3 — Backend Service

Stateless FastAPI learning-path recommender engine built on compact dense embeddings (`all-MiniLM-L6-v2` with TF-IDF fallback), hybrid skill-gap analysis, NetworkX DAG topological ordering, constrained multi-factor resource ranking, grounded explanations, and deterministic adaptive feedback.

**Zero Firebase, zero accounts, zero external database.** All learner roadmaps and quiz progress are persisted locally in the user's browser (`localStorage`).

---

## Architecture & Core Modules

- **Read-Only Taxonomy Store** (`app/services/db.py`): Loads `seed_skills.json`, `seed_roles.json`, `seed_prerequisites.json`, and `seed_resources.json` directly into memory at startup. Not a database or persistence layer.
- **Embedding Service** (`app/services/embedding_service.py`): Priority order:
  1. `fastembed` (ONNX Runtime, zero PyTorch — matches `Dockerfile`)
  2. `sentence-transformers` (local PyTorch fallback when installed)
  3. Character n-gram TF-IDF (`fallback_tfidf` — degraded semantic mode)
- **Goal Classification** (`app/services/goal_parser.py`): Extracts target goal clause and matches against cached role embeddings. Returns `status` (`matched` | `ambiguous` | `out_of_scope`) and top `candidate_roles`.
- **Hybrid Skill-Gap Analysis** (`app/services/gap_analysis.py`): Tier 1 exact/alias → Tier 1.5 curated competency-transfer partial match → Tier 2 dense cosine (`≥ 0.78`) → Tier 3 partial band (`0.48–0.77`), preserving level gaps (`Python (basic)` ≠ `Python (advanced)`).
- **Constrained Resource Ranker** (`app/services/resource_ranker.py`): Dense multi-factor ranking (`W_RELEVANCE=0.45`, `W_DIFFICULTY=0.25`, `W_QUALITY=0.20` type prior, `W_FORMAT=0.10`) strictly over catalog entries with explicit `difficulty` and `estimated_hours`.
- **DAG Path Generator** (`app/services/path_generator.py`): NetworkX prerequisite closure, topological ordering, difficulty stages (`foundations` | `core` | `advanced`), and estimated hours.
- **Stateless Adaptive Feedback** (`app/services/feedback.py`): Validates submitted steps against the taxonomy and applies idempotent quiz/completion/skip rules. Never fabricates external URLs.
- **Grounded XAI** (`app/services/xai.py`): Fast deterministic DAG-grounded templates on `POST /recommend`; optional schema-validated Gemini synthesis on `POST /explain`.

---

## API Endpoints (`/api/v1`)

| Method | Path | Description |
| :--- | :--- | :--- |
| `GET` | `/taxonomy` | Read-only skills, roles, and prerequisite edges |
| `POST` | `/goal` | Free-text goal classification (`matched` / `ambiguous` / `out_of_scope`) |
| `POST` | `/recommend` | Stateless roadmap generation (`409` on ambiguous `goal_text`, `422` on out-of-scope) |
| `POST` | `/feedback` | Stateless adaptive feedback over validated roadmap steps |
| `POST` | `/explain` | On-demand step explanation (`source: "gemini" \| "template"`) |
| `GET` | `/health` | Readiness distinguishing taxonomy load status from dense vs. fallback embeddings |

---

## Local Setup & Commands

```bash
pip install -r backend/requirements.txt

# Run full test suite (from repository root):
pytest -q

# Start FastAPI server (from repository root):
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
```

Interactive OpenAPI docs: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).

### Optional Environment Variables (`.env`)
- `GEMINI_API_KEY`: Enables optional Gemini synthesis on `POST /explain` and low-confidence goal fallback.
- `OPENAI_API_KEY`: Optional secondary fallback classifier.
- `SKILLO_DISABLE_DENSE_EMBEDDINGS=1`: Forces TF-IDF-only fallback mode.
- `ALLOWED_ORIGINS`: Comma-separated allowed CORS origins.

See the root [README.md](../README.md) and [docs/v3-architecture.md](../docs/v3-architecture.md) for full architecture details.

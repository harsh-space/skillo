# Skillo  ![Release](https://img.shields.io/badge/release-v3.0.1-indigo) ![Architecture](https://img.shields.io/badge/architecture-stateless%20%2B%20localStorage-emerald)

## A stateless, privacy-first career learning assistant that maps your skills, generates ordered prerequisite roadmaps, and adapts in real time — zero accounts required

> Static learning roadmaps show everyone the same fixed checklist. Skillo reads your natural-language goal, identifies what you already know vs. what you are missing, orders every step by prerequisite dependencies with estimated study hours and difficulty stages, and adapts instantly to quiz scores. All roadmaps are saved **locally in your browser** — no login, no Firebase, no server-side user data.

> [!IMPORTANT]
> **Live Web App & Interactive Demo**: [skillo-frontend-amber.vercel.app](https://skillo-frontend-amber.vercel.app/)

---

## What Is Skillo?

When learning software engineering or switching into AI/ML or DevOps, generic roadmaps force experienced learners to repeat familiar concepts while leaving beginners stuck on advanced topics without prerequisites.

**Skillo v3** solves this in a single streamlined workspace — just describe your goal, pick your current skills, and generate your roadmap:

1. **Understands Your Goal (with Ambiguity & Out-of-Scope Handling)** — Maps free-text goals to supported roles using cached `all-MiniLM-L6-v2` embeddings (`fastembed` / `sentence-transformers`) with TF-IDF fallback. When a goal spans multiple roles, Skillo presents clickable role choices; when a goal is unsupported or nonsensical, it responds cleanly instead of guessing.
2. **Finds Your Exact Skill Gaps** — Runs a hybrid matcher combining exact/alias rules, curated competency-transfer partial matching, and dense semantic similarity. Basic vs. advanced distinctions (e.g. `Python (basic)` vs. `Python (advanced)`) are strictly preserved.
3. **Builds a Staged, Time-Estimated DAG Roadmap** — Uses NetworkX topological sort with prerequisite closure to guarantee zero cycles and strict dependency order, annotating each milestone with a `difficulty_stage` (`foundations`, `core`, `advanced`, `remedial`) and `estimated_hours`.
4. **Ranks Verified Catalog Resources** — Uses a constrained multi-factor ranker with cached dense embeddings (`use_dense=True`) and explicit catalog difficulty/hours metadata. Never fabricates external URLs.
5. **Explains Every Step (Explainable AI)** — Attaches fast deterministic DAG-grounded rationales on `/recommend`, with optional schema-validated Gemini synthesis on `POST /explain`.
6. **Adapts to Quiz Performance in Real Time** — Evaluates quiz feedback statelessly:
   - **Score < 50%**: Inserts a verified remedial refresher step (or marks `resource_status="unavailable"` if none exists in catalog — never invents a URL).
   - **Score ≥ 90%**: Marks the step complete and flags downstream dependents as fast-track candidates.
   - **Score 50% – 89%**: Marks the step completed and advances your path.
7. **Browser-Local Saved Roadmaps** — Keeps up to 30 recent roadmaps (plus progress and quiz updates) privately in your browser's `localStorage` via the **Saved Paths** drawer.

---

## Why v3 Moved to Stateless + `localStorage`

| Earlier Approach (v1.x–v2) | Skillo v3 Architecture |
|---|---|
| Required signup/login + Firebase Firestore | **Zero accounts, zero Firebase** — opens straight to goal & skills input |
| Server-side learner profiles & auth rules | **Stateless FastAPI engine** with read-only in-memory `seed_*.json` taxonomy |
| DB-backed roadmap history | **Browser-local `localStorage` persistence** (`skillo_v3_roadmaps`) with **Saved Paths** drawer |
| Secret & credential management overhead | **No database credentials required** — simpler, faster, privacy-first deployment |

---

## Supported Career Roles

Skillo includes curated competencies across 6 engineering tracks:

| Career Track | Core Focus & Covered Competencies |
|---|---|
| **Frontend Developer** | HTML, CSS, JavaScript, TypeScript, React, Next.js, Web Performance |
| **Backend Developer** | Python, SQL & Relational Databases, REST APIs, Authentication & JWT, Docker |
| **Full Stack Developer** | Complete frontend UI engineering and backend API & database architecture |
| **Machine Learning Engineer** | Python, Data Analysis & Pandas, Machine Learning, Deep Learning & PyTorch |
| **AI Engineer** | Python, ML & Deep Learning, LLMs & Prompt Engineering, Vector Databases & RAG |
| **DevOps Engineer** | Linux CLI, Git & GitHub, Docker, Kubernetes, CI/CD Pipelines, Cloud Infrastructure |

*Curated taxonomy: **36 skills**, **6 roles**, **29 prerequisite edges**, and **49 verified learning resources** (each with explicit `difficulty` and `estimated_hours`).*

---

## How It Works Under the Hood

<p align="center">
  <img src="docs/career_ai_pipeline_flow.png" width="650" alt="Skillo Pipeline Flow"/>
  <br/>
  <em>Figure 1: Core AI pipeline and processing flow</em>
</p>

1. **Goal Parsing (`goal_parser.py`)**: Extracts the target goal clause and scores it against cached role embeddings (`all-MiniLM-L6-v2`). Returns `status` (`matched` | `ambiguous` | `out_of_scope`) plus top `candidate_roles` using empirically calibrated thresholds (`DENSE_CONFIDENCE_THRESHOLD = 0.21`, `DENSE_AMBIGUITY_MARGIN = 0.06`).
2. **Hybrid Skill-Gap Analysis (`gap_analysis.py`)**: Evaluates exact/alias matches → curated competency-transfer partial matches (`related_skill`) → dense cosine similarity (`≥ 0.78`) → calibrated partial band (`0.48–0.77`), with TF-IDF fallback.
3. **Graph Generation & Ranking (`path_generator.py`, `resource_ranker.py`)**: Builds the NetworkX prerequisite DAG, computes prerequisite closure and topological ordering, ranks verified catalog resources with dense embeddings + explicit metadata, and assigns `difficulty_stage` and `estimated_hours`.
4. **Explainable AI (`xai.py`)**: Generates fast deterministic DAG-grounded explanations on `POST /recommend`; supports optional Gemini synthesis on `POST /explain` guarded by Pydantic schema + graph-fact validation (rejects malformed outputs and unapproved prerequisite/downstream references in tested adversarial cases).
5. **Stateless Adaptive Feedback (`feedback.py`)**: Mutates the caller's roadmap steps deterministically and returns the updated trajectory for the frontend to save in `localStorage`.

---

## System Architecture

### 1. Backend Service (Stateless FastAPI & Python)
- **API Endpoints** (`/api/v1`):
  - `GET /taxonomy` — Read-only skills, roles, and prerequisite edges
  - `POST /goal` — Free-text goal classification (`matched` / `ambiguous` / `out_of_scope`)
  - `POST /recommend` — Stateless roadmap generation with gap analysis, stages, hours, and template explanations
  - `POST /feedback` — Stateless adaptive feedback over submitted roadmap steps
  - `POST /explain` — On-demand explanation (optional Gemini with deterministic fallback)
  - `GET /health` — Dependency-aware readiness (`taxonomy_loaded`, counts, `embedding_backend`)
- **Read-Only Store**: In-memory `TaxonomyStore` loaded from `backend/app/data/seed_*.json`. No Firestore or external database.

### 2. Frontend Application (Next.js & React)
- **Single-Screen Workspace**: Opens straight to the goal text + skill selector flow (no login gate).
- **Interactive Disambiguation**: Displays clickable role-choice buttons when a goal is ambiguous, and clear guidance when out-of-scope.
- **Browser-Local Storage (`frontend/lib/localStorage.ts`)**: Saves active roadmap, quiz updates, and up to 30 recent paths locally under `skillo_v3_roadmaps`.
- **Saved Paths Drawer (`HistoryDrawer.tsx`)**: Switch between or delete locally stored roadmaps with zero backend calls.

### Architecture & Telemetry Flow

<p align="center">
  <img src="docs/career_ai_full_detail_flow.png" width="700" alt="Skillo Detailed System Flow"/>
  <br/>
  <em>Figure 2: End-to-end multi-layer telemetry and system architecture</em>
</p>

---

## Installation & Setup

### Prerequisites
- **Python 3.10+** (Python 3.11+ recommended)
- **Node.js 24** (pinned in `.nvmrc`) and **npm**

### Local Development Setup

#### 1. Clone the Repository
```bash
git clone https://github.com/harsh-space/skillo.git
cd skillo
```

#### 2. Start Backend (Zero Database Setup Required)
```bash
python -m venv venv

# Windows (PowerShell):
venv\Scripts\activate
# macOS / Linux:
source venv/bin/activate

pip install -r backend/requirements.txt

# (Optional) copy .env.example to .env and add GEMINI_API_KEY for /explain synthesis
# Run tests & pipeline verification:
pytest backend/tests/test_v3_stateless.py -v
python evaluation/experiments/verify_v3_pipeline.py

# Start FastAPI server:
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
```
API docs are available at `http://127.0.0.1:8000/docs`.

#### 3. Start Frontend
```bash
cd frontend
npm install
npm run dev
```
Open [http://localhost:3000](http://localhost:3000).

### Docker Container
```bash
docker build -t skillo-ai .
docker run -p 8000:8000 skillo-ai
```

---

## Verified Benchmark Results (v3.0.1)

Recorded in [`evaluation/results/v3_baseline_results.json`](evaluation/results/v3_baseline_results.json) with full provenance (git SHA, full SHA-256 dataset & taxonomy hashes, embedding backend, thresholds, and timestamp):

<div align="center">

| Metric | v1.1 (TF-IDF) | v2 (MiniLM) | v3.0.1 (Stateless + Calibrated) | Gate | Status |
| :--- | ---: | ---: | ---: | ---: | :---: |
| Goal Accuracy (supported, 30 queries) | 76.7% (23/30) | 93.3% (28/30) | **90.0% (27/30)** | ≥ 90.0% | PASS |
| Goal Macro F1 | 0.774 | 0.924 | **0.921** | ≥ 0.900 | PASS |
| Ambiguous Goal Detection (4 queries) | — | Not measured | **3/4 detected** | ≥ 50% | PASS |
| Out-of-Scope Rejection (6 queries) | — | Not measured | **4/6 rejected** | ≥ 50% | PASS |
| Held-Out Goal Split (8 sup / 2 OOS, small sample) | — | — | **7/8 (87.5%) / 2/2** | ≥ 75% / ≥ 50% | PASS |
| Skill Gap Binary Precision / Recall / F1 | 1.000 / 0.900 / 0.947 | 1.000 / 1.000 / 1.000 | **1.000 / 1.000 / 1.000** | ≥ 0.950 | PASS |
| Partial-Match Detection (10 pairs) | — | 5/10 (50%) | **8/10 (80%)** | Measured | PASS |
| Resource Ranking MRR@3 / P@1 (8 queries) | — | Not measured | **0.875 / 0.750** | MRR@3 ≥ 0.85 | PASS |
| Roadmap DAG Validity & Violations | 0 | 0 | **DAG=True, 0 violations** | 0 | PASS |
| Invalid Catalog Resource URLs | 0 | 0 | **0** | 0 | PASS |
| Stages & Estimated Hours Coverage | — | Missing | **100% present** | 100% | PASS |
| Adversarial XAI Struct Guard | — | Not measured | **4/4 rejected** | Tested payloads | PASS |

</div>

> **Operating modes:** Skillo runs in **dense mode** (`fastembed` ONNX in Docker or `sentence-transformers` locally) as its primary release configuration (`status: "healthy"` on `/health`). When no dense model is available, it degrades cleanly to **TF-IDF fallback mode** (`status: "degraded"`), which preserves explicit `ambiguous` / `out_of_scope` handling but has lower accuracy on paraphrased or cross-disciplinary goals. Scores from dense, TF-IDF, and token fallback modes are not directly comparable.

> **Honest note on scope:** Goal benchmarks contain 40 total cases (30 supported, 4 ambiguous, 6 out-of-scope) plus a separate 10-case held-out split (`goal_holdout_benchmark.json`); skill-gap binary F1 is measured on 14 labeled pairs plus 10 partial-match pairs; resource MRR@3 is measured on 8 curated relevance queries. See [`docs/adr/`](docs/adr/) and [`docs/version-history.md`](docs/version-history.md).

---

## Project Directory Structure

```
.
├── backend/
│   ├── app/
│   │   ├── api/          # Stateless FastAPI routes (goal, recommend, feedback, explain, taxonomy)
│   │   ├── services/     # Read-only TaxonomyStore, embedding_service, goal_parser, gap_analysis, resource_ranker, path_generator, feedback, xai
│   │   ├── models/       # Pydantic v3 schemas (CandidateRole, difficulty_stage, estimated_hours)
│   │   ├── data/         # Curated seed_*.json taxonomy & resources (explicit difficulty + hours)
│   │   └── main.py       # FastAPI v3.0.0 entry point & dependency-aware /health
│   ├── tests/            # pytest suite (test_v3_stateless.py)
│   └── requirements.txt  # Minimal stateless Python dependencies (no firebase-admin, no bcrypt)
├── frontend/
│   ├── app/              # Next.js App Router (single-screen workspace)
│   ├── components/       # GoalInput, Dashboard, RoadmapTimeline, QuizModal, XaiDrawer, HistoryDrawer
│   ├── lib/              # api.ts (stateless client) + localStorage.ts (browser-local persistence)
│   └── package.json      # Node.js dependencies
├── evaluation/           # Datasets, verify_v3_pipeline.py, and JSON results with provenance
├── docs/                 # Diagrams, v1.1 snapshot, v2 planning, and ADRs 0001–0004
├── Dockerfile            # Production container configuration
├── CHANGELOG.md          # Release history (v1.0 → v1.1 → v2 → v3.0.0)
└── README.md             # Project documentation
```

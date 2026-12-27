# Skillo AI — v3 Stateless Architecture

This document describes the current **v3.0.0** architecture. The historical planning material under `docs/v2-planning/` is preserved as an archive.

---

## 1. Design Goals
1. **Zero accounts, zero Firebase, zero server-side PII** — open straight to goal & skills input.
2. **Deterministic core recommendation engine** — embeddings resolve taxonomy concepts, NetworkX enforces DAG closure and order, and the resource ranker strictly selects catalog entries.
3. **Browser-local persistence** — roadmaps, progress, and quiz updates live in the user's `localStorage`.
4. **Honest operating modes** — `/health` and evaluation artifacts distinguish dense embedding mode from `fallback_tfidf`.

---

## 2. Request & Data Flow

```mermaid
flowchart LR
    FE["Next.js Frontend"] -->|"POST /api/v1/goal"| GP["Goal Parser"]
    GP -->|"matched"| GAP["Hybrid Gap Analysis"]
    GP -->|"ambiguous (409 on /recommend)"| CHOICE["User Selects Role"]
    GP -->|"out_of_scope (422 on /recommend)"| OOS["Unsupported Goal Notice"]
    CHOICE --> GAP
    GAP --> DAG["Prerequisite DAG + Closure"]
    DAG --> RANK["Dense Multi-Factor Resource Ranker"]
    RANK --> XAI["Grounded Template Explanations"]
    XAI --> RESP["RoadmapResponse (stages + hours)"]
    RESP --> LS["Browser localStorage (skillo_v3_roadmaps)"]
    LS -->|"POST /api/v1/feedback"| FB["Stateless Feedback Engine"]
    FB --> LS
```

---

## 3. Core Subsystems

### 3.1 Read-Only Taxonomy Store (`backend/app/services/db.py`)
Loads curated catalogs (`36` skills, `6` roles, `29` prerequisite edges, `49` resources) into memory from `backend/app/data/seed_*.json`. There is no database write path anywhere in the backend.

### 3.2 Embedding Backends (`backend/app/services/embedding_service.py`)
Priority order:
1. `fastembed` (`ONNX Runtime`, zero PyTorch — matches `Dockerfile` and low-RAM hosts)
2. `sentence-transformers` (PyTorch fallback if installed locally)
3. `fallback_tfidf` (degraded semantic mode; exposes `fallback_active: true` in `/health`)

### 3.3 Browser-Local Persistence (`frontend/lib/localStorage.ts`)
- **Key:** `skillo_v3_roadmaps`
- **Schema version:** `1` (validated via `isValidEntry` + `migrateState`)
- **Retention:** Up to `30` most recent roadmaps
- **Recovery:** Malformed JSON, missing fields, or unsupported future versions safely recover to an empty state without crashing.
- **Deliberate trade-offs:** No cross-device sync, clearing site data deletes saved roadmaps, no account recovery.

### 3.4 Explainability Boundary (`backend/app/services/xai.py`)
- `POST /api/v1/recommend` always uses fast deterministic DAG-grounded templates.
- `POST /api/v1/explain` optionally invokes Gemini when `GEMINI_API_KEY` is set, validating JSON structure and referenced prerequisites/downstream sets via Pydantic (`LLMExplanationOutput`) before returning — falling back cleanly to the template on any error or rejection.

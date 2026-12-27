# ADR-0003: Constrained Multi-Factor Learning Resource Ranking

- **Status**: Accepted (Updated in v3.0.0)
- **Date**: 2026-09-17 (updated 2026-12-27)
- **Deciders**: Skillo AI Core Team

---

## Context
When learning milestones are generated, learners require curated resources (courses, interactive tutorials, official documentation, reference repositories).

In unconstrained LLM architectures, models frequently hallucinate non-existent URLs, recommend stale deprecated libraries, or provide low-quality blog posts.
In v1.1, Skillo AI resolved this with a static JSON catalog (`seed_resources.json`) and a simple dictionary lookup per skill. However, this lacked personalization: beginner learners were shown advanced deep-dives, and duration/difficulty pacing was unoptimized.

---

## Decision
We implement a **constrained multi-factor scoring and ranking algorithm** (`services/resource_ranker.py`):

1. **Hard Constraint (Zero Hallucination)**: Recommended resources must be strictly drawn from the validated database (`resources` collection / `seed_resources.json`). No generative creation of external links is allowed.
2. **Multi-Factor Score**:
   $$\text{FinalScore}(r) = w_r \cdot S_{\text{relevance}}(r, s) + w_d \cdot S_{\text{difficulty}}(r, l) + w_q \cdot S_{\text{quality}}(r) + w_f \cdot S_{\text{format}}(r, p)$$
   Where:
   - $S_{\text{relevance}}$: Dense cosine similarity between milestone skill text and resource title/type text (with lexical overlap fallback).
   - $S_{\text{difficulty}}$: Penalty distance between learner proficiency target ($0.15$ remedial, else $0.35 + 0.45 \times \text{gap\_score}$) and resource difficulty metadata.
   - $S_{\text{quality}}$: Resource-type quality prior (`course = 1.0`, `project = 0.90`, `assessment = 0.80`) rather than external community review scores.
   - $S_{\text{format}}$: Caller format preference alignment (`course` | `project` | `assessment`).

---

## Consequences

### Positive
- **Catalog-Only Resource URLs**: Prevents URLs outside the curated catalog (`seed_resources.json`) from being recommended. Live HTTP reachability is tracked separately from catalog membership.
- **Personalized Pacing**: Novices receive beginner-friendly interactive courses; experienced engineers transitioning disciplines receive high-density architectural documentation and codebases.
- **Fast Execution**: Pure algebraic vector-matrix ranking executes in $< 10$ms on CPU.

## Implementation Notes (v3.0.0)
- **Dense ranking enabled in production:** `path_generator.py` invokes `rank_resources_for_skill(..., use_dense=True)` using cached resource embeddings via `embedding_service.get_cached_embeddings`.
- **Explicit catalog metadata:** All 49 entries in `backend/app/data/seed_resources.json` now store explicit `difficulty` (`beginner` | `intermediate` | `advanced`) and `estimated_hours` (keyword heuristic retained only as fallback).
- **Strict closed-catalog remedial fallback:** Removed the legacy `https://developer.mozilla.org` fallback URL in `feedback.py`. When no remedial resource exists in the catalog, the API returns `url=None` and `resource_status="unavailable"`.
- **Verified MRR@3:** `0.875` (`P@1 = 0.750`) on `evaluation/datasets/resource_ranking_benchmark.json` (passes the `≥ 0.85` gate).

### Negative / Trade-offs
- The catalog depth is bounded by curated seed resources. Adding new courses requires running the taxonomy ingestion pipeline rather than relying on dynamic web search during inference.

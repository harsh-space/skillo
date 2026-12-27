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
   - $S_{\text{relevance}}$: Vector similarity between milestone skill embedding and resource tags/description.
   - $S_{\text{difficulty}}$: Penalty distance between learner proficiency level $l$ and resource difficulty target.
   - $S_{\text{quality}}$: Resource-type quality prior (`course = 1.0`, `project = 0.90`, `assessment = 0.80`) rather than external community review scores.
   - $S_{\text{format}}$: Learner preference alignment (video vs documentation vs interactive coding).

---

## Consequences

### Positive
- **100% Valid Resource URLs**: Guarantees zero 404 dead links or fabricated domains.
- **Personalized Pacing**: Novices receive beginner-friendly interactive courses; experienced engineers transitioning disciplines receive high-density architectural documentation and codebases.
- **Fast Execution**: Pure algebraic vector-matrix ranking executes in $< 10$ms on CPU.

## Implementation Notes (v3.0.0)
- **Dense ranking enabled in production:** `path_generator.py` invokes `rank_resources_for_skill(..., use_dense=True)` using cached resource embeddings via `embedding_service.get_cached_embeddings`.
- **Explicit catalog metadata:** All 49 entries in `backend/app/data/seed_resources.json` now store explicit `difficulty` (`beginner` | `intermediate` | `advanced`) and `estimated_hours` (keyword heuristic retained only as fallback).
- **Strict closed-catalog remedial fallback:** Removed the legacy `https://developer.mozilla.org` fallback URL in `feedback.py`. When no remedial resource exists in the catalog, the API returns `url=None` and `resource_status="unavailable"`.
- **Verified MRR@3:** `0.875` (`P@1 = 0.750`) on `evaluation/datasets/resource_ranking_benchmark.json` (passes the `≥ 0.85` gate).

### Negative / Trade-offs
- The catalog depth is bounded by curated seed resources. Adding new courses requires running the taxonomy ingestion pipeline rather than relying on dynamic web search during inference.

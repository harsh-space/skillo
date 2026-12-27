# ADR-0001: Compact Sentence Transformers vs. Generative LLMs for Semantic Matching

- **Status**: Accepted (Updated in v3.0.0)
- **Date**: 2026-09-17 (updated 2026-12-27)
- **Deciders**: Skillo AI Core Team

---

## Context
Goal parsing and skill gap extraction require mapping free-text user inputs (e.g. *"I build web backends with python and want to get into generative AI"*) to standardized taxonomy concepts (Target Roles, Seed Skills).

In earlier hackathon prototypes and early designs, developers frequently defaulted to sending every user text to a frontier LLM (e.g. GPT-4, Gemini 1.5 Pro) with unstructured prompts. However, this approach presented critical issues:
1. **Unbounded Latency**: LLM round-trips take between 600ms and 3000ms.
2. **Non-Determinism & Hallucinations**: Prompt drift occasionally produced non-existent roles or skills outside the curated taxonomy.
3. **Availability / Quota Vulnerability**: Network timeouts or 429/503 HTTP status codes degraded user experience.
4. **Cost**: Per-request token fees for high-frequency autocomplete or real-time roadmap tweaking are unsustainable.

On the other end of the spectrum, character n-gram TF-IDF vectorizers (evaluated in v1.1) delivered sub-5ms CPU latency but achieved only 76.7% accuracy on benchmark queries due to lack of deep contextual semantics.

---

## Decision
We will use **compact, local Sentence Transformers** (specifically `sentence-transformers/all-MiniLM-L6-v2` or its quantized ONNX equivalent) as the primary ML engine for semantic intent classification and skill gap vector matching.

Generative LLMs (Gemini Flash / OpenAI) will be relegated strictly to:
1. Low-confidence ambiguous query fallback.
2. Presentation-layer narrative synthesis (generating coaching descriptions and project suggestions).

---

## Consequences

### Positive
- **Deterministic Latency**: Local embeddings compute in 5–20ms on CPU without external API round-trips.
- **Strict Grounding**: Vector search is executed against precomputed index tensors representing verified taxonomy entities; it is impossible for the vector search to invent an ungrounded entity.
- **Offline Resilience**: Roadmap generation can run completely offline or in low-connectivity environments.
- **Zero API Incurred Cost**: No per-token charges for matching.

## Implementation Notes (v3.0.0)
- Deployed runtime prioritizes `fastembed` (`ONNX Runtime`, zero PyTorch) with automatic fallback to `sentence-transformers` when installed locally, and finally character n-gram TF-IDF (`SKILLO_DISABLE_DENSE_EMBEDDINGS=1`).
- Empirically calibrated thresholds on the 40-case benchmark: `DENSE_CONFIDENCE_THRESHOLD = 0.21`, `DENSE_AMBIGUITY_MARGIN = 0.06` (`27/30 = 90.0%` supported accuracy, `0.921` macro-F1, `3/4` ambiguous detected, `4/6` out-of-scope rejected).
- When `status == "ambiguous"`, the frontend surfaces clickable candidate role choices; when `status == "out_of_scope"`, it shows a clear unsupported-goal notice.

### Negative / Trade-offs
- Requires lightweight model weights (~80MB-120MB) to be downloaded or bundled.
- Requires maintenance of embedding index refresh routines when taxonomy data is modified.

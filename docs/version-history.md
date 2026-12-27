# Skillo AI — Version History Summary

Maps the evolution from the original hackathon prototype to the current stateless **v3.0.0** architecture, including requirements intentionally changed or deferred.

| Version | Branch / Tag | Summary |
| :--- | :--- | :--- |
| **v1.0** | `v1.0-hackathon` | Original prototype: TF-IDF goal parsing, cosine skill-gap analysis, NetworkX DAG ordering, Firestore + local JSON persistence, user accounts. |
| **v1.1** | `v1.1-stabilization` / `v1.1.0` | Stabilization freeze: bounded cosine similarity, removed hardcoded Python exception, bcrypt auth, CORS allowlist, deletion lifecycle fixes, reproducible baseline evaluation. |
| **v2** | `v2` (renamed from `v2-development`) | ML upgrade: compact `all-MiniLM-L6-v2` embeddings (`fastembed` / `sentence-transformers` + TF-IDF fallback), 3-tier hybrid skill matcher, constrained resource ranker, ADRs `0001`–`0004`. |
| **v3.0.1** | Branch `v3` (tag `v3.0.1`) | Review hardening: split role `aliases` from weighted `keywords` in `seed_roles.json`, cached TF-IDF role vectors, canonical `skill_name` validation in feedback, `REQUEST_CANCELLED` vs `BACKEND_TIMEOUT`, `saveRoadmapResult` wired into `page.tsx` with warning banner, hashed & gated `goal_holdout_benchmark.json` (`14/14` gates), and `/goal` vs `/recommend` contract tests. |
| **v3.0.0** | Branch `v3` (tag `v3.0.0`) | Stateless privacy-first redesign: removed Firebase, Firestore, login/accounts; added read-only in-memory taxonomy store, browser `localStorage` persistence with versioned read-only safety guard, explicit ambiguity (`409`) and out-of-scope (`422`) enforcement on both dense and fallback paths, curated partial matching (`8/10`), dense ranking with explicit resource `difficulty` & `estimated_hours`, difficulty stages, full recursive prerequisite-closure checks, and aligned docs/tests. |

## Explicitly Deferred / Out of Scope for v3
- Server-side account sync / cross-device progress synchronization (deliberately replaced by browser-local `localStorage`).
- Automated live HTTP link-checking inside deterministic CI gates (catalog membership is gated instead).
- Automated natural-language entailment verification for arbitrary LLM-generated prose (structured schema and entity-reference validation are enforced).
- Learned / RL-based feedback adaptation policies (deterministic rule-based policy kept until real learner outcome logs exist).

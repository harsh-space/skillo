"""
Skillo AI v3 — Constrained Multi-Factor Learning Resource Ranker (ADR-0003)
===========================================================================

Ranks verified resources strictly from the curated seed catalog (`resources`)
using a weighted multi-factor score:
  - Semantic / domain relevance to the milestone skill (cached dense embeddings)
  - Difficulty alignment with learner gap score (explicit metadata preferred)
  - Resource type / quality weight (course vs project vs assessment)
  - Format preference alignment

Hard invariant: NEVER generates or invents external URLs.
"""

from typing import Any, Dict, List, Optional

from app.services.embedding_service import (
    cosine_similarity,
    encode_text,
    get_cached_embeddings,
)

# Multi-factor weights (sum = 1.00):
#   - W_RELEVANCE (0.45): Dominates so topical match always outweighs format.
#   - W_DIFFICULTY (0.25): Aligns resource depth with learner `gap_score`
#       target_diff = 0.15 if prefer_remedial else (0.35 + 0.45 * gap_score)
#       Examples: gap_score=0.0 -> target 0.35 (beginner/early-intermediate);
#                 gap_score=0.8 -> target 0.71 (intermediate/advanced).
#   - W_QUALITY (0.20): Type-based quality prior (course=1.0, project=0.90,
#       assessment=0.80) — NOT external community review scores.
#   - W_FORMAT (0.10): Light tie-breaker honoring caller `preferred_type`.
W_RELEVANCE = 0.45
W_DIFFICULTY = 0.25
W_QUALITY = 0.20
W_FORMAT = 0.10

_TYPE_QUALITY = {
    "course": 1.0,
    "project": 0.90,
    "assessment": 0.80,
}

_DIFFICULTY_MAP = {
    "beginner": 0.25,
    "intermediate": 0.55,
    "advanced": 0.85,
}

# Keyword fallback ONLY when explicit `difficulty` metadata is absent
_BEGINNER_TERMS = (
    "basics", "primer", "fundamentals", "crash course", "get started",
    "first steps", "refresher", "intro", "overview", "for everybody",
)
_ADVANCED_TERMS = (
    "advanced", "mastery", "masterclass", "production", "optimization",
    "tuning", "architecture", "system design", "fluent", "concurrent",
)


def estimate_resource_difficulty(resource: Dict[str, Any]) -> float:
    """Return resource difficulty on [0.0, 1.0], preferring explicit metadata."""
    if resource.get("is_remedial"):
        return 0.15
    explicit = str(resource.get("difficulty", "")).strip().lower()
    if explicit in _DIFFICULTY_MAP:
        return _DIFFICULTY_MAP[explicit]
    t = str(resource.get("title", "")).lower()
    if any(term in t for term in _ADVANCED_TERMS):
        return 0.80
    if any(term in t for term in _BEGINNER_TERMS):
        return 0.25
    return 0.50


def score_resource(
    resource: Dict[str, Any],
    skill_name: str,
    skill_desc: str = "",
    gap_score: float = 0.0,
    prefer_remedial: bool = False,
    preferred_type: Optional[str] = "course",
    skill_vec: Optional[Any] = None,
    res_vec: Optional[Any] = None,
) -> float:
    """Compute a constrained multi-factor score for a single catalog resource."""
    title = str(resource.get("title", ""))
    res_type = str(resource.get("type", "course")).lower()
    is_remedial = bool(resource.get("is_remedial", False))

    # 1. Relevance (dense cosine when available, otherwise lexical overlap)
    if skill_vec is not None and res_vec is not None:
        s_relevance = cosine_similarity(skill_vec, res_vec)
    elif skill_vec is not None:
        computed = encode_text(f"{skill_name} {title}")
        s_relevance = cosine_similarity(skill_vec, computed) if computed is not None else 0.7
    else:
        skill_tokens = set(skill_name.lower().replace("&", " ").split())
        title_tokens = set(title.lower().replace(":", " ").replace("&", " ").split())
        overlap = len(skill_tokens & title_tokens) / max(len(skill_tokens), 1)
        s_relevance = min(1.0, 0.6 + 0.4 * overlap)

    # 2. Difficulty alignment with learner's current gap score
    learner_level = max(0.0, min(1.0, gap_score))
    target_diff = 0.15 if prefer_remedial else (0.35 + 0.45 * learner_level)
    res_diff = estimate_resource_difficulty(resource)
    s_difficulty = max(0.0, 1.0 - abs(target_diff - res_diff))

    # 3. Quality / type weight + remedial preference
    s_quality = _TYPE_QUALITY.get(res_type, 0.75)
    if prefer_remedial and is_remedial:
        s_quality = min(1.0, s_quality + 0.15)
    elif not prefer_remedial and is_remedial:
        s_quality *= 0.45

    # 4. Format preference alignment
    s_format = 1.0 if (preferred_type and res_type == preferred_type.lower()) else 0.6

    final = (
        W_RELEVANCE * s_relevance
        + W_DIFFICULTY * s_difficulty
        + W_QUALITY * s_quality
        + W_FORMAT * s_format
    )
    return round(float(final), 4)


def rank_resources_for_skill(
    resources: List[Dict[str, Any]],
    skill_name: str,
    skill_desc: str = "",
    gap_score: float = 0.0,
    prefer_remedial: bool = False,
    preferred_type: Optional[str] = "course",
    use_dense: bool = True,
) -> List[Dict[str, Any]]:
    """
    Return catalog resources sorted descending by multi-factor score.
    Uses cached dense embeddings by default (`use_dense=True`) with clean
    lexical fallback when dense embeddings are unavailable.
    """
    if not resources:
        return []
    if len(resources) == 1:
        return list(resources)

    skill_vec = None
    res_vecs = None
    if use_dense:
        skill_vec = encode_text(f"{skill_name}: {skill_desc}" if skill_desc else skill_name)
        if skill_vec is not None:
            res_keys = [str(r.get("resource_id", i)) for i, r in enumerate(resources)]
            res_texts = [f"{skill_name} {r.get('title', '')} {r.get('type', '')}" for r in resources]
            res_vecs = get_cached_embeddings(f"res_{skill_name.lower()}", res_keys, res_texts)

    scored = [
        (
            score_resource(
                r,
                skill_name=skill_name,
                skill_desc=skill_desc,
                gap_score=gap_score,
                prefer_remedial=prefer_remedial,
                preferred_type=preferred_type,
                skill_vec=skill_vec,
                res_vec=res_vecs[idx] if res_vecs is not None else None,
            ),
            idx,
            r,
        )
        for idx, r in enumerate(resources)
    ]
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [item[2] for item in scored]

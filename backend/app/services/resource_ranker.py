"""
Skillo AI v2 — Constrained Multi-Factor Learning Resource Ranker (ADR-0003)
===========================================================================

Ranks verified resources strictly from the curated seed catalog (`resources`)
using a weighted multi-factor score:
  - Semantic / domain relevance to the milestone skill
  - Difficulty alignment with learner gap score
  - Resource type / quality weight (course vs project vs assessment)
  - Remedial alignment flag

Hard invariant: NEVER generates or invents external URLs.
"""

from typing import Any, Dict, List, Optional

from app.services.embedding_service import cosine_similarity, encode_text

# Default multi-factor weights (sum ≈ 1.0)
W_RELEVANCE = 0.45
W_DIFFICULTY = 0.25
W_QUALITY = 0.20
W_FORMAT = 0.10

_TYPE_QUALITY = {
    "course": 1.0,
    "project": 0.90,
    "assessment": 0.80,
}

# Lightweight heuristic difficulty signals from resource titles
_BEGINNER_TERMS = ("basics", "primer", "fundamentals", "crash course", "get started", "first steps", "refresher", "intro", "overview", "for everybody")
_ADVANCED_TERMS = ("advanced", "mastery", "masterclass", "production", "optimization", "tuning", "architecture", "system design", "fluent", "concurrent")


def _estimate_resource_difficulty(title: str, is_remedial: bool) -> float:
    """Estimate resource difficulty on [0.0, 1.0] (0=beginner, 1=advanced)."""
    if is_remedial:
        return 0.15
    t = title.lower()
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
) -> float:
    """Compute a constrained multi-factor score for a single catalog resource."""
    title = str(resource.get("title", ""))
    res_type = str(resource.get("type", "course")).lower()
    is_remedial = bool(resource.get("is_remedial", False))

    # 1. Relevance (dense cosine when available, otherwise lexical overlap)
    if skill_vec is not None:
        res_vec = encode_text(f"{skill_name} {title}")
        s_relevance = cosine_similarity(skill_vec, res_vec) if res_vec is not None else 0.7
    else:
        skill_tokens = set(skill_name.lower().replace("&", " ").split())
        title_tokens = set(title.lower().replace(":", " ").replace("&", " ").split())
        overlap = len(skill_tokens & title_tokens) / max(len(skill_tokens), 1)
        s_relevance = min(1.0, 0.6 + 0.4 * overlap)

    # 2. Difficulty alignment with learner's current gap score
    # Higher gap_score (closer to already knowing the skill) -> prefer higher depth
    learner_level = max(0.0, min(1.0, gap_score))
    target_diff = 0.15 if prefer_remedial else (0.35 + 0.45 * learner_level)
    res_diff = _estimate_resource_difficulty(title, is_remedial)
    s_difficulty = max(0.0, 1.0 - abs(target_diff - res_diff))

    # 3. Quality / type weight + slight boost for verified official docs/courses
    s_quality = _TYPE_QUALITY.get(res_type, 0.75)
    if prefer_remedial and is_remedial:
        s_quality = min(1.0, s_quality + 0.15)
    elif not prefer_remedial and is_remedial:
        s_quality *= 0.45  # Strongly prefer primary courses over remedial refreshers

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
    use_dense: bool = False,
) -> List[Dict[str, Any]]:
    """
    Return catalog resources sorted descending by multi-factor score.
    Only operates on passed-in verified catalog entries (zero hallucination).
    """
    if not resources:
        return []
    if len(resources) == 1:
        return list(resources)

    skill_vec = encode_text(f"{skill_name}: {skill_desc}" if skill_desc else skill_name) if use_dense else None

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
            ),
            idx,
            r,
        )
        for idx, r in enumerate(resources)
    ]
    # Deterministic tie-breaking by original catalog index
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [item[2] for item in scored]

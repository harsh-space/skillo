import json
import os
import re
import logging
import asyncio
from typing import Dict, Any, List, Literal, Optional
import numpy as np
import httpx
from pydantic import BaseModel, Field, ValidationError

from app.services.db import db
from app.models.schemas import GoalParseResponse, CandidateRole
from app.services.gap_analysis import get_embedding_model, _compute_cosine_similarity
from app.services.embedding_service import encode_text, get_cached_embeddings, get_embedding_backend

logger = logging.getLogger(__name__)

# Empirically calibrated thresholds for v3 goal classification:
#
# Dense path (all-MiniLM-L6-v2, calibrated on the 40-case benchmark):
#   - At 0.35: rejected 9 valid short/paraphrased queries (70.0% accuracy).
#   - At 0.21: 29/30 supported queries pass (>= 0.216) while 4/6 out-of-scope
#     queries ('?', 'asdfghjkl', cybersecurity, pediatric surgeon) are rejected
#     (<= 0.201). Remaining 2 OOS queries (data engineer, mobile dev) share core
#     tech vocabulary with cloud/frontend roles.
#   - Margin 0.06 flags 3/4 ambiguous multi-role queries for user disambiguation.
#
# Fallback path (TF-IDF + alias boosts / token overlap):
#   - Enforces the SAME status contract (`matched` | `ambiguous` | `out_of_scope`).
#   - Never silently defaults to Backend Developer when no meaningful match exists.
# Re-calibrate whenever the role taxonomy or embedding model changes.
# Score interpretation note:
#   Scores produced by dense cosine similarity (`all-MiniLM-L6-v2`), TF-IDF +
#   alias boosts (`fallback_tfidf`), and normalized token overlap (`fallback_token`)
#   live on DIFFERENT scales and are NOT directly comparable across backends.
_TFIDF_ROLE_CACHE: Dict[Any, List[Any]] = {}

DENSE_CONFIDENCE_THRESHOLD = 0.21
DENSE_AMBIGUITY_MARGIN = 0.06

# Fallback scoring constants (separate scale from dense cosine similarity):
#   - True role name / alias match provides strong role evidence.
#   - Technology keywords provide capped supporting evidence; a keyword hit
#     only counts as role-specific when raw char-ngram TF-IDF similarity also
#     exceeds `TFIDF_RAW_SUPPORT_THRESHOLD` (preventing 'history and sql' from
#     matching Backend Developer while preserving real paraphrased descriptions).
TFIDF_CONFIDENCE_THRESHOLD = 0.16
TFIDF_RAW_SUPPORT_THRESHOLD = 0.11
TFIDF_AMBIGUITY_MARGIN = 0.06
TFIDF_ROLE_TITLE_BOOST = 0.40
TFIDF_ALIAS_BOOST = 0.35
TFIDF_KEYWORD_BOOST = 0.14
TFIDF_KEYWORD_CAP = 0.28
TOKEN_AMBIGUITY_MARGIN = 1
TOKEN_TITLE_WEIGHT = 5
TOKEN_ALIAS_WEIGHT = 4
TOKEN_KEYWORD_WEIGHT = 2
TOKEN_KEYWORD_CAP = 4


class LLMGoalOutput(BaseModel):
    """Structured schema enforced on LLM goal classification responses."""
    status: Literal["matched", "ambiguous", "out_of_scope"] = "matched"
    target_role: Optional[str] = None
    candidate_roles: List[str] = Field(default_factory=list)
    intent_summary: str = Field(..., min_length=1)


def _validate_llm_goal_output(
    raw_text: str,
    roles: List[Dict[str, Any]],
    skills: List[Dict[str, Any]],
    provider_label: str,
) -> GoalParseResponse | None:
    """Validate LLM JSON against Pydantic schema and taxonomy role entities."""
    cleaned = raw_text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        parsed_json = json.loads(cleaned)
        validated = LLMGoalOutput.model_validate(parsed_json)
    except (json.JSONDecodeError, ValidationError, TypeError) as exc:
        logger.warning("[GoalParser] %s output failed schema validation: %s", provider_label, exc)
        return None

    role_by_name = {r["name"].lower(): r for r in roles}
    skill_map = {s["skill_id"]: s["name"] for s in skills}

    if validated.status == "out_of_scope":
        return GoalParseResponse(
            target_role=None,
            target_role_id=None,
            target_skills=[],
            parsed_intent=f"{provider_label}: {validated.intent_summary.strip()}",
            confidence=0.0,
            is_ambiguous=False,
            status="out_of_scope",
            candidate_roles=[],
            model_used=provider_label,
        )

    if validated.status == "ambiguous":
        valid_candidates: List[CandidateRole] = []
        seen_ids = set()
        for name in validated.candidate_roles:
            role_obj = role_by_name.get(name.strip().lower())
            if role_obj and role_obj["role_id"] not in seen_ids:
                seen_ids.add(role_obj["role_id"])
                valid_candidates.append(
                    CandidateRole(
                        role_id=role_obj["role_id"],
                        name=role_obj["name"],
                        score=0.5,
                    )
                )
        if len(valid_candidates) < 2:
            logger.warning(
                "[GoalParser] %s returned ambiguous status with fewer than 2 valid taxonomy roles.",
                provider_label,
            )
            return None
        primary = role_by_name[valid_candidates[0].name.lower()]
        return GoalParseResponse(
            target_role=primary["name"],
            target_role_id=primary["role_id"],
            target_skills=[skill_map.get(s_id, s_id) for s_id in primary.get("required_skills", [])],
            parsed_intent=f"{provider_label}: {validated.intent_summary.strip()}",
            confidence=0.5,
            is_ambiguous=True,
            status="ambiguous",
            candidate_roles=valid_candidates[:3],
            model_used=provider_label,
        )

    if not validated.target_role:
        logger.warning("[GoalParser] %s returned matched status without target_role.", provider_label)
        return None

    matched_role = role_by_name.get(validated.target_role.strip().lower())
    if not matched_role:
        logger.warning(
            "[GoalParser] %s returned unknown role '%s' not in taxonomy.",
            provider_label,
            validated.target_role,
        )
        return None

    target_skills = [skill_map.get(s_id, s_id) for s_id in matched_role.get("required_skills", [])]
    return GoalParseResponse(
        target_role=matched_role["name"],
        target_role_id=matched_role["role_id"],
        target_skills=target_skills,
        parsed_intent=f"{provider_label}: {validated.intent_summary.strip()}",
        status="matched",
        is_ambiguous=False,
        candidate_roles=[
            CandidateRole(role_id=matched_role["role_id"], name=matched_role["name"], score=1.0)
        ],
        model_used=provider_label,
    )


def _get_taxonomy_context():
    roles = db.list_documents("roles")
    skills = db.list_documents("skills")
    return roles, skills


_GOAL_CLAUSE_MARKERS = re.compile(
    r"(?:"
    r"i\s+(?:want|would\s+like|need|plan|hope|aim)\s+to\s+(?:learn(?:\s+about)?|become|get\s+into|transition\s+into|switch\s+to|move\s+into|work\s+(?:on|in|with)|build|master|study|know|understand|explore)"
    r"|wanting\s+to\s+(?:learn(?:\s+about)?|become|get\s+into|transition\s+into|switch\s+to|move\s+into|work\s+(?:on|in|with)|build|master)"
    r"|my\s+goal\s+is\s+(?:to\s+)?"
    r"|interested\s+in"
    r"|looking\s+to\s+(?:learn(?:\s+about)?|become|get\s+into|transition\s+into|switch\s+to|move\s+into|build)"
    r"|transition(?:ing)?\s+(?:into|to)"
    r")\s+(.+)",
    re.IGNORECASE | re.DOTALL,
)


def _extract_goal_clause(goal_text: str) -> str:
    """
    When a learner mixes background skills with their target goal
    (e.g. 'I know JS, Redis, Node. I want to learn about LLMs...'),
    extract the trailing goal clause so background tokens don't skew embeddings.
    """
    text = goal_text.strip()
    if not text:
        return text
    match = _GOAL_CLAUSE_MARKERS.search(text)
    if match:
        clause = match.group(1).strip()
        if len(clause) >= 4:
            return clause
    return text


def _dense_semantic_parse(
    goal_text: str,
    roles: List[Dict[str, Any]],
    skills: List[Dict[str, Any]],
) -> GoalParseResponse | None:
    """
    v3 primary intent classifier (ADR-0001): compact local Sentence Transformer
    (`all-MiniLM-L6-v2` via `fastembed` or `sentence-transformers`) cosine
    similarity against cached role embeddings.
    Returns None if dense embeddings are unavailable so caller falls back to TF-IDF.
    """
    if not roles or not goal_text.strip():
        return None

    skill_map = {s["skill_id"]: s["name"] for s in skills}
    role_keys = [r.get("role_id", "") for r in roles]
    role_texts = []
    for r in roles:
        req_names = [skill_map.get(sid, sid) for sid in r.get("required_skills", [])]
        role_texts.append(
            f"{r['name']}. {r.get('description', '')} Key skills: {', '.join(req_names)}."
        )

    role_embs = get_cached_embeddings("roles_minilm", role_keys, role_texts)
    if role_embs is None:
        return None

    focused_query = _extract_goal_clause(goal_text)
    goal_emb = encode_text(focused_query)
    if goal_emb is None:
        return None

    sims = np.clip(role_embs @ goal_emb, 0.0, 1.0)
    ranked_indices = np.argsort(sims)[::-1]
    best_idx = int(ranked_indices[0])
    best_sim = float(sims[best_idx])
    second_sim = float(sims[ranked_indices[1]]) if len(ranked_indices) > 1 else 0.0
    is_out_of_scope = best_sim < DENSE_CONFIDENCE_THRESHOLD
    is_ambiguous = (not is_out_of_scope) and len(ranked_indices) > 1 and (best_sim - second_sim) <= DENSE_AMBIGUITY_MARGIN

    candidates = [
        CandidateRole(
            role_id=roles[int(idx)]["role_id"],
            name=roles[int(idx)]["name"],
            score=round(float(sims[int(idx)]), 4),
        )
        for idx in ranked_indices[:3]
    ]

    best_role = roles[best_idx]
    target_skill_names = [skill_map.get(sid, sid) for sid in best_role.get("required_skills", [])]
    backend_name = get_embedding_backend()

    if is_out_of_scope:
        return GoalParseResponse(
            target_role=None,
            target_role_id=None,
            target_skills=[],
            parsed_intent=(
                f"Goal does not strongly match any supported career role "
                f"(highest cosine: {best_sim:.2f})."
            ),
            confidence=round(best_sim, 4),
            is_ambiguous=False,
            status="out_of_scope",
            candidate_roles=candidates,
            model_used=backend_name,
        )

    if is_ambiguous:
        runner_up = roles[int(ranked_indices[1])]["name"]
        intent = (
            f"Ambiguous career goal — close match between {best_role['name']} "
            f"({best_sim:.2f}) and {runner_up} ({second_sim:.2f}). Please choose one."
        )
        status = "ambiguous"
    else:
        intent = (
            f"Extracted career objective: {best_role['name']} "
            f"(MiniLM cosine: {best_sim:.2f})"
        )
        status = "matched"

    return GoalParseResponse(
        target_role=best_role["name"],
        target_role_id=best_role["role_id"],
        target_skills=target_skill_names,
        parsed_intent=intent,
        confidence=round(best_sim, 4),
        is_ambiguous=is_ambiguous,
        status=status,
        candidate_roles=candidates,
        model_used=backend_name,
    )


def _semantic_embed_parse(goal_text: str, roles: List[Dict[str, Any]], skills: List[Dict[str, Any]]) -> GoalParseResponse:
    """
    v3 dense-first, fallback-aware semantic intent extraction:
      1. Primary: compact local `all-MiniLM-L6-v2` embeddings with calibrated thresholds.
      2. Fallback: character n-gram TF-IDF vectorization + alias boosts, preserving
         the exact same `matched` / `ambiguous` / `out_of_scope` contract.
      3. Final fallback: token overlap with explicit `out_of_scope` rejection
         (never silently defaults to a random role).
    """
    dense_result = _dense_semantic_parse(goal_text, roles, skills)
    if dense_result is not None:
        return dense_result

    model = get_embedding_model()
    skill_map = {s["skill_id"]: s["name"] for s in skills}

    # Load true role synonyms (`aliases`, high weight) separately from
    # technology evidence terms (`keywords`, lower weight) from `seed_roles.json`.
    alias_map: Dict[str, List[str]] = {
        r.get("role_id", ""): [str(a).lower() for a in r.get("aliases", [])]
        for r in roles
    }
    keyword_map: Dict[str, List[str]] = {
        r.get("role_id", ""): [str(k).lower() for k in r.get("keywords", [])]
        for r in roles
    }

    goal_lower = goal_text.lower()
    goal_words = set(re.findall(r"\b[a-z0-9\-_.]+\b", goal_lower))

    if model != "fallback":
        try:
            focused_query = _extract_goal_clause(goal_text)
            if hasattr(model, "transform"):
                goal_vector = model.transform([focused_query])
            else:
                goal_vector = model.encode(focused_query)

            # Build & cache TF-IDF role vectors once per taxonomy/model signature
            role_texts = []
            for r in roles:
                role_skills = [skill_map.get(s_id, s_id) for s_id in r.get("required_skills", [])]
                role_texts.append(
                    f"Career Role: {r['name']}. {r.get('description', '')} "
                    f"Core competencies and technical skills: {', '.join(role_skills)}."
                )
            cache_key = (id(model), tuple((r.get("role_id", ""), t) for r, t in zip(roles, role_texts)))
            role_vectors = _TFIDF_ROLE_CACHE.get(cache_key)
            if role_vectors is None:
                if hasattr(model, "transform"):
                    role_vectors = [model.transform([t]) for t in role_texts]
                else:
                    role_vectors = [model.encode(t) for t in role_texts]
                _TFIDF_ROLE_CACHE.clear()
                _TFIDF_ROLE_CACHE[cache_key] = role_vectors

            scored_roles: List[tuple[float, Dict[str, Any]]] = []
            for r, role_vector in zip(roles, role_vectors):
                r_id = r.get("role_id", "")
                raw_sim = _compute_cosine_similarity(goal_vector, role_vector)
                sim = raw_sim

                matched_role_specific = False
                if r["name"].lower() in goal_lower:
                    sim += TFIDF_ROLE_TITLE_BOOST
                    matched_role_specific = True

                for alias in alias_map.get(r_id, []):
                    if " " in alias or "-" in alias or "/" in alias:
                        if alias in goal_lower:
                            sim += TFIDF_ALIAS_BOOST
                            matched_role_specific = True
                    else:
                        if alias in goal_words:
                            sim += TFIDF_ALIAS_BOOST
                            matched_role_specific = True

                # Capped supporting evidence for technology keywords: only counts as
                # role-specific when paired with sufficient domain text similarity
                # or multiple distinct keyword hits for the role.
                kw_hits = 0
                for kw in keyword_map.get(r_id, []):
                    if " " in kw or "-" in kw or "/" in kw:
                        if kw in goal_lower:
                            kw_hits += 1
                    else:
                        if kw in goal_words:
                            kw_hits += 1
                if kw_hits > 0:
                    sim += min(TFIDF_KEYWORD_CAP, kw_hits * TFIDF_KEYWORD_BOOST)
                    if kw_hits >= 2 or raw_sim >= TFIDF_RAW_SUPPORT_THRESHOLD:
                        matched_role_specific = True

                sim = max(0.0, min(sim, 1.0))
                if not matched_role_specific and raw_sim < TFIDF_CONFIDENCE_THRESHOLD:
                    sim = 0.0
                scored_roles.append((sim, r))

            scored_roles.sort(key=lambda item: item[0], reverse=True)
            best_sim, best_role = scored_roles[0]
            second_sim = scored_roles[1][0] if len(scored_roles) > 1 else 0.0
            candidates = [
                CandidateRole(
                    role_id=r["role_id"],
                    name=r["name"],
                    score=round(float(sc), 4),
                )
                for sc, r in scored_roles[:3]
                if sc > 0.0
            ]

            if best_sim <= 0.0:
                return GoalParseResponse(
                    target_role=None,
                    target_role_id=None,
                    target_skills=[],
                    parsed_intent=(
                        "Goal did not match any supported career role in TF-IDF fallback mode."
                    ),
                    confidence=0.0,
                    is_ambiguous=False,
                    status="out_of_scope",
                    candidate_roles=[],
                    model_used="fallback_tfidf",
                )

            is_ambiguous = (
                len(scored_roles) > 1
                and second_sim > 0.0
                and (best_sim - second_sim) <= TFIDF_AMBIGUITY_MARGIN
            )
            target_skill_names = [skill_map.get(s_id, s_id) for s_id in best_role.get("required_skills", [])]
            if is_ambiguous:
                runner_up = scored_roles[1][1]["name"]
                intent = (
                    f"Ambiguous career goal in TF-IDF fallback mode — close match between "
                    f"{best_role['name']} ({best_sim:.2f}) and {runner_up} ({second_sim:.2f})."
                )
                status = "ambiguous"
            else:
                intent = (
                    f"Extracted career objective: {best_role['name']} "
                    f"(TF-IDF Cosine Similarity: {best_sim:.2f})"
                )
                status = "matched"

            return GoalParseResponse(
                target_role=best_role["name"],
                target_role_id=best_role["role_id"],
                target_skills=target_skill_names,
                parsed_intent=intent,
                confidence=round(float(best_sim), 4),
                is_ambiguous=is_ambiguous,
                status=status,
                candidate_roles=candidates,
                model_used="fallback_tfidf",
            )
        except Exception as exc:
            logger.warning("[GoalParser] TF-IDF fallback failed: %s. Using token fallback.", exc)

    # Token overlap fallback with explicit out_of_scope / ambiguity handling
    scored_tokens: List[tuple[int, Dict[str, Any]]] = []
    for r in roles:
        r_id = r.get("role_id", "")
        role_skills = [skill_map.get(s_id, s_id).lower() for s_id in r.get("required_skills", [])]
        score = sum(1 for sk in role_skills if sk in goal_lower)
        if r["name"].lower() in goal_lower:
            score += TOKEN_TITLE_WEIGHT
        for alias in alias_map.get(r_id, []):
            if " " in alias or "-" in alias or "/" in alias:
                if alias in goal_lower:
                    score += TOKEN_ALIAS_WEIGHT
            else:
                if alias in goal_words:
                    score += TOKEN_ALIAS_WEIGHT
        kw_score = 0
        for kw in keyword_map.get(r_id, []):
            if " " in kw or "-" in kw or "/" in kw:
                if kw in goal_lower:
                    kw_score += TOKEN_KEYWORD_WEIGHT
            else:
                if kw in goal_words:
                    kw_score += TOKEN_KEYWORD_WEIGHT
        score += min(TOKEN_KEYWORD_CAP, kw_score)
        scored_tokens.append((score, r))

    scored_tokens.sort(key=lambda item: item[0], reverse=True)
    best_score, best_role = scored_tokens[0]
    second_score = scored_tokens[1][0] if len(scored_tokens) > 1 else 0

    if best_score <= 0:
        return GoalParseResponse(
            target_role=None,
            target_role_id=None,
            target_skills=[],
            parsed_intent=(
                "Goal did not match any supported career role (low confidence token fallback)."
            ),
            confidence=0.0,
            is_ambiguous=False,
            status="out_of_scope",
            candidate_roles=[],
            model_used="fallback_token",
        )

    is_ambiguous = (
        len(scored_tokens) > 1
        and second_score > 0
        and (best_score - second_score) <= TOKEN_AMBIGUITY_MARGIN
    )
    norm_conf = round(min(1.0, best_score / 10.0), 4)
    candidates = [
        CandidateRole(
            role_id=r["role_id"],
            name=r["name"],
            score=round(min(1.0, sc / 10.0), 4),
        )
        for sc, r in scored_tokens[:3]
        if sc > 0
    ]
    target_skill_names = [skill_map.get(s_id, s_id) for s_id in best_role.get("required_skills", [])]

    return GoalParseResponse(
        target_role=best_role["name"],
        target_role_id=best_role["role_id"],
        target_skills=target_skill_names,
        parsed_intent=(
            f"Ambiguous career goal in token fallback mode: {best_role['name']} vs "
            f"{scored_tokens[1][1]['name']}."
            if is_ambiguous
            else f"Extracted career objective: {best_role['name']} (Token Overlap)"
        ),
        confidence=norm_conf,
        is_ambiguous=is_ambiguous,
        status="ambiguous" if is_ambiguous else "matched",
        candidate_roles=candidates,
        model_used="fallback_token",
    )


async def _try_gemini(goal_text: str, roles, skills) -> GoalParseResponse | None:
    """Calls Gemini via the official google-genai SDK with gemini-flash-latest."""
    gemini_key = os.getenv("GEMINI_API_KEY")
    if not gemini_key or gemini_key == "your_gemini_api_key_here":
        return None
    try:
        from google import genai

        available_roles = [r["name"] for r in roles]
        prompt = (
            f"You are a career learning path advisor.\n"
            f"Given the user's career goal: \"{goal_text}\"\n"
            f"Supported roles: {available_roles}.\n\n"
            f"Respond with ONLY a valid JSON object (no markdown, no extra text):\n"
            f'- If one role clearly matches: {{"status": "matched", "target_role": "<exact role>", "candidate_roles": [], "intent_summary": "<1 sentence>"}}\n'
            f'- If 2+ roles match closely: {{"status": "ambiguous", "target_role": null, "candidate_roles": ["<role1>", "<role2>"], "intent_summary": "<1 sentence>"}}\n'
            f'- If unsupported or nonsensical: {{"status": "out_of_scope", "target_role": null, "candidate_roles": [], "intent_summary": "<1 sentence>"}}'
        )

        client = genai.Client(api_key=gemini_key)
        loop = asyncio.get_event_loop()
        response = await asyncio.wait_for(
            loop.run_in_executor(
                None,
                lambda: client.models.generate_content(
                    model="gemini-flash-latest",
                    contents=prompt,
                ),
            ),
            timeout=3.0,
        )
        return _validate_llm_goal_output(response.text or "", roles, skills, "Gemini Flash")
    except Exception as exc:
        logger.warning("[GoalParser] Gemini SDK call bypassed or failed: %s", exc)
    return None


async def _try_openai(goal_text: str, roles, skills) -> GoalParseResponse | None:
    """Calls OpenAI GPT-3.5-turbo for structured JSON role classification."""
    openai_key = os.getenv("OPENAI_API_KEY")
    if not openai_key or openai_key == "your_openai_api_key_here":
        return None
    try:
        available_roles = [r["name"] for r in roles]
        prompt = (
            f"You are a career learning path advisor.\n"
            f"Given the user's career goal: \"{goal_text}\"\n"
            f"Supported roles: {available_roles}.\n\n"
            f"Respond with ONLY a valid JSON object:\n"
            f'- If one role clearly matches: {{"status": "matched", "target_role": "<exact role>", "candidate_roles": [], "intent_summary": "<1 sentence>"}}\n'
            f'- If 2+ roles match closely: {{"status": "ambiguous", "target_role": null, "candidate_roles": ["<role1>", "<role2>"], "intent_summary": "<1 sentence>"}}\n'
            f'- If unsupported or nonsensical: {{"status": "out_of_scope", "target_role": null, "candidate_roles": [], "intent_summary": "<1 sentence>"}}'
        )
        async with httpx.AsyncClient(timeout=3.0) as client:
            res = await client.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {openai_key}"},
                json={"model": "gpt-3.5-turbo", "messages": [{"role": "user", "content": prompt}], "temperature": 0.1},
            )
        if res.status_code != 200:
            return None
        raw = res.json()["choices"][0]["message"]["content"] or ""
        return _validate_llm_goal_output(raw, roles, skills, "OpenAI")
    except Exception as exc:
        logger.warning("[GoalParser] OpenAI call failed: %s", exc)
    return None


def _is_uncertain_parse(res: GoalParseResponse | None) -> bool:
    """Return True when the primary embedding parse is missing, out-of-scope, low-confidence, or ambiguous."""
    if res is None:
        return True
    if res.status in ("ambiguous", "out_of_scope") or res.is_ambiguous:
        return True
    if res.confidence is not None and res.confidence < DENSE_CONFIDENCE_THRESHOLD:
        return True
    return False


async def parse_goal(goal_text: str) -> GoalParseResponse:
    """
    Parses a free-text learning goal into a structured target_role + target_skills,
    constrained to the curated taxonomy.
    Primary path: Local dense embeddings (all-MiniLM-L6-v2) with TF-IDF fallback.
    Fallback path: LLM classification (Gemini -> OpenAI) triggered only when the
    primary parse is low-confidence or ambiguous.
    """
    roles, skills = _get_taxonomy_context()

    semantic_res = _semantic_embed_parse(goal_text, roles, skills)
    if not _is_uncertain_parse(semantic_res):
        return semantic_res

    # Escalate uncertain or ambiguous goals to schema-validated LLM fallback chain
    result = await _try_gemini(goal_text, roles, skills)
    if result:
        return result

    result = await _try_openai(goal_text, roles, skills)
    if result:
        return result

    return semantic_res


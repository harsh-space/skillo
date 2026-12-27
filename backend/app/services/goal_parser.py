import json
import os
import re
import logging
from typing import Dict, Any, List
import numpy as np
import httpx
from pydantic import BaseModel, Field, ValidationError

from app.services.db import db
from app.models.schemas import GoalParseResponse, CandidateRole
from app.services.gap_analysis import get_embedding_model, _compute_cosine_similarity
from app.services.embedding_service import encode_text, get_cached_embeddings, get_embedding_backend

logger = logging.getLogger(__name__)

# Empirically calibrated on the 40-case `goal_classification_benchmark.json`
# (30 supported, 4 ambiguous, 6 out-of-scope) using `all-MiniLM-L6-v2`:
#   - At 0.35: rejected 9 valid short/paraphrased queries (70.0% accuracy).
#   - At 0.21: 29/30 supported queries pass (>= 0.216) while 4/6 out-of-scope
#     queries ('?', 'asdfghjkl', cybersecurity, pediatric surgeon) are rejected
#     (<= 0.201). Remaining 2 OOS queries (data engineer, mobile dev) share core
#     tech vocabulary with cloud/frontend roles.
#   - Margin 0.06 flags 3/4 ambiguous multi-role queries for user disambiguation.
# Re-calibrate whenever the role taxonomy or embedding model changes.
DENSE_CONFIDENCE_THRESHOLD = 0.21
DENSE_AMBIGUITY_MARGIN = 0.06


class LLMGoalOutput(BaseModel):
    """Structured schema enforced on LLM goal classification responses."""
    target_role: str = Field(..., min_length=1)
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

    matched_role = next(
        (r for r in roles if r["name"].lower() == validated.target_role.strip().lower()),
        None,
    )
    if not matched_role:
        logger.warning(
            "[GoalParser] %s returned unknown role '%s' not in taxonomy.",
            provider_label,
            validated.target_role,
        )
        return None

    skill_map = {s["skill_id"]: s["name"] for s in skills}
    target_skills = [skill_map.get(s_id, s_id) for s_id in matched_role.get("required_skills", [])]
    return GoalParseResponse(
        target_role=matched_role["name"],
        target_role_id=matched_role["role_id"],
        target_skills=target_skills,
        parsed_intent=f"{provider_label}: {validated.intent_summary.strip()}",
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
    v2 primary intent classifier (ADR-0001): compact local Sentence Transformer
    (`all-MiniLM-L6-v2`) cosine similarity against cached role embeddings.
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
    Semantic intent extraction (v2):
      1. Primary: compact local Sentence Transformer (`all-MiniLM-L6-v2`)
      2. Fallback: character n-gram TF-IDF vectorization + alias boosts
    """
    dense_result = _dense_semantic_parse(goal_text, roles, skills)
    if dense_result is not None:
        return dense_result

    model = get_embedding_model()
    skill_map = {s["skill_id"]: s["name"] for s in skills}
    
    # Keyword and abbreviation alias mapping
    alias_map = {
        "role_ml_engineer": ["ml", "machine learning", "deep learning", "predictive model", "data science", "pytorch", "tensorflow"],
        "role_ai_engineer": ["ai", "artificial intelligence", "genai", "generative ai", "llm", "rag", "agents", "langchain", "prompt engineering"],
        "role_frontend_developer": ["frontend", "front-end", "front end", "ui", "ux", "ui/ux", "user interface", "user interfaces", "responsive", "react", "nextjs", "next.js", "css", "html", "javascript", "client-side"],
        "role_backend_developer": ["backend", "back-end", "back end", "server", "fastapi", "django", "flask", "database", "sql", "orm", "rest api", "microservices"],
        "role_devops_engineer": ["devops", "sre", "cloud", "infrastructure", "kubernetes", "k8s", "docker", "ci/cd", "pipeline", "aws", "terraform"],
        "role_fullstack_developer": ["fullstack", "full stack", "full-stack", "mern", "end to end", "end-to-end"]
    }

    goal_lower = goal_text.lower()
    goal_words = set(re.findall(r"\b[a-z0-9\-_.]+\b", goal_lower))

    if model != "fallback":
        try:
            if hasattr(model, "transform"):
                goal_vector = model.transform([goal_text])
            else:
                goal_vector = model.encode(goal_text)
            
            best_role = None
            best_sim = -1.0
            
            for r in roles:
                r_id = r.get("role_id", "")
                role_skills = [skill_map.get(s_id, s_id) for s_id in r.get("required_skills", [])]
                role_semantic_text = (
                    f"Career Role: {r['name']}. {r.get('description', '')} "
                    f"Core competencies and technical skills: {', '.join(role_skills)}."
                )
                if hasattr(model, "transform"):
                    role_vector = model.transform([role_semantic_text])
                else:
                    role_vector = model.encode(role_semantic_text)
                sim = _compute_cosine_similarity(goal_vector, role_vector)
                
                matched_role_specific = False
                # Check exact title or keyword alias matches
                if r["name"].lower() in goal_lower:
                    sim += 0.40
                    matched_role_specific = True
                
                # Alias matching boost
                aliases = alias_map.get(r_id, [])
                for alias in aliases:
                    if " " in alias or "-" in alias or "/" in alias:
                        if alias in goal_lower:
                            sim += 0.35
                            matched_role_specific = True
                    else:
                        if alias in goal_words:
                            sim += 0.35
                            matched_role_specific = True
                
                # Clamp similarity score to at most 1.0
                sim = min(sim, 1.0)

                # Discard low-confidence subword background noise if no specific keywords matched
                if not matched_role_specific and sim < 0.45:
                    sim = 0.0
                
                if sim > best_sim:
                    best_sim = sim
                    best_role = r
                    
            if best_role and best_sim > 0.0:
                target_skill_names = [skill_map.get(s_id, s_id) for s_id in best_role.get("required_skills", [])]
                return GoalParseResponse(
                    target_role=best_role["name"],
                    target_role_id=best_role["role_id"],
                    target_skills=target_skill_names,
                    parsed_intent=f"Extracted career objective: {best_role['name']} (TF-IDF Cosine Similarity: {best_sim:.2f})"
                )
        except Exception as e:
            print(f"[GoalParser Warning] Semantic embedding parse failed: {e}. Using token fallback.")

    # Token fallback if model is unavailable or best_sim <= 0.0
    best_role = None
    best_score = -1

    for r in roles:
        r_id = r.get("role_id", "")
        role_skills = [skill_map.get(s_id, s_id).lower() for s_id in r.get("required_skills", [])]
        score = sum(1 for sk in role_skills if sk in goal_lower)
        if r["name"].lower() in goal_lower:
            score += 5
        
        # Check alias
        for alias in alias_map.get(r_id, []):
            if " " in alias or "-" in alias or "/" in alias:
                if alias in goal_lower:
                    score += 4
            else:
                if alias in goal_words:
                    score += 4

        if score > best_score:
            best_score = score
            best_role = r

    if not best_role or best_score <= 0:
        best_role = next((r for r in roles if "backend" in r["name"].lower()), roles[0])
        target_skill_names = [skill_map.get(s_id, s_id) for s_id in best_role.get("required_skills", [])]
        return GoalParseResponse(
            target_role=best_role["name"],
            target_role_id=best_role["role_id"],
            target_skills=target_skill_names,
            parsed_intent=f"Extracted career objective: {best_role['name']} (low confidence — goal did not match any known role)"
        )

    target_skill_names = [skill_map.get(s_id, s_id) for s_id in best_role.get("required_skills", [])]
    return GoalParseResponse(
        target_role=best_role["name"],
        target_role_id=best_role["role_id"],
        target_skills=target_skill_names,
        parsed_intent=f"Extracted career objective: {best_role['name']} (Token Overlap)"
    )


import asyncio


async def _try_gemini(goal_text: str, roles, skills) -> GoalParseResponse | None:
    """Calls Gemini via the official google-genai SDK with gemini-flash-latest."""
    gemini_key = os.getenv("GEMINI_API_KEY")
    if not gemini_key:
        return None
    try:
        from google import genai
        
        available_roles = [r["name"] for r in roles]
        prompt = (
            f"You are a career learning path advisor.\n"
            f"Given the user's career goal: \"{goal_text}\"\n"
            f"Choose the single most relevant target role strictly from this list: {available_roles}.\n\n"
            f"Respond with ONLY a valid JSON object in this exact schema (no markdown, no extra text):\n"
            f'{{"target_role": "<One role from the list>", "intent_summary": "<Brief 1-sentence summary of learner objective>"}}'
        )

        client = genai.Client(api_key=gemini_key)
        
        # Run with a 3.0 second timeout to prevent blocking when Gemini is 503/overloaded
        loop = asyncio.get_event_loop()
        response = await asyncio.wait_for(
            loop.run_in_executor(None, lambda: client.models.generate_content(
                model='gemini-flash-latest',
                contents=prompt
            )),
            timeout=3.0
        )
        
        raw = response.text or ""
        return _validate_llm_goal_output(raw, roles, skills, "Gemini Flash")
    except Exception as e:
        print(f"[GoalParser] Gemini SDK call bypassed or failed: {e}")
    return None


async def _try_openai(goal_text: str, roles, skills) -> GoalParseResponse | None:
    """Calls OpenAI GPT-3.5-turbo for structured JSON role classification."""
    openai_key = os.getenv("OPENAI_API_KEY")
    if not openai_key:
        return None
    try:
        available_roles = [r["name"] for r in roles]
        prompt = (
            f'You are a career learning path advisor.\n'
            f'Given the user\'s career goal: "{goal_text}"\n'
            f'Choose the single most relevant target role strictly from this list: {available_roles}.\n\n'
            f'Respond with ONLY a valid JSON object:\n'
            f'{{"target_role": "<One role from the list>", "intent_summary": "<Brief 1-sentence summary>"}}'
        )
        async with httpx.AsyncClient(timeout=3.0) as client:
            res = await client.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {openai_key}"},
                json={"model": "gpt-3.5-turbo", "messages": [{"role": "user", "content": prompt}], "temperature": 0.1}
            )
        if res.status_code != 200:
            return None
        raw = res.json()["choices"][0]["message"]["content"] or ""
        return _validate_llm_goal_output(raw, roles, skills, "OpenAI")
    except Exception as e:
        print(f"[GoalParser] OpenAI call failed: {e}")
    return None


def _is_uncertain_parse(res: GoalParseResponse | None) -> bool:
    """Return True when the primary embedding parse is missing, low-confidence, or ambiguous."""
    if res is None:
        return True
    if res.is_ambiguous:
        return True
    if res.confidence is not None and res.confidence < DENSE_CONFIDENCE_THRESHOLD:
        return True
    intent_lower = (res.parsed_intent or "").lower()
    if "low confidence" in intent_lower or "did not match" in intent_lower:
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


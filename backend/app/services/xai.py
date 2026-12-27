import logging
import os
import json
import re
from typing import List, Optional, Tuple
from pydantic import BaseModel, Field, ValidationError
from app.models.schemas import RoadmapStep, ExplanationResponse

logger = logging.getLogger(__name__)


class LLMExplanationOutput(BaseModel):
    """Structured schema enforced on LLM XAI explanation responses."""
    explanation: str = Field(..., min_length=20)
    referenced_prerequisites: List[str] = Field(default_factory=list)
    referenced_downstream: List[str] = Field(default_factory=list)


def _validate_and_parse_xai_output(
    raw_text: str,
    allowed_prereqs: List[str],
    allowed_downstream: List[str],
    current_skill_name: Optional[str] = None,
    taxonomy_skill_names: Optional[List[str]] = None,
) -> Optional[str]:
    """
    Validates LLM explanation JSON against Pydantic schema and DAG graph facts.
    Rejects:
      - Malformed JSON or schema violations
      - Unverified entries in `referenced_prerequisites` / `referenced_downstream`
      - Ungrounded taxonomy skill names mentioned inside the explanation prose
        when `taxonomy_skill_names` is supplied.
    """
    cleaned = raw_text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        parsed_json = json.loads(cleaned)
        validated = LLMExplanationOutput.model_validate(parsed_json)
    except (json.JSONDecodeError, ValidationError, TypeError) as exc:
        logger.warning("[XAI Service] LLM output failed schema validation: %s", exc)
        return None

    allowed_pre_norm = {p.lower().strip() for p in allowed_prereqs}
    allowed_down_norm = {d.lower().strip() for d in allowed_downstream}

    for prereq in validated.referenced_prerequisites:
        if prereq.lower().strip() not in allowed_pre_norm:
            logger.warning(
                "[XAI Service] Rejected LLM output referencing unverified prerequisite '%s'.",
                prereq,
            )
            return None

    for downstream in validated.referenced_downstream:
        if downstream.lower().strip() not in allowed_down_norm:
            logger.warning(
                "[XAI Service] Rejected LLM output referencing unverified downstream topic '%s'.",
                downstream,
            )
            return None

    # Prose-level grounding check: reject mentions of taxonomy skills (or their
    # distinctive head terms before '&' / '(') not allowed for this node.
    if taxonomy_skill_names:
        allowed_all = set()
        for name in list(allowed_pre_norm) + list(allowed_down_norm) + ([current_skill_name.lower().strip()] if current_skill_name else []):
            allowed_all.add(name)
            for part in re.split(r"[&(/]", name):
                seg = part.strip(" )")
                if len(seg) >= 4:
                    allowed_all.add(seg)

        prose_lower = validated.explanation.lower()
        for sk in taxonomy_skill_names:
            sk_norm = sk.lower().strip()
            candidates = {sk_norm}
            for part in re.split(r"[&(/]", sk_norm):
                seg = part.strip(" )")
                if len(seg) >= 5 and seg not in ("basic", "advanced", "basics", "cloud", "testing", "security", "systems", "models", "design", "github", "python", "basics"):
                    candidates.add(seg)
            for cand in candidates:
                if cand in allowed_all or len(cand) < 4:
                    continue
                if re.search(r"\b" + re.escape(cand) + r"\b", prose_lower):
                    logger.warning(
                        "[XAI Service] Rejected LLM prose mentioning ungrounded taxonomy skill '%s' (matched '%s').",
                        sk,
                        cand,
                    )
                    return None

    return validated.explanation.strip()


def _template_grounded_explanation(
    step: RoadmapStep,
    target_role_name: str,
    all_steps: List[RoadmapStep],
) -> str:
    """Deterministic fact-grounded template synthesis based on DAG graph relationships."""
    step_index = max(0, step.step - 1)
    upstream_in_path = [s.skill_name for s in all_steps[:step_index]]
    relevant_prereqs = [p for p in step.prerequisites if p in upstream_in_path]
    downstream_in_path = [s for s in all_steps[step_index + 1 :] if step.skill_name in s.prerequisites]
    downstream_names = [d.skill_name for d in downstream_in_path]

    if step.is_remedial:
        return (
            f"Remedial milestone inserted: targeted refresher for {step.skill_name} "
            f"to strengthen fundamental concepts before advancing to downstream topics."
        )

    explanation_parts = []
    if relevant_prereqs and downstream_names:
        explanation_parts.append(
            f"Recommended after {', '.join(relevant_prereqs)} and before {', '.join(downstream_names)}"
        )
    elif relevant_prereqs:
        explanation_parts.append(f"Recommended after mastering {', '.join(relevant_prereqs)}")
    elif downstream_names:
        explanation_parts.append(f"Foundational requirement before {', '.join(downstream_names)}")
    else:
        explanation_parts.append(f"Core competency for {target_role_name}")

    if downstream_names:
        explanation_parts.append(
            f"— {step.skill_name} is a direct prerequisite for building the {downstream_names[0]} module "
            f"in your target role, and closes a skill gap identified from your goal."
        )
    else:
        explanation_parts.append(
            f"— Master {step.skill_name} to complete production-ready requirements for {target_role_name}."
        )

    return " ".join(explanation_parts)


def generate_grounded_explanation_with_source(
    step: RoadmapStep,
    target_role_name: str,
    all_steps: List[RoadmapStep],
) -> Tuple[str, str]:
    """
    Returns (explanation_text, source) where source is 'gemini' or 'template'.
    Falls back cleanly to deterministic template whenever Gemini is unavailable
    or fails strict DAG grounding validation.
    """
    step_index = max(0, step.step - 1)
    upstream_in_path = [s.skill_name for s in all_steps[:step_index]]
    relevant_prereqs = [p for p in step.prerequisites if p in upstream_in_path]
    downstream_in_path = [s for s in all_steps[step_index + 1 :] if step.skill_name in s.prerequisites]
    downstream_names = [d.skill_name for d in downstream_in_path]

    gemini_key = os.getenv("GEMINI_API_KEY")
    if gemini_key and gemini_key != "your_gemini_api_key_here":
        try:
            from google import genai
            client = genai.Client(api_key=gemini_key)

            prereq_str = ", ".join(relevant_prereqs) if relevant_prereqs else "None (Foundational Entry Point)"
            downstream_str = ", ".join(downstream_names) if downstream_names else "Final Target Role Capstone"
            remedial_note = (
                "Note: This is an active remedial refresher module inserted after an assessment gap."
                if step.is_remedial
                else ""
            )

            prompt = f"""You are an Explainable AI (XAI) learning path mentor.
Given these STRICT, verified structural facts from the learner's DAG roadmap:
- Recommended Skill: {step.skill_name}
- Step Number: {step.step} of {len(all_steps)}
- Target Role: {target_role_name}
- Direct Upstream Prerequisites: {prereq_str}
- Downstream Modules Unlocked: {downstream_str}
{remedial_note}

Write a natural, insightful, 2-sentence explanation answering "Why is this skill recommended at this exact step?".
Rules:
1. Ground the explanation strictly in the upstream prerequisites and downstream unlocked topics provided above (do not invent unlisted prerequisites).
2. Connect how this skill bridges foundational knowledge to practical application in the target role.
3. Respond ONLY with a valid JSON object matching this exact schema (no markdown fences):
{{"explanation": "<2-sentence rationale>", "referenced_prerequisites": [<subset of Direct Upstream Prerequisites>], "referenced_downstream": [<subset of Downstream Modules Unlocked>]}}"""

            for model_name in ("gemini-3-flash-preview", "gemini-flash-latest"):
                try:
                    response = client.models.generate_content(
                        model=model_name,
                        contents=prompt,
                    )
                    from app.services.db import db
                    all_skill_names = [s["name"] for s in db.list_documents("skills")]
                    validated_text = _validate_and_parse_xai_output(
                        response.text or "",
                        relevant_prereqs,
                        downstream_names,
                        current_skill_name=step.skill_name,
                        taxonomy_skill_names=all_skill_names,
                    )
                    if validated_text:
                        return validated_text, "gemini"
                except Exception:
                    continue
        except Exception as exc:
            logger.warning("[XAI Service] Gemini XAI synthesis failed: %s", exc)

    return _template_grounded_explanation(step, target_role_name, all_steps), "template"


def generate_grounded_explanation(
    step: RoadmapStep,
    target_role_name: str,
    all_steps: List[RoadmapStep],
) -> str:
    text, _ = generate_grounded_explanation_with_source(step, target_role_name, all_steps)
    return text


async def explain_step(
    step: RoadmapStep,
    target_role: str,
    all_steps: List[RoadmapStep],
) -> ExplanationResponse:
    """Stateless on-demand explanation with grounded fact metadata."""
    explanation, source = generate_grounded_explanation_with_source(step, target_role, all_steps)
    grounded_facts = {
        "target_role": target_role,
        "prerequisites": step.prerequisites,
        "gap_score": step.gap_score,
        "step_order": step.step,
        "difficulty_stage": step.difficulty_stage,
        "estimated_hours": step.estimated_hours,
        "is_remedial": step.is_remedial,
    }
    return ExplanationResponse(
        step_id=step.step_id,
        skill_name=step.skill_name,
        explanation=explanation,
        grounded_facts=grounded_facts,
        source=source,
    )

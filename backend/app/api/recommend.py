from datetime import datetime, timezone
from fastapi import APIRouter, HTTPException

from app.models.schemas import RecommendRequest, RoadmapResponse
from app.services.db import db
from app.services.embedding_service import get_embedding_backend
from app.services.gap_analysis import run_gap_analysis
from app.services.goal_parser import parse_goal
from app.services.path_generator import generate_learning_path
from app.services.xai import _template_grounded_explanation

router = APIRouter(tags=["Recommendation"])

TAXONOMY_VERSION = "3.0.0"  # Curated taxonomy schema version
PIPELINE_VERSION = "3.0.1"  # Recommendation pipeline release version


@router.post("/recommend", response_model=RoadmapResponse)
async def generate_recommendation(req: RecommendRequest):
    """
    Stateless roadmap generation.
    - When `target_role_id` is supplied, validates it against the taxonomy.
    - When only `goal_text` is supplied, enforces goal-parser status checks:
        * `out_of_scope` -> HTTP 422 (no unsupported roadmap generated)
        * `ambiguous`    -> HTTP 409 with structured `candidate_roles` (requires explicit selection)
        * `matched`      -> proceeds to roadmap generation
    Nothing is stored server-side — the client persists roadmaps in localStorage.
    """
    target_role_id = req.target_role_id
    if not target_role_id and req.goal_text:
        parsed = await parse_goal(req.goal_text)
        if parsed.status == "out_of_scope" or not parsed.target_role_id:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "GOAL_OUT_OF_SCOPE",
                    "message": parsed.parsed_intent or "Goal does not match any supported career role.",
                    "candidate_roles": [c.model_dump() for c in parsed.candidate_roles],
                },
            )
        if parsed.status == "ambiguous":
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "GOAL_AMBIGUOUS",
                    "message": parsed.parsed_intent or "Goal closely matches multiple roles. Please choose target_role_id explicitly.",
                    "candidate_roles": [c.model_dump() for c in parsed.candidate_roles],
                },
            )
        target_role_id = parsed.target_role_id

    if not target_role_id:
        raise HTTPException(
            status_code=400,
            detail="Either target_role_id or a supported goal_text must be provided.",
        )

    role_doc = db.get_document("roles", target_role_id)
    if not role_doc:
        raise HTTPException(
            status_code=404,
            detail=f"Target role '{target_role_id}' not found in taxonomy.",
        )

    role_name = role_doc.get("name", "Software Engineer")

    # 1. Skill Gap Analysis (hybrid: exact/alias + related + dense + partial)
    gap_summary = run_gap_analysis(req.current_skills, target_role_id)
    gap_scores = {d.name: d.similarity_score for d in gap_summary.details}
    gap_scores.update({d.skill_id: d.similarity_score for d in gap_summary.details})

    # 2. Path Generation (DAG topological sort + prerequisite closure + dense ranking + stages/hours)
    raw_steps = generate_learning_path(
        missing_skill_ids=gap_summary.missing_skills,
        current_skill_ids=req.current_skills,
        gap_scores=gap_scores,
        preferred_type=req.preferred_type or "course",
    )

    # 3. Deterministic fact-grounded explanations (fast, zero ungrounded entity risk)
    for step in raw_steps:
        step.explanation = _template_grounded_explanation(step, role_name, raw_steps)

    total_hours = round(sum(s.estimated_hours for s in raw_steps), 1)
    now_iso = datetime.now(timezone.utc).isoformat()

    return RoadmapResponse(
        target_role=role_name,
        target_role_id=target_role_id,
        roadmap=raw_steps,
        gap_summary=gap_summary,
        total_estimated_hours=total_hours,
        model_backend=get_embedding_backend(),
        taxonomy_version=TAXONOMY_VERSION,
        pipeline_version=PIPELINE_VERSION,
        updated_at=now_iso,
    )

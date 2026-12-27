"""
Skillo AI v3 — Stateless Adaptive Feedback Engine
=================================================

Applies deterministic rule-based adaptive re-ranking directly on the caller's
roadmap steps without any server-side persistence:
  - quiz_score < 50: Inserts a verified remedial refresher step immediately after
    (never fabricates external URLs — marks unavailable if absent from catalog).
  - quiz_score >= 90: Marks step complete and flags directly downstream step for fast-track.
  - event == 'completed' or quiz_score >= 50: Marks step complete and advances next step.
"""

from typing import List
from app.services.db import db
from app.models.schemas import (
    FeedbackRequest,
    FeedbackResponse,
    RoadmapStep,
    ResourceInfo,
)


def handle_feedback(req: FeedbackRequest) -> FeedbackResponse:
    """Stateless adaptation over the passed-in roadmap steps."""
    steps: List[RoadmapStep] = [s.model_copy(deep=True) for s in req.steps]

    if not steps:
        return FeedbackResponse(
            message="No roadmap steps provided.",
            adaptation_applied="none",
            updated_roadmap=[],
        )

    target_step_idx = next((i for i, s in enumerate(steps) if s.step_id == req.step_id), None)
    if target_step_idx is None:
        return FeedbackResponse(
            message="Target step not found in roadmap.",
            adaptation_applied="none",
            updated_roadmap=steps,
        )

    curr_step = steps[target_step_idx]
    adaptation_message = "Roadmap state updated."
    adaptation_type = "status_update"
    newly_mastered_skill = None

    # RULE 1: quiz_score < 50 -> Insert Remedial Resource Step (closed catalog invariant)
    if req.event == "quiz_score" and req.value is not None and req.value < 50:
        adaptation_type = "remedial_insertion"
        adaptation_message = (
            f"Quiz score of {req.value}% below threshold (50%). "
            f"Remedial refresher inserted for {curr_step.skill_name}."
        )

        has_remedial_next = (
            target_step_idx + 1 < len(steps)
            and steps[target_step_idx + 1].is_remedial
            and steps[target_step_idx + 1].skill_id == curr_step.skill_id
        )

        if not has_remedial_next:
            all_resources = db.list_documents("resources")
            remedial_res = next(
                (r for r in all_resources if r.get("skill_id") == curr_step.skill_id and r.get("is_remedial")),
                None,
            )

            if remedial_res and remedial_res.get("url"):
                res_obj = ResourceInfo(
                    resource_id=remedial_res["resource_id"],
                    title=remedial_res["title"],
                    url=remedial_res["url"],
                    type=remedial_res.get("type", "course"),
                    is_remedial=True,
                    resource_status="verified",
                    difficulty=remedial_res.get("difficulty", "beginner"),
                    estimated_hours=remedial_res.get("estimated_hours", 4.0),
                )
                est_hours = float(remedial_res.get("estimated_hours", 4.0))
            else:
                # Strict ADR-0003 invariant: NEVER fabricate an external URL.
                res_obj = ResourceInfo(
                    resource_id=f"res_{curr_step.skill_id}_remedial_unavailable",
                    title=f"Verified remedial resource pending for {curr_step.skill_name}",
                    url=None,
                    type="course",
                    is_remedial=True,
                    resource_status="unavailable",
                    difficulty="beginner",
                    estimated_hours=3.0,
                )
                est_hours = 3.0

            remedial_step = RoadmapStep(
                step_id=f"step_{curr_step.step}_remedial_{curr_step.skill_id}",
                step=curr_step.step + 1,
                skill_id=curr_step.skill_id,
                skill_name=f"{curr_step.skill_name} (Refresher)",
                resource=res_obj,
                type="course",
                status="in_progress",
                explanation=(
                    f"Remedial refresher module automatically added after scoring "
                    f"{req.value}% on {curr_step.skill_name}."
                ),
                is_remedial=True,
                prerequisites=list(curr_step.prerequisites),
                gap_score=curr_step.gap_score,
                difficulty_stage="remedial",
                estimated_hours=est_hours,
            )

            curr_step.status = "in_progress"
            steps.insert(target_step_idx + 1, remedial_step)

    # RULE 2: quiz_score >= 90 -> Complete & Fast-Track Downstream Step
    elif req.event == "quiz_score" and req.value is not None and req.value >= 90:
        adaptation_type = "fast_track"
        curr_step.status = "completed"
        newly_mastered_skill = curr_step.skill_name
        adaptation_message = (
            f"Exceptional quiz score of {req.value}%! Marked {curr_step.skill_name} "
            f"complete and fast-tracked subsequent step."
        )

        if target_step_idx + 1 < len(steps) and steps[target_step_idx + 1].status != "completed":
            steps[target_step_idx + 1].status = "in_progress"

        for next_step in steps[target_step_idx + 1 :]:
            if curr_step.skill_name in next_step.prerequisites:
                suffix = " (Fast-track candidate: prerequisite scored >= 90%)"
                if suffix not in next_step.explanation:
                    next_step.explanation += suffix
                break

    # RULE 3: Step completed (explicit or quiz >= 50)
    elif req.event == "completed" or (req.event == "quiz_score" and req.value is not None and req.value >= 50):
        adaptation_type = "step_completed"
        curr_step.status = "completed"
        newly_mastered_skill = curr_step.skill_name
        adaptation_message = f"Completed {curr_step.skill_name}! Advanced to next roadmap milestone."

        if target_step_idx + 1 < len(steps) and steps[target_step_idx + 1].status != "completed":
            steps[target_step_idx + 1].status = "in_progress"

    # RULE 4: Step skipped
    elif req.event == "skipped":
        adaptation_type = "step_skipped"
        curr_step.status = "skippable"
        adaptation_message = f"Marked {curr_step.skill_name} as skipped."
        if target_step_idx + 1 < len(steps) and steps[target_step_idx + 1].status != "completed":
            steps[target_step_idx + 1].status = "in_progress"

    # Re-index step numbers deterministically
    for idx, s in enumerate(steps):
        s.step = idx + 1

    return FeedbackResponse(
        message=adaptation_message,
        adaptation_applied=adaptation_type,
        updated_roadmap=steps,
        newly_mastered_skill=newly_mastered_skill,
    )

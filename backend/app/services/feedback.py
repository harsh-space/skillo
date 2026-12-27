"""
Skillo AI v3 — Stateless Adaptive Feedback Engine
=================================================

Applies deterministic rule-based adaptation directly on the caller's roadmap
steps without any server-side persistence.

Score & Event Policy
--------------------
- `event == "quiz_score"` with `value < 50`:
    Inserts a single remedial refresher step immediately after the target step
    (idempotent: repeated low scores on the same step do NOT insert duplicate
    remedial refreshers). Remedial resources are pulled strictly from the curated
    catalog; if none exists, `url=None` and `resource_status="unavailable"`
    (never fabricates an external URL).
- `event == "quiz_score"` with `50 <= value < 90`:
    Marks the target step `completed` and advances the next non-completed step
    to `in_progress`.
- `event == "quiz_score"` with `value >= 90`:
    Marks the target step `completed`, advances the next non-completed step, and
    appends a single fast-track note to the first directly dependent downstream
    step (idempotent: never duplicates the note on repeated calls).
- `event == "completed"`:
    Same completion behavior as `50 <= value < 90`.
- `event == "skipped"`:
    Marks the target step `skippable` and advances the next non-completed step
    without adding it to `newly_mastered_skill`. Downstream prerequisites remain
    visible in the roadmap.

Input Validation
----------------
Because the backend is stateless, caller-supplied steps are checked against the
read-only taxonomy (`skills` and `resources` URLs) before applying adaptations.
"""

from typing import List
from fastapi import HTTPException
from app.services.db import db
from app.models.schemas import (
    FeedbackRequest,
    FeedbackResponse,
    RoadmapStep,
    ResourceInfo,
)


def _validate_steps_against_taxonomy(steps: List[RoadmapStep]) -> None:
    """
    Reject malformed client-supplied roadmap steps:
      - Duplicate `step_id` entries
      - Unknown `skill_id` values or mismatched `skill_name`
      - Verified resources whose (resource_id, skill_id, url) tuple does not
        match a real entry in the curated catalog
      - Unavailable resources that carry a non-null URL
    """
    skills_by_id = {s["skill_id"]: s for s in db.list_documents("skills")}
    resources_by_id = {r["resource_id"]: r for r in db.list_documents("resources")}
    seen_step_ids = set()

    for s in steps:
        if s.step_id in seen_step_ids:
            raise HTTPException(
                status_code=422,
                detail=f"Duplicate step_id '{s.step_id}' in submitted roadmap steps.",
            )
        seen_step_ids.add(s.step_id)

        skill_doc = skills_by_id.get(s.skill_id)
        if not skill_doc:
            raise HTTPException(
                status_code=422,
                detail=f"Unknown skill_id '{s.skill_id}' in submitted roadmap steps.",
            )

        canonical_name = str(skill_doc.get("name", ""))
        allowed_names = {canonical_name, f"{canonical_name} (Refresher)"}
        if s.skill_name not in allowed_names:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"skill_name '{s.skill_name}' does not match canonical skill "
                    f"'{canonical_name}' for '{s.skill_id}'."
                ),
            )

        if s.resource.resource_status == "unavailable":
            if s.resource.url is not None:
                raise HTTPException(
                    status_code=422,
                    detail=f"Unavailable resource for '{s.skill_id}' must not carry a URL.",
                )
        elif s.resource.resource_status == "verified":
            catalog_entry = resources_by_id.get(s.resource.resource_id)
            if not catalog_entry:
                raise HTTPException(
                    status_code=422,
                    detail=f"Unknown resource_id '{s.resource.resource_id}' for '{s.skill_id}'.",
                )
            if catalog_entry.get("skill_id") != s.skill_id:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"Resource '{s.resource.resource_id}' belongs to "
                        f"'{catalog_entry.get('skill_id')}', not '{s.skill_id}'."
                    ),
                )
            if catalog_entry.get("url") != s.resource.url:
                raise HTTPException(
                    status_code=422,
                    detail=f"Resource URL mismatch for '{s.resource.resource_id}'.",
                )


def handle_feedback(req: FeedbackRequest) -> FeedbackResponse:
    """Stateless adaptation over validated, caller-supplied roadmap steps."""
    steps: List[RoadmapStep] = [s.model_copy(deep=True) for s in req.steps]

    if not steps:
        return FeedbackResponse(
            message="No roadmap steps provided.",
            adaptation_applied="none",
            updated_roadmap=[],
        )

    _validate_steps_against_taxonomy(steps)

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

    # RULE 1: quiz_score < 50 -> Insert Remedial Resource Step (idempotent, closed catalog)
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

        if has_remedial_next:
            adaptation_message = (
                f"Quiz score of {req.value}% below threshold (50%). "
                f"Remedial refresher for {curr_step.skill_name} is already present."
            )
        else:
            all_resources = db.list_documents("resources")
            remedial_res = next(
                (r for r in all_resources if r.get("skill_id") == curr_step.skill_id and r.get("is_remedial")),
                None,
            )

            if remedial_res and remedial_res.get("url"):
                est_hours = float(remedial_res.get("estimated_hours", 4.0))
                res_obj = ResourceInfo(
                    resource_id=remedial_res["resource_id"],
                    title=remedial_res["title"],
                    url=remedial_res["url"],
                    type=remedial_res.get("type", "course"),
                    is_remedial=True,
                    resource_status="verified",
                    difficulty=remedial_res.get("difficulty", "beginner"),
                    estimated_hours=est_hours,
                )
            else:
                # Strict ADR-0003 invariant: NEVER fabricate an external URL.
                est_hours = 3.0
                res_obj = ResourceInfo(
                    resource_id=f"res_{curr_step.skill_id}_remedial_unavailable",
                    title=f"Verified remedial resource pending for {curr_step.skill_name}",
                    url=None,
                    type="course",
                    is_remedial=True,
                    resource_status="unavailable",
                    difficulty="beginner",
                    estimated_hours=est_hours,
                )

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

    # RULE 3: Step completed (explicit or 50 <= quiz_score < 90)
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

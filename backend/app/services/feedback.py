"""
Skillo AI v3 — Stateless Adaptive Feedback Engine with Extensible Policy
=========================================================================

Separates feedback validation and step orchestration from the adaptation policy
via the `AdaptationPolicy` protocol so deterministic rule policies can be
configured or swapped for outcome-driven policies in the future without
changing API routes or request schemas.

Default Policy (`ThresholdAdaptationPolicy`):
- `event == "quiz_score"` with `value < remedial_threshold (50)`:
    Inserts a single remedial refresher step immediately after the target step
    (idempotent). Resources come strictly from the curated catalog; if absent,
    `url=None` and `resource_status="unavailable"`.
- `event == "quiz_score"` with `remedial_threshold <= value < fast_track_threshold (90)`:
    Marks step `completed` and advances the next non-completed step to `in_progress`.
- `event == "quiz_score"` with `value >= fast_track_threshold (90)`:
    Marks step `completed`, advances next step, and appends a single fast-track
    note to the first directly dependent downstream step (idempotent).
- `event == "completed"`:
    Same completion behavior as a passing quiz score.
- `event == "skipped"`:
    Marks step `skippable` and advances next step without marking it mastered.
"""

from dataclasses import dataclass
from typing import List, Optional, Protocol
from fastapi import HTTPException
from app.services.db import db
from app.models.schemas import (
    FeedbackRequest,
    FeedbackResponse,
    RoadmapStep,
    ResourceInfo,
)


@dataclass(frozen=True)
class PolicyDecision:
    adaptation_type: str
    message: str
    newly_mastered_skill: Optional[str] = None
    insert_remedial: bool = False
    mark_completed: bool = False
    mark_skipped: bool = False
    fast_track_downstream: bool = False
    advance_next: bool = False


class AdaptationPolicy(Protocol):
    """Extensible interface for feedback-driven roadmap adaptation policies."""

    def evaluate(
        self,
        event: str,
        value: Optional[float],
        curr_step: RoadmapStep,
        has_remedial_next: bool,
    ) -> PolicyDecision:
        ...


@dataclass(frozen=True)
class ThresholdAdaptationPolicy:
    """Configurable deterministic threshold policy (default stateless policy)."""

    remedial_threshold: float = 50.0
    fast_track_threshold: float = 90.0

    def evaluate(
        self,
        event: str,
        value: Optional[float],
        curr_step: RoadmapStep,
        has_remedial_next: bool,
    ) -> PolicyDecision:
        if event == "quiz_score" and value is not None and value < self.remedial_threshold:
            if has_remedial_next:
                msg = (
                    f"Quiz score of {value}% below threshold ({self.remedial_threshold:.0f}%). "
                    f"Remedial refresher for {curr_step.skill_name} is already present."
                )
            else:
                msg = (
                    f"Quiz score of {value}% below threshold ({self.remedial_threshold:.0f}%). "
                    f"Remedial refresher inserted for {curr_step.skill_name}."
                )
            return PolicyDecision(
                adaptation_type="remedial_insertion",
                message=msg,
                insert_remedial=not has_remedial_next,
            )

        if event == "quiz_score" and value is not None and value >= self.fast_track_threshold:
            return PolicyDecision(
                adaptation_type="fast_track",
                message=(
                    f"Exceptional quiz score of {value}%! Marked {curr_step.skill_name} "
                    f"complete and fast-tracked subsequent step."
                ),
                newly_mastered_skill=curr_step.skill_name,
                mark_completed=True,
                fast_track_downstream=True,
                advance_next=True,
            )

        if event == "completed" or (
            event == "quiz_score" and value is not None and value >= self.remedial_threshold
        ):
            return PolicyDecision(
                adaptation_type="step_completed",
                message=f"Completed {curr_step.skill_name}! Advanced to next roadmap milestone.",
                newly_mastered_skill=curr_step.skill_name,
                mark_completed=True,
                advance_next=True,
            )

        if event == "skipped":
            return PolicyDecision(
                adaptation_type="step_skipped",
                message=f"Marked {curr_step.skill_name} as skipped.",
                mark_skipped=True,
                advance_next=True,
            )

        return PolicyDecision(
            adaptation_type="status_update",
            message="Roadmap state updated.",
        )


DEFAULT_ADAPTATION_POLICY: AdaptationPolicy = ThresholdAdaptationPolicy()


def _validate_steps_against_taxonomy(steps: List[RoadmapStep]) -> None:
    """Reject malformed caller-supplied steps with invalid skills, names, IDs, or URLs."""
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


def _build_remedial_step(curr_step: RoadmapStep, score: Optional[float]) -> RoadmapStep:
    """Construct a closed-catalog remedial step (never fabricates external URLs)."""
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

    return RoadmapStep(
        step_id=f"step_{curr_step.step}_remedial_{curr_step.skill_id}",
        step=curr_step.step + 1,
        skill_id=curr_step.skill_id,
        skill_name=f"{curr_step.skill_name} (Refresher)",
        resource=res_obj,
        type="course",
        status="in_progress",
        explanation=(
            f"Remedial refresher module automatically added after scoring "
            f"{score}% on {curr_step.skill_name}."
        ),
        is_remedial=True,
        prerequisites=list(curr_step.prerequisites),
        gap_score=curr_step.gap_score,
        difficulty_stage="remedial",
        estimated_hours=est_hours,
    )


def handle_feedback(
    req: FeedbackRequest,
    policy: AdaptationPolicy = DEFAULT_ADAPTATION_POLICY,
) -> FeedbackResponse:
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
    has_remedial_next = (
        target_step_idx + 1 < len(steps)
        and steps[target_step_idx + 1].is_remedial
        and steps[target_step_idx + 1].skill_id == curr_step.skill_id
    )

    decision = policy.evaluate(req.event, req.value, curr_step, has_remedial_next)

    if decision.insert_remedial:
        curr_step.status = "in_progress"
        steps.insert(target_step_idx + 1, _build_remedial_step(curr_step, req.value))
    elif decision.mark_completed:
        curr_step.status = "completed"
    elif decision.mark_skipped:
        curr_step.status = "skippable"

    if decision.advance_next and target_step_idx + 1 < len(steps):
        if steps[target_step_idx + 1].status != "completed":
            steps[target_step_idx + 1].status = "in_progress"

    if decision.fast_track_downstream:
        for next_step in steps[target_step_idx + 1 :]:
            if curr_step.skill_name in next_step.prerequisites:
                suffix = " (Fast-track candidate: prerequisite scored >= 90%)"
                if suffix not in next_step.explanation:
                    next_step.explanation += suffix
                break

    for idx, s in enumerate(steps):
        s.step = idx + 1

    return FeedbackResponse(
        message=decision.message,
        adaptation_applied=decision.adaptation_type,
        updated_roadmap=steps,
        newly_mastered_skill=decision.newly_mastered_skill,
    )

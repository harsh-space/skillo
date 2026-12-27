from typing import List, Optional, Dict, Any, Literal
from pydantic import BaseModel, Field


class CandidateRole(BaseModel):
    role_id: str
    name: str
    score: float


class GoalParseRequest(BaseModel):
    goal_text: str = Field(..., min_length=1)


class GoalParseResponse(BaseModel):
    target_role: Optional[str] = None
    target_role_id: Optional[str] = None
    target_skills: List[str] = Field(default_factory=list)
    parsed_intent: Optional[str] = None
    confidence: Optional[float] = None
    is_ambiguous: bool = False
    status: Literal["matched", "ambiguous", "out_of_scope"] = "matched"
    candidate_roles: List[CandidateRole] = Field(default_factory=list)
    model_used: Optional[str] = None


class ResourceInfo(BaseModel):
    resource_id: str
    title: str
    url: Optional[str] = None
    type: str = "course"  # course | project | assessment
    is_remedial: bool = False
    resource_status: str = "verified"  # verified | unavailable
    difficulty: Optional[Literal["beginner", "intermediate", "advanced"]] = None
    estimated_hours: Optional[float] = None


class RoadmapStep(BaseModel):
    step_id: str
    step: int
    skill_id: str
    skill_name: str
    resource: ResourceInfo
    type: str = "course"
    status: str = "not_started"  # not_started | in_progress | completed | skippable
    explanation: str = ""
    is_remedial: bool = False
    prerequisites: List[str] = Field(default_factory=list)
    gap_score: float = 0.0
    difficulty_stage: Literal["foundations", "core", "advanced", "remedial"] = "core"
    estimated_hours: float = 4.0


class GapSkillDetail(BaseModel):
    skill_id: str
    name: str
    similarity_score: float
    status: str  # missing | partial | matched
    closest_matched_skill: Optional[str] = None
    match_tier: Optional[str] = None  # exact_or_alias | related_skill | dense_semantic | partial_match | tfidf | gap
    is_partial_match: bool = False


class GapSummary(BaseModel):
    missing_skills: List[str]
    matched_skills: List[str]
    partial_skills: List[str] = Field(default_factory=list)
    details: List[GapSkillDetail] = Field(default_factory=list)


class RecommendRequest(BaseModel):
    target_role_id: Optional[str] = None
    goal_text: Optional[str] = None
    current_skills: List[str] = Field(default_factory=list)
    preferred_type: Optional[str] = "course"


class RoadmapResponse(BaseModel):
    target_role: str
    target_role_id: str
    roadmap: List[RoadmapStep]
    gap_summary: GapSummary
    total_estimated_hours: float = 0.0
    model_backend: str = "unavailable"
    taxonomy_version: str = "3.0.0"
    pipeline_version: str = "3.0.0"
    updated_at: str


class FeedbackRequest(BaseModel):
    steps: List[RoadmapStep]
    step_id: str
    event: str  # "quiz_score" | "completed" | "skipped"
    value: Optional[float] = None  # e.g., 40.0 for a quiz score


class FeedbackResponse(BaseModel):
    message: str
    adaptation_applied: str
    updated_roadmap: List[RoadmapStep]
    newly_mastered_skill: Optional[str] = None
    gap_summary: Optional[GapSummary] = None


class ExplainRequest(BaseModel):
    step: RoadmapStep
    target_role: str
    all_steps: List[RoadmapStep] = Field(default_factory=list)


class ExplanationResponse(BaseModel):
    step_id: str
    skill_name: str
    explanation: str
    grounded_facts: Dict[str, Any]
    source: str = "template"  # "gemini" | "template"

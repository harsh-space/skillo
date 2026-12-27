"""
Skillo AI v3 — Core Pipeline, Taxonomy, Boundary & Invariant Tests
==================================================================

Replaces legacy Firestore/auth/seed_db tests with stateless v3 tests so the
entire `pytest -q` suite collects and passes cleanly.
"""

import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BACKEND_DIR = os.path.join(REPO_ROOT, "backend")

if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import networkx as nx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.schemas import FeedbackRequest
from app.services.db import db
from app.services.feedback import handle_feedback
from app.services.gap_analysis import _compute_cosine_similarity, run_gap_analysis
from app.services.goal_parser import _semantic_embed_parse
from app.services.path_generator import build_prerequisite_graph, generate_learning_path
from app.services.xai import generate_grounded_explanation

client = TestClient(app)


# ---------------------------------------------------------------------------
# Taxonomy & Graph Invariants
# ---------------------------------------------------------------------------

def test_seed_counts_exact():
    assert len(db.list_documents("skills")) == 36
    assert len(db.list_documents("roles")) == 6
    assert len(db.list_documents("prerequisites")) == 29
    assert len(db.list_documents("resources")) == 49


def test_no_orphaned_prereq_ids():
    skill_ids = {s["skill_id"] for s in db.list_documents("skills")}
    for p in db.list_documents("prerequisites"):
        assert p["from_skill_id"] in skill_ids
        assert p["to_skill_id"] in skill_ids


def test_no_orphaned_resource_skill_ids():
    skill_ids = {s["skill_id"] for s in db.list_documents("skills")}
    for r in db.list_documents("resources"):
        assert r["skill_id"] in skill_ids
        assert r.get("difficulty") in ("beginner", "intermediate", "advanced")
        assert isinstance(r.get("estimated_hours"), (int, float)) and r["estimated_hours"] > 0


def test_dag_no_cycles():
    g = build_prerequisite_graph()
    assert nx.is_directed_acyclic_graph(g)


def test_cosine_similarity_bounded():
    v1 = np.array([1.0, 2.0, 3.0])
    assert abs(_compute_cosine_similarity(v1, v1) - 1.0) < 1e-5
    assert abs(_compute_cosine_similarity(v1, v1 * 10.0) - 1.0) < 1e-5
    assert abs(_compute_cosine_similarity(v1, -v1) - (-1.0)) < 1e-5
    assert _compute_cosine_similarity(v1, np.zeros(3)) == 0.0


# ---------------------------------------------------------------------------
# Goal Parsing, Gap Analysis & Path Ordering
# ---------------------------------------------------------------------------

def test_goal_parsing_worked_examples():
    roles = db.list_documents("roles")
    skills = db.list_documents("skills")

    backend = _semantic_embed_parse("I want to become a backend developer", roles, skills)
    assert backend.target_role_id == "role_backend_developer"

    ai = _semantic_embed_parse("I want to become an AI engineer", roles, skills)
    assert ai.target_role_id == "role_ai_engineer"
    assert "LLM Applications & RAG Systems" in ai.target_skills


def test_python_level_distinction_stays_gap():
    gap_result = run_gap_analysis(["HTML", "CSS", "Python (basic)"], "role_backend_developer")
    assert "Python (advanced)" in gap_result.missing_skills
    assert "SQL & Relational Databases" in gap_result.missing_skills
    assert "REST APIs" in gap_result.missing_skills


def test_path_generation_prerequisite_closure_and_order():
    current_skills = ["HTML", "CSS", "Python (basic)"]
    steps = generate_learning_path(["Authentication & JWT", "REST APIs"], current_skills)
    ids = [s.skill_id for s in steps]

    g = build_prerequisite_graph()
    mastered_ids = {"skill_html", "skill_css", "skill_python_basics"}
    for i, sid in enumerate(ids):
        for anc in nx.ancestors(g, sid):
            if anc not in mastered_ids:
                assert anc in ids[:i], f"Missing or out-of-order prerequisite {anc} for {sid}"


def test_xai_grounded_explanation():
    steps = generate_learning_path(
        ["Python (advanced)", "SQL & Relational Databases", "REST APIs"],
        ["HTML", "CSS", "Python (basic)"],
    )
    rest_step = next(s for s in steps if "rest api" in s.skill_name.lower())
    explanation = generate_grounded_explanation(rest_step, "Backend Developer", steps)
    assert len(explanation) > 20
    assert any(w in explanation.lower() for w in ("rest", "python", "sql", "backend"))


# ---------------------------------------------------------------------------
# Adaptive Feedback Boundaries, Idempotency & Input Validation
# ---------------------------------------------------------------------------

def _sample_steps():
    return generate_learning_path(
        ["Python (advanced)", "SQL & Relational Databases", "REST APIs"],
        ["HTML", "CSS", "Python (basic)"],
    )


def test_feedback_boundary_49_inserts_remedial_once():
    steps = _sample_steps()
    first = steps[0]

    res1 = handle_feedback(FeedbackRequest(steps=steps, step_id=first.step_id, event="quiz_score", value=49))
    assert res1.adaptation_applied == "remedial_insertion"
    assert len(res1.updated_roadmap) == len(steps) + 1
    assert res1.updated_roadmap[1].is_remedial is True

    # Repeated 49 on the same step must NOT insert a second remedial step
    res2 = handle_feedback(
        FeedbackRequest(steps=res1.updated_roadmap, step_id=first.step_id, event="quiz_score", value=49)
    )
    assert len(res2.updated_roadmap) == len(res1.updated_roadmap)


def test_feedback_boundary_50_and_89_complete_step():
    for score in (50, 89):
        steps = _sample_steps()
        res = handle_feedback(FeedbackRequest(steps=steps, step_id=steps[0].step_id, event="quiz_score", value=score))
        assert res.adaptation_applied == "step_completed"
        assert res.updated_roadmap[0].status == "completed"
        assert res.newly_mastered_skill == steps[0].skill_name


def test_feedback_boundary_90_fast_tracks_once():
    steps = _sample_steps()
    res1 = handle_feedback(FeedbackRequest(steps=steps, step_id=steps[0].step_id, event="quiz_score", value=90))
    assert res1.adaptation_applied == "fast_track"
    assert res1.updated_roadmap[0].status == "completed"

    # Calling again should not duplicate the fast-track annotation
    res2 = handle_feedback(FeedbackRequest(steps=res1.updated_roadmap, step_id=steps[0].step_id, event="quiz_score", value=95))
    for s in res2.updated_roadmap:
        assert s.explanation.count("Fast-track candidate") <= 1


def test_feedback_skipped_does_not_mark_mastered():
    steps = _sample_steps()
    res = handle_feedback(FeedbackRequest(steps=steps, step_id=steps[0].step_id, event="skipped"))
    assert res.adaptation_applied == "step_skipped"
    assert res.updated_roadmap[0].status == "skippable"
    assert res.newly_mastered_skill is None


def test_feedback_rejects_unverified_url_and_unknown_skill():
    steps = _sample_steps()
    bad_skill = steps[0].model_copy(deep=True)
    bad_skill.skill_id = "skill_does_not_exist"
    res = client.post(
        "/api/v1/feedback",
        json={"steps": [bad_skill.model_dump()], "step_id": bad_skill.step_id, "event": "completed"},
    )
    assert res.status_code == 422

    bad_url = steps[0].model_copy(deep=True)
    bad_url.resource.url = "https://evil.example.com/fake-course"
    bad_url.resource.resource_status = "verified"
    res2 = client.post(
        "/api/v1/feedback",
        json={"steps": [bad_url.model_dump()], "step_id": bad_url.step_id, "event": "completed"},
    )
    assert res2.status_code == 422


def test_recommend_enforces_status_for_goal_text(monkeypatch):
    from app.models.schemas import CandidateRole, GoalParseResponse

    async def fake_ambiguous(_goal_text: str):
        return GoalParseResponse(
            target_role="Backend Developer",
            target_role_id="role_backend_developer",
            status="ambiguous",
            is_ambiguous=True,
            confidence=0.45,
            candidate_roles=[
                CandidateRole(role_id="role_backend_developer", name="Backend Developer", score=0.45),
                CandidateRole(role_id="role_devops_engineer", name="DevOps Engineer", score=0.43),
            ],
            parsed_intent="Ambiguous goal.",
        )

    monkeypatch.setattr("app.api.recommend.parse_goal", fake_ambiguous)
    res_amb = client.post("/api/v1/recommend", json={"goal_text": "cloud and backend"})
    assert res_amb.status_code == 409
    assert res_amb.json()["detail"]["code"] == "GOAL_AMBIGUOUS"

    async def fake_oos(_goal_text: str):
        return GoalParseResponse(
            target_role=None,
            target_role_id=None,
            status="out_of_scope",
            is_ambiguous=False,
            confidence=0.10,
            candidate_roles=[],
            parsed_intent="Unsupported goal.",
        )

    monkeypatch.setattr("app.api.recommend.parse_goal", fake_oos)
    res_oos = client.post("/api/v1/recommend", json={"goal_text": "pediatric surgeon"})
    assert res_oos.status_code == 422
    assert res_oos.json()["detail"]["code"] == "GOAL_OUT_OF_SCOPE"

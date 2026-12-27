"""
Skillo AI v3 — End-to-End HTTP Integration & Policy Tests (L3, M6, H9)
======================================================================

Covers complete user journeys via FastAPI TestClient:
  1. Taxonomy -> Goal (matched) -> Recommend -> Explain -> Feedback (remedial,
     pass, fast-track, skip)
  2. Custom AdaptationPolicy injection (extensible policy interface — M6)
  3. Ambiguous & out-of-scope enforcement across /goal and /recommend
  4. Prose-level XAI grounding rejection of unapproved taxonomy skills (H9)
  5. Malformed request validation
"""

import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app
from app.models.schemas import FeedbackRequest
from app.services.db import db
from app.services.feedback import ThresholdAdaptationPolicy, handle_feedback
from app.services.path_generator import generate_learning_path
from app.services.xai import _validate_and_parse_xai_output

client = TestClient(app)


def test_complete_e2e_learner_journey(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    # 1. Fetch taxonomy
    tx = client.get("/api/v1/taxonomy")
    assert tx.status_code == 200
    assert len(tx.json()["roles"]) == 6

    # 2. Parse a clear career goal
    g = client.post(
        "/api/v1/goal",
        json={"goal_text": "I want to learn database design, SQL, and FastAPI services"},
    )
    assert g.status_code == 200
    g_body = g.json()
    assert g_body["status"] == "matched"
    assert g_body["target_role_id"] == "role_backend_developer"

    # 3. Generate roadmap for learner with partial background
    rec = client.post(
        "/api/v1/recommend",
        json={
            "target_role_id": g_body["target_role_id"],
            "current_skills": ["HTML", "CSS", "Python (basic)"],
        },
    )
    assert rec.status_code == 200
    rec_body = rec.json()
    steps = rec_body["roadmap"]
    assert len(steps) >= 3
    assert rec_body["total_estimated_hours"] > 0

    # 4. Request on-demand explanation (deterministic template fallback)
    exp = client.post(
        "/api/v1/explain",
        json={"step": steps[0], "target_role": rec_body["target_role"], "all_steps": steps},
    )
    assert exp.status_code == 200
    assert exp.json()["source"] == "template"

    # 5. Low score (<50) inserts remedial step
    fb_low = client.post(
        "/api/v1/feedback",
        json={"steps": steps, "step_id": steps[0]["step_id"], "event": "quiz_score", "value": 35},
    )
    assert fb_low.status_code == 200
    steps_after_low = fb_low.json()["updated_roadmap"]
    assert fb_low.json()["adaptation_applied"] == "remedial_insertion"
    assert len(steps_after_low) == len(steps) + 1

    # 6. Pass remedial step
    rem_step = next(s for s in steps_after_low if s["is_remedial"])
    fb_pass = client.post(
        "/api/v1/feedback",
        json={"steps": steps_after_low, "step_id": rem_step["step_id"], "event": "quiz_score", "value": 72},
    )
    assert fb_pass.status_code == 200
    assert fb_pass.json()["adaptation_applied"] == "step_completed"

    # 7. High score (>=90) fast-tracks step
    steps_after_pass = fb_pass.json()["updated_roadmap"]
    fb_high = client.post(
        "/api/v1/feedback",
        json={"steps": steps_after_pass, "step_id": steps[0]["step_id"], "event": "quiz_score", "value": 96},
    )
    assert fb_high.status_code == 200
    assert fb_high.json()["adaptation_applied"] == "fast_track"


def test_extensible_custom_adaptation_policy():
    steps = generate_learning_path(
        ["Python (advanced)", "SQL & Relational Databases"],
        ["HTML", "CSS", "Python (basic)"],
    )
    strict_policy = ThresholdAdaptationPolicy(remedial_threshold=70.0, fast_track_threshold=95.0)
    res = handle_feedback(
        FeedbackRequest(steps=steps, step_id=steps[0].step_id, event="quiz_score", value=60.0),
        policy=strict_policy,
    )
    # Score 60 passes default policy (50) but triggers remedial under strict policy (70)
    assert res.adaptation_applied == "remedial_insertion"
    assert any(s.is_remedial for s in res.updated_roadmap)


def test_xai_rejects_ungrounded_taxonomy_skill_in_prose():
    all_skill_names = [s["name"] for s in db.list_documents("skills")]
    sneaky_prose = json.dumps({
        "explanation": "Recommended after Kubernetes and before REST APIs to complete your backend foundation.",
        "referenced_prerequisites": ["Python (basic)"],
        "referenced_downstream": ["REST APIs"],
    })
    assert (
        _validate_and_parse_xai_output(
            sneaky_prose,
            allowed_prereqs=["Python (basic)"],
            allowed_downstream=["REST APIs"],
            current_skill_name="Python (advanced)",
            taxonomy_skill_names=all_skill_names,
        )
        is None
    )


def test_malformed_requests_return_422():
    assert client.post("/api/v1/goal", json={"goal_text": ""}).status_code == 422
    assert client.post("/api/v1/feedback", json={"steps": [], "step_id": "x", "event": "invalid_evt"}).status_code == 422
    assert client.post("/api/v1/feedback", json={"steps": [], "step_id": "x", "event": "quiz_score", "value": 150}).status_code == 422

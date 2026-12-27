import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app
from app.services.xai import _validate_and_parse_xai_output

client = TestClient(app)


def test_health_reports_dependencies():
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "healthy"
    assert body["version"] == "3.0.0"
    assert body["taxonomy_loaded"] is True
    assert body["taxonomy_counts"]["roles"] >= 6
    assert "embedding_backend" in body


def test_auth_and_profile_routes_removed():
    assert client.post("/api/v1/auth/login", json={}).status_code == 404
    assert client.post("/api/v1/auth/signup", json={}).status_code == 404
    assert client.get("/api/v1/profile/test_id").status_code == 404
    assert client.get("/api/v1/history/test_id").status_code == 404


def test_taxonomy_loaded():
    res = client.get("/api/v1/taxonomy")
    assert res.status_code == 200
    data = res.json()
    assert len(data["skills"]) > 0
    assert len(data["roles"]) >= 6


def test_stateless_recommend_and_stages_hours():
    res = client.post(
        "/api/v1/recommend",
        json={
            "target_role_id": "role_backend_developer",
            "current_skills": ["HTML", "CSS", "Python (basic)"],
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["target_role_id"] == "role_backend_developer"
    assert body["total_estimated_hours"] > 0
    assert len(body["roadmap"]) > 0
    for step in body["roadmap"]:
        assert step["difficulty_stage"] in ("foundations", "core", "advanced", "remedial")
        assert step["estimated_hours"] > 0
        # Never invent developer.mozilla.org fallback
        if step["resource"]["resource_status"] == "unavailable":
            assert step["resource"]["url"] is None


def test_stateless_feedback_remedial_no_fake_url():
    rec = client.post(
        "/api/v1/recommend",
        json={"target_role_id": "role_backend_developer", "current_skills": []},
    ).json()
    steps = rec["roadmap"]
    target_step = steps[0]

    fb = client.post(
        "/api/v1/feedback",
        json={
            "steps": steps,
            "step_id": target_step["step_id"],
            "event": "quiz_score",
            "value": 40,
        },
    )
    assert fb.status_code == 200
    body = fb.json()
    assert body["adaptation_applied"] == "remedial_insertion"
    remedial_steps = [s for s in body["updated_roadmap"] if s["is_remedial"]]
    assert len(remedial_steps) == 1
    rem_res = remedial_steps[0]["resource"]
    if rem_res["resource_status"] == "unavailable":
        assert rem_res["url"] is None


def test_stateless_explain_template_fallback(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    rec = client.post(
        "/api/v1/recommend",
        json={"target_role_id": "role_backend_developer", "current_skills": ["Python (basic)"]},
    ).json()
    steps = rec["roadmap"]
    res = client.post(
        "/api/v1/explain",
        json={"step": steps[0], "target_role": rec["target_role"], "all_steps": steps},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["source"] == "template"
    assert len(body["explanation"]) > 15


def test_xai_adversarial_grounding_rejection():
    bad_outputs = [
        "invalid json",
        json.dumps({"explanation": "Too short"}),
        json.dumps({
            "explanation": "Recommended after Quantum Magic and before REST APIs for your role.",
            "referenced_prerequisites": ["Quantum Magic"],
            "referenced_downstream": ["REST APIs"],
        }),
        json.dumps({
            "explanation": "Recommended after Python (basic) and before Fake Skill for your role.",
            "referenced_prerequisites": ["Python (basic)"],
            "referenced_downstream": ["Fake Skill"],
        }),
    ]
    for payload in bad_outputs:
        assert _validate_and_parse_xai_output(payload, ["Python (basic)"], ["REST APIs"]) is None

    good = json.dumps({
        "explanation": "Recommended after Python (basic) and before REST APIs to build backend fluency.",
        "referenced_prerequisites": ["Python (basic)"],
        "referenced_downstream": ["REST APIs"],
    })
    assert _validate_and_parse_xai_output(good, ["Python (basic)"], ["REST APIs"]) is not None

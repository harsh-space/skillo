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
    assert body["version"] == "3.0.1"
    assert body["taxonomy_loaded"] is True
    assert body["taxonomy_counts"]["roles"] >= 6
    assert "embedding_backend" in body
    assert isinstance(body["dense_embeddings_active"], bool)
    assert body["fallback_active"] is (not body["dense_embeddings_active"])
    expected_status = "healthy" if body["dense_embeddings_active"] else "degraded"
    assert body["status"] == expected_status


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


def test_fallback_goal_parser_never_defaults_to_backend(monkeypatch):
    from app.services import goal_parser
    from app.services.db import db

    monkeypatch.setattr(goal_parser, "_dense_semantic_parse", lambda *a, **kw: None)
    roles = db.list_documents("roles")
    skills = db.list_documents("skills")

    oos = goal_parser._semantic_embed_parse("I want to become a pediatric surgeon", roles, skills)
    assert oos.status == "out_of_scope"
    assert oos.target_role_id is None
    assert oos.target_role is None

    gibberish = goal_parser._semantic_embed_parse("asdfghjkl", roles, skills)
    assert gibberish.status == "out_of_scope"
    assert gibberish.target_role_id is None


def test_llm_goal_output_supports_ambiguous_and_out_of_scope():
    from app.services.goal_parser import _validate_llm_goal_output
    from app.services.db import db

    roles = db.list_documents("roles")
    skills = db.list_documents("skills")

    oos = _validate_llm_goal_output(
        json.dumps({"status": "out_of_scope", "target_role": None, "candidate_roles": [], "intent_summary": "Not a software role."}),
        roles, skills, "TestLLM",
    )
    assert oos is not None and oos.status == "out_of_scope" and oos.target_role_id is None

    amb = _validate_llm_goal_output(
        json.dumps({
            "status": "ambiguous",
            "target_role": None,
            "candidate_roles": ["Backend Developer", "DevOps Engineer"],
            "intent_summary": "Spans backend and DevOps.",
        }),
        roles, skills, "TestLLM",
    )
    assert amb is not None and amb.status == "ambiguous" and amb.is_ambiguous is True
    assert len(amb.candidate_roles) == 2

    # Unknown role must be rejected
    bad = _validate_llm_goal_output(
        json.dumps({"status": "matched", "target_role": "Astronaut", "candidate_roles": [], "intent_summary": "Invalid role."}),
        roles, skills, "TestLLM",
    )
    assert bad is None


def test_feedback_rejects_duplicate_step_ids_and_mismatched_resource():
    rec = client.post(
        "/api/v1/recommend",
        json={"target_role_id": "role_backend_developer", "current_skills": ["HTML", "CSS", "Python (basic)"]},
    ).json()
    steps = rec["roadmap"]
    assert len(steps) >= 2

    # Duplicate step_id
    dup = dict(steps[0])
    res_dup = client.post(
        "/api/v1/feedback",
        json={"steps": [steps[0], dup], "step_id": steps[0]["step_id"], "event": "completed"},
    )
    assert res_dup.status_code == 422

    # Valid URL from step 1 combined with resource_id from step 0
    mismatched = json.loads(json.dumps(steps[0]))
    mismatched["resource"]["url"] = steps[1]["resource"]["url"]
    mismatched["resource"]["resource_status"] = "verified"
    res_mis = client.post(
        "/api/v1/feedback",
        json={"steps": [mismatched], "step_id": mismatched["step_id"], "event": "completed"},
    )
    assert res_mis.status_code == 422

    # Mismatched skill_name for valid skill_id
    bad_name = json.loads(json.dumps(steps[0]))
    bad_name["skill_name"] = "Completely Different Skill"
    res_name = client.post(
        "/api/v1/feedback",
        json={"steps": [bad_name], "step_id": bad_name["step_id"], "event": "completed"},
    )
    assert res_name.status_code == 422


def test_role_aliases_unique_and_valid():
    from app.services.db import db

    roles = db.list_documents("roles")
    assert all(len(r.get("aliases", [])) > 0 for r in roles)
    assert all(len(r.get("keywords", [])) > 0 for r in roles)
    seen = {}
    for r in roles:
        role_aliases = {a.lower().strip() for a in r.get("aliases", [])}
        seen_kw = set()
        for alias in r.get("aliases", []):
            key = alias.lower().strip()
            assert key not in seen, f"Duplicate alias '{alias}' in {seen[key]} and {r['role_id']}"
            seen[key] = r["role_id"]
        for kw in r.get("keywords", []):
            key = kw.lower().strip()
            assert key, f"Empty keyword in {r['role_id']}"
            assert key not in seen_kw, f"Duplicate keyword '{kw}' in {r['role_id']}"
            assert key not in role_aliases, f"Keyword '{kw}' overlaps alias in {r['role_id']}"
            seen_kw.add(key)


def test_fallback_single_broad_keyword_is_not_decisive(monkeypatch):
    from app.services import goal_parser
    from app.services.db import db

    monkeypatch.setattr(goal_parser, "_dense_semantic_parse", lambda *a, **kw: None)
    roles = db.list_documents("roles")
    skills = db.list_documents("skills")

    # A single generic technology keyword ('sql' / 'pipeline') should not confidently
    # establish an unrelated career goal on its own.
    res = goal_parser._semantic_embed_parse("I want to study history and sql", roles, skills)
    assert res.status != "matched" or res.target_role_id != "role_backend_developer" or res.confidence < 0.50


def test_fallback_goal_classification_matrix(monkeypatch):
    import pytest
    from app.services import goal_parser
    from app.services.db import db

    monkeypatch.setattr(goal_parser, "_dense_semantic_parse", lambda *a, **kw: None)
    roles = db.list_documents("roles")
    skills = db.list_documents("skills")

    cases = [
        ("I want to become a backend developer", ("matched",), "role_backend_developer"),
        ("I want to become a frontend engineer", ("matched",), "role_frontend_developer"),
        ("I want to become a devops engineer", ("matched",), "role_devops_engineer"),
        ("I want to become a machine learning engineer", ("matched",), "role_ml_engineer"),
        ("I want to become an AI engineer", ("matched",), "role_ai_engineer"),
        ("I want to ship production LLM retrieval systems using vector databases", ("matched",), "role_ai_engineer"),
        ("I want to specialize in modern browser interfaces and CSS layouts", ("matched",), "role_frontend_developer"),
        # Both ML Engineer and AI Engineer share Python & Deep Learning in TF-IDF fallback
        ("I want to train statistical classifiers and deep neural networks in Python", ("matched", "ambiguous"), "role_ml_engineer"),
        ("I want to become a pediatric surgeon", ("out_of_scope",), None),
        ("asdfghjkl", ("out_of_scope",), None),
        ("I want to study history and sql", ("out_of_scope",), None),
    ]
    for query, exp_statuses, exp_role in cases:
        res = goal_parser._semantic_embed_parse(query, roles, skills)
        assert res.status in exp_statuses, f"Query={query!r}: expected status in {exp_statuses}, got {res.status}"
        assert res.target_role_id == exp_role, f"Query={query!r}: expected role {exp_role}, got {res.target_role_id}"


def test_goal_and_recommend_contract_agree():
    goal_query = "I want to become a licensed commercial airline pilot"
    g_res = client.post("/api/v1/goal", json={"goal_text": goal_query})
    assert g_res.status_code == 200
    g_body = g_res.json()

    r_res = client.post("/api/v1/recommend", json={"goal_text": goal_query})
    if g_body["status"] == "out_of_scope":
        assert r_res.status_code == 422
        assert r_res.json()["detail"]["code"] == "GOAL_OUT_OF_SCOPE"
    elif g_body["status"] == "ambiguous":
        assert r_res.status_code == 409
        assert r_res.json()["detail"]["code"] == "GOAL_AMBIGUOUS"
    else:
        assert r_res.status_code == 200
        assert r_res.json()["target_role_id"] == g_body["target_role_id"]

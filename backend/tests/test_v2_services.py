"""
Unit tests for Skillo AI v2 services (ADR-0001, ADR-0002, ADR-0003).

Covers:
  - embedding_service cosine clamping, zero-vector safety, and normalization
  - goal_parser dense MiniLM classification & TF-IDF fallback mode
  - gap_analysis 3-tier hybrid matching (exact/alias, dense, partial_match, level safety)
  - resource_ranker constrained catalog scoring (zero hallucinated URLs, remedial vs primary)
  - path_generator catalog integrity across all 6 roles
"""

import os
import sys
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest

BACKEND_DIR = Path(__file__).parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

from app.services import embedding_service
from app.services.db import db
from app.services.gap_analysis import run_gap_analysis
from app.services.goal_parser import _semantic_embed_parse
from app.services.path_generator import generate_learning_path
from app.services.resource_ranker import rank_resources_for_skill, score_resource


# ── Embedding Service ────────────────────────────────────────────────────────

def test_cosine_similarity_clamped_and_zero_safe():
    # Identical vectors -> 1.0 (not 1.0000001)
    v = np.array([1.0, 2.0, 3.0], dtype=np.float32)
    sim = embedding_service.cosine_similarity(v, v)
    assert 0.0 <= sim <= 1.0
    assert sim == pytest.approx(1.0, abs=1e-6)

    # Opposite vectors -> clamped to 0.0
    assert embedding_service.cosine_similarity(v, -v) == 0.0

    # Zero / None inputs -> 0.0
    z = np.zeros(3, dtype=np.float32)
    assert embedding_service.cosine_similarity(v, z) == 0.0
    assert embedding_service.cosine_similarity(None, v) == 0.0


def test_dense_embedding_normalization_if_available():
    vec = embedding_service.encode_text("backend developer building FastAPI services")
    if vec is None:
        pytest.skip("Dense embedding model not available in this environment")
    assert vec.ndim == 1
    assert np.linalg.norm(vec) == pytest.approx(1.0, abs=1e-4)


# ── Goal Parser ──────────────────────────────────────────────────────────────

def test_goal_parser_handles_typos_and_synonyms_with_dense():
    roles = db.list_documents("roles")
    skills = db.list_documents("skills")
    if embedding_service.get_dense_model() is None:
        pytest.skip("Dense embedding model not available")

    res_typo = _semantic_embed_parse("fruntend develper with reeact and nexxt.js", roles, skills)
    assert res_typo.target_role_id == "role_frontend_developer"
    assert res_typo.confidence is not None
    assert 0.0 <= res_typo.confidence <= 1.0
    assert res_typo.model_used and "all-MiniLM-L6-v2" in res_typo.model_used

    res_syn = _semantic_embed_parse(
        "I want to create component-based UIs with state management and routing",
        roles,
        skills,
    )
    assert res_syn.target_role_id == "role_frontend_developer"


def test_goal_parser_falls_back_to_tfidf_when_dense_unavailable():
    roles = db.list_documents("roles")
    skills = db.list_documents("skills")
    with patch("app.services.goal_parser._dense_semantic_parse", return_value=None):
        res = _semantic_embed_parse(
            "I want to become a backend developer building APIs and SQL databases",
            roles,
            skills,
        )
    assert res.target_role_id == "role_backend_developer"
    assert res.parsed_intent is not None
    assert "TF-IDF" in res.parsed_intent


# ── Hybrid Gap Analysis (ADR-0002) ───────────────────────────────────────────

def test_gap_analysis_tier1_alias_kubernetes():
    gap = run_gap_analysis(["Kubernetes"], "role_devops_engineer")
    k8s = next(d for d in gap.details if d.skill_id == "skill_kubernetes")
    assert k8s.status == "matched"
    assert k8s.similarity_score == 1.0
    assert k8s.match_tier == "exact_or_alias"

    gap_k8s = run_gap_analysis(["k8s"], "role_devops_engineer")
    k8s_short = next(d for d in gap_k8s.details if d.skill_id == "skill_kubernetes")
    assert k8s_short.status == "matched"
    assert k8s_short.match_tier == "exact_or_alias"


def test_gap_analysis_python_basic_does_not_satisfy_advanced():
    gap = run_gap_analysis(["Python (basic)"], "role_backend_developer")
    py_adv = next(d for d in gap.details if d.skill_id == "skill_python_advanced")
    assert py_adv.status in ("missing", "partial")
    assert "Python (advanced)" in gap.missing_skills


def test_gap_analysis_flags_partial_match_without_auto_passing():
    if embedding_service.get_dense_model() is None:
        pytest.skip("Dense embedding model not available")
    gap = run_gap_analysis(["Python (basic)"], "role_backend_developer")
    py_adv = next(d for d in gap.details if d.skill_id == "skill_python_advanced")
    assert py_adv.status == "partial"
    assert py_adv.is_partial_match is True
    assert py_adv.match_tier == "partial_match"
    assert "Python (advanced)" in gap.partial_skills
    assert "Python (advanced)" in gap.missing_skills


# ── Constrained Resource Ranker (ADR-0003) ───────────────────────────────────

def test_resource_ranker_prefers_primary_over_remedial_and_is_closed_set():
    catalog = [
        {"resource_id": "r_rem", "skill_id": "s1", "title": "Python Refresher Crash Course", "url": "https://example.com/rem", "type": "course", "is_remedial": True},
        {"resource_id": "r_proj", "skill_id": "s1", "title": "Project: Build a CLI Tool", "url": "https://example.com/proj", "type": "project", "is_remedial": False},
        {"resource_id": "r_main", "skill_id": "s1", "title": "Python Official Guide", "url": "https://example.com/main", "type": "course", "is_remedial": False},
    ]
    ranked_primary = rank_resources_for_skill(catalog, "Python", prefer_remedial=False)
    assert ranked_primary[0]["resource_id"] == "r_main"
    assert {r["url"] for r in ranked_primary} == {r["url"] for r in catalog}

    ranked_remedial = rank_resources_for_skill(catalog, "Python", prefer_remedial=True)
    assert ranked_remedial[0]["resource_id"] == "r_rem"
    assert score_resource(catalog[0], "Python", prefer_remedial=True) > score_resource(catalog[0], "Python", prefer_remedial=False)
    assert rank_resources_for_skill([], "Python") == []


def test_path_generator_only_uses_verified_catalog_urls():
    roles = db.list_documents("roles")
    verified_urls = {r["url"] for r in db.list_documents("resources")}
    for role in roles:
        gap = run_gap_analysis([], role["role_id"])
        steps = generate_learning_path(
            missing_skill_ids=gap.missing_skills,
            current_skill_ids=[],
            gap_scores={d.name: d.similarity_score for d in gap.details},
        )
        assert steps
        for step in steps:
            assert step.resource.url in verified_urls
            assert step.resource.resource_status == "verified"


# ── Issue #7, #10, #11 Regression Tests ──────────────────────────────────────

def test_path_generator_marks_missing_resource_unavailable_no_fake_url():
    with patch("app.services.path_generator.rank_resources_for_skill", return_value=[]):
        steps = generate_learning_path(
            missing_skill_ids=["REST APIs"],
            current_skill_ids=[],
        )
    assert steps
    for step in steps:
        assert step.resource.resource_status == "unavailable"
        assert step.resource.url is None


def test_goal_parser_escalates_uncertain_parse_to_llm():
    import asyncio
    from unittest.mock import AsyncMock
    from app.models.schemas import GoalParseResponse
    from app.services.goal_parser import parse_goal

    low_conf = GoalParseResponse(
        target_role="Backend Developer",
        target_role_id="role_backend_developer",
        target_skills=["Python (advanced)"],
        parsed_intent="Extracted career objective: Backend Developer (low confidence, cosine: 0.12)",
        confidence=0.12,
        is_ambiguous=False,
    )
    llm_res = GoalParseResponse(
        target_role="AI Engineer",
        target_role_id="role_ai_engineer",
        target_skills=["LLM Applications & RAG Systems"],
        parsed_intent="Gemini Flash: AI focus",
        model_used="Gemini Flash",
    )

    with patch("app.services.goal_parser._semantic_embed_parse", return_value=low_conf), \
         patch("app.services.goal_parser._try_gemini", new=AsyncMock(return_value=llm_res)) as mock_gem:
        result = asyncio.run(parse_goal("something super vague"))

    mock_gem.assert_called_once()
    assert result.target_role_id == "role_ai_engineer"
    assert result.model_used == "Gemini Flash"


def test_llm_goal_validation_rejects_hallucinated_role():
    from app.services.goal_parser import _validate_llm_goal_output

    roles = db.list_documents("roles")
    skills = db.list_documents("skills")
    bad_json = '{"target_role": "Quantum Wizard", "intent_summary": "Not a real role"}'
    assert _validate_llm_goal_output(bad_json, roles, skills, "Gemini Flash") is None
    assert _validate_llm_goal_output("not json at all", roles, skills, "Gemini Flash") is None


def test_xai_validation_rejects_hallucinated_prerequisites():
    from app.services.xai import _validate_and_parse_xai_output

    valid_json = (
        '{"explanation": "REST APIs build directly on Python (advanced) to unlock Authentication & JWT in backend services.",'
        ' "referenced_prerequisites": ["Python (advanced)"],'
        ' "referenced_downstream": ["Authentication & JWT"]}'
    )
    assert _validate_and_parse_xai_output(
        valid_json,
        allowed_prereqs=["Python (advanced)"],
        allowed_downstream=["Authentication & JWT"],
    ) is not None

    hallucinated_json = (
        '{"explanation": "REST APIs require Quantum Computing before unlocking Authentication & JWT.",'
        ' "referenced_prerequisites": ["Quantum Computing"],'
        ' "referenced_downstream": ["Authentication & JWT"]}'
    )
    assert _validate_and_parse_xai_output(
        hallucinated_json,
        allowed_prereqs=["Python (advanced)"],
        allowed_downstream=["Authentication & JWT"],
    ) is None

    assert _validate_and_parse_xai_output(
        "Plain ungrounded prose that is definitely longer than twenty characters.",
        allowed_prereqs=["Python (advanced)"],
        allowed_downstream=["Authentication & JWT"],
    ) is None

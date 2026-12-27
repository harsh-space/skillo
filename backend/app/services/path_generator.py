import logging
import networkx as nx
from typing import List, Dict, Any, Set, Optional, Literal
from app.services.db import db
from app.models.schemas import RoadmapStep, ResourceInfo
from app.services.resource_ranker import rank_resources_for_skill, estimate_resource_difficulty

logger = logging.getLogger(__name__)


def build_prerequisite_graph() -> nx.DiGraph:
    """Builds a Directed Acyclic Graph (DAG) from prerequisite edges."""
    g = nx.DiGraph()

    skills = db.list_documents("skills")
    for s in skills:
        g.add_node(s["skill_id"], name=s["name"], description=s.get("description", ""))

    prereqs = db.list_documents("prerequisites")
    for p in prereqs:
        from_id = p.get("from_skill_id")
        to_id = p.get("to_skill_id")
        if from_id and to_id:
            g.add_edge(from_id, to_id)

    return g


def _compute_difficulty_stage(
    skill_id: str,
    subgraph: nx.DiGraph,
    primary_res: Optional[Dict[str, Any]],
) -> Literal["foundations", "core", "advanced"]:
    """
    Deterministically assign a roadmap difficulty stage using prerequisite
    depth and explicit resource difficulty metadata.
    """
    depth = 0
    if skill_id in subgraph:
        ancestors = nx.ancestors(subgraph, skill_id)
        depth = len(ancestors)

    res_diff = estimate_resource_difficulty(primary_res) if primary_res else 0.50

    if depth == 0 and res_diff <= 0.50:
        return "foundations"
    if res_diff >= 0.75 or depth >= 4:
        return "advanced"
    return "core"


def _default_hours_for_stage(stage: str, res_type: str) -> float:
    if res_type == "project":
        return 8.0
    if res_type == "assessment":
        return 2.0
    if stage == "foundations":
        return 5.0
    if stage == "advanced":
        return 10.0
    return 6.0


def generate_learning_path(
    missing_skill_ids: List[str],
    current_skill_ids: List[str],
    gap_scores: Optional[Dict[str, float]] = None,
    preferred_type: str = "course",
) -> List[RoadmapStep]:
    """
    Generates a topologically sorted learning path respecting prerequisites.
    Includes prerequisite closure, dense multi-factor resource ranking (ADR-0003),
    difficulty stages, and estimated hours.
    """
    if gap_scores is None:
        gap_scores = {}

    g = build_prerequisite_graph()
    all_skills = db.list_documents("skills")
    all_resources = db.list_documents("resources")

    skill_map = {s["skill_id"]: s for s in all_skills}
    name_to_id = {s["name"].lower(): s["skill_id"] for s in all_skills}

    target_ids: Set[str] = set()
    for item in missing_skill_ids:
        if item in skill_map:
            target_ids.add(item)
        elif item.lower() in name_to_id:
            target_ids.add(name_to_id[item.lower()])

    mastered_ids: Set[str] = set()
    for item in current_skill_ids:
        if item in skill_map:
            mastered_ids.add(item)
        elif item.lower() in name_to_id:
            mastered_ids.add(name_to_id[item.lower()])

    # Prerequisite closure (upstream dependencies not already mastered)
    required_closure: Set[str] = set(target_ids)
    for s_id in list(target_ids):
        if s_id in g:
            for anc in nx.ancestors(g, s_id):
                if anc not in mastered_ids:
                    required_closure.add(anc)

    subgraph = g.subgraph(required_closure)

    try:
        ordered_skill_ids = list(nx.topological_sort(subgraph))
    except nx.NetworkXUnfeasible as exc:
        logger.error("[PathGenerator] CYCLE DETECTED in prerequisite DAG subgraph: %s", exc)
        raise

    resources_by_skill: Dict[str, List[Dict[str, Any]]] = {}
    for r in all_resources:
        s_id = r.get("skill_id")
        resources_by_skill.setdefault(s_id, []).append(r)

    roadmap_steps: List[RoadmapStep] = []
    step_num = 1

    for s_id in ordered_skill_ids:
        s_data = skill_map.get(s_id, {"name": s_id})
        s_name = s_data.get("name", s_id)

        direct_prereqs = []
        if s_id in g:
            for pred in g.predecessors(s_id):
                direct_prereqs.append(skill_map.get(pred, {}).get("name", pred))

        # Dense multi-factor ranking strictly over verified catalog entries (ADR-0003)
        res_list = resources_by_skill.get(s_id, [])
        step_gap_score = gap_scores.get(s_name, gap_scores.get(s_id, 0.0))
        ranked_res = rank_resources_for_skill(
            res_list,
            skill_name=s_name,
            skill_desc=s_data.get("description", ""),
            gap_score=step_gap_score,
            prefer_remedial=False,
            preferred_type=preferred_type,
            use_dense=True,
        )
        primary_res = ranked_res[0] if ranked_res else None
        stage = _compute_difficulty_stage(s_id, subgraph, primary_res)

        if primary_res and primary_res.get("url"):
            res_type = primary_res.get("type", "course")
            est_hours = float(primary_res.get("estimated_hours") or _default_hours_for_stage(stage, res_type))
            res_info = ResourceInfo(
                resource_id=primary_res["resource_id"],
                title=primary_res["title"],
                url=primary_res["url"],
                type=res_type,
                is_remedial=primary_res.get("is_remedial", False),
                resource_status="verified",
                difficulty=primary_res.get("difficulty"),
                estimated_hours=est_hours,
            )
        else:
            logger.warning(
                "[PathGenerator] No verified catalog resource for skill_id=%s (%s); "
                "flagging resource_status=unavailable.",
                s_id,
                s_name,
            )
            est_hours = _default_hours_for_stage(stage, "course")
            res_info = ResourceInfo(
                resource_id=f"res_{s_id}_unavailable",
                title=f"Verified resource pending for {s_name}",
                url=None,
                type="course",
                is_remedial=False,
                resource_status="unavailable",
                estimated_hours=est_hours,
            )

        roadmap_steps.append(
            RoadmapStep(
                step_id=f"step_{step_num}_{s_id}",
                step=step_num,
                skill_id=s_id,
                skill_name=s_name,
                resource=res_info,
                type=res_info.type,
                status="not_started" if step_num > 1 else "in_progress",
                explanation="",
                is_remedial=False,
                prerequisites=direct_prereqs,
                gap_score=step_gap_score,
                difficulty_stage=stage,
                estimated_hours=est_hours,
            )
        )
        step_num += 1

    return roadmap_steps

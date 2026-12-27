from typing import List, Dict, Any, Optional
import re
import numpy as np
from app.services.db import db
from app.models.schemas import GapSummary, GapSkillDetail
from app.services.embedding_service import encode_texts, get_cached_embeddings, cosine_similarity

SIMILARITY_THRESHOLD = 0.60
TFIDF_PARTIAL_THRESHOLD = 0.40
DENSE_MATCH_THRESHOLD = 0.78
DENSE_PARTIAL_THRESHOLD = 0.48

# Tier 1 domain synonym / shorthand alias map (ADR-0002)
_SKILL_ALIASES: Dict[str, str] = {
    "k8s": "kubernetes & orchestration",
    "kubernetes": "kubernetes & orchestration",
    "docker": "docker & containers",
    "containers": "docker & containers",
    "containerization": "docker & containers",
    "postgres": "postgresql",
    "psql": "postgresql",
    "sql": "sql & relational databases",
    "relational databases": "sql & relational databases",
    "mongo": "mongodb & nosql",
    "mongodb": "mongodb & nosql",
    "nosql": "mongodb & nosql",
    "js": "javascript",
    "es6": "javascript",
    "ts": "typescript",
    "py": "python (basic)",
    "python": "python (basic)",
    "git": "git & github",
    "github": "git & github",
    "cicd": "ci/cd pipelines",
    "ci/cd": "ci/cd pipelines",
    "linux": "linux & bash scripting",
    "bash": "linux & bash scripting",
    "shell": "linux & bash scripting",
    "redis": "redis & caching",
    "aws": "cloud basics (aws / gcp)",
    "gcp": "cloud basics (aws / gcp)",
    "cloud": "cloud basics (aws / gcp)",
    "jwt": "authentication & jwt",
    "oauth": "authentication & jwt",
    "auth": "authentication & jwt",
    "authentication": "authentication & jwt",
    "pandas": "data analysis & pandas",
    "ml": "machine learning fundamentals",
    "machine learning": "machine learning fundamentals",
    "pytorch": "deep learning & pytorch",
    "tensorflow": "deep learning & pytorch",
    "deep learning": "deep learning & pytorch",
    "rag": "llm applications & rag systems",
    "llm": "llm applications & rag systems",
    "llms": "llm applications & rag systems",
    "langchain": "llm applications & rag systems",
    "vector db": "vector databases & embeddings",
    "vector database": "vector databases & embeddings",
    "vector databases": "vector databases & embeddings",
    "rest": "rest apis",
    "rest api": "rest apis",
    "restful api": "rest apis",
    "nextjs": "next.js",
    "nodejs": "node.js",
    "node": "node.js",
    "orm": "orms & query builders",
    "sqlalchemy": "orms & query builders",
    "prisma": "orms & query builders",
    "owasp": "web security & owasp",
    "dsa": "data structures & algorithms",
    "testing": "unit & integration testing",
    "pytest": "unit & integration testing",
    "jest": "unit & integration testing",
    "monitoring": "monitoring & observability",
    "prometheus": "monitoring & observability",
    "grafana": "monitoring & observability",
}


def _normalize_skill(text: str) -> str:
    """Lowercase, trim, and normalize whitespace/punctuation for Tier-1 matching."""
    cleaned = re.sub(r"\s+", " ", text.lower().strip())
    return cleaned


# Explicit competency-transfer map for PARTIAL_MATCH relationships (ADR-0002).
# Semantic similarity alone does not capture asymmetric transfer (e.g., Kubernetes
# implies familiarity with Docker, FastAPI implies familiarity with REST APIs).
_RELATED_PARTIAL_SKILLS: Dict[str, List[str]] = {
    "sql & relational databases": ["postgresql", "mysql", "sqlite", "postgres", "mariadb"],
    "rest apis": ["fastapi", "django", "flask", "express", "express.js", "spring boot", "graphql"],
    "docker & containers": ["kubernetes", "k8s", "podman", "helm", "openshift", "container orchestration"],
    "react": ["javascript", "js", "next.js", "nextjs", "vue", "angular", "preact"],
    "typescript": ["javascript", "js", "es6"],
    "next.js": ["react", "javascript", "node.js"],
    "llm applications & rag systems": ["deep learning", "deep learning & pytorch", "pytorch", "tensorflow", "nlp", "transformers", "natural language processing"],
    "deep learning & pytorch": ["machine learning", "ml", "numpy", "scikit-learn", "tensorflow", "keras"],
    "kubernetes & orchestration": ["docker", "containers", "terraform", "helm"],
    "ci/cd pipelines": ["github actions", "jenkins", "gitlab ci", "docker", "automation"],
    "git & github": ["ci/cd pipelines", "gitlab", "bitbucket"],
    "cloud basics (aws / gcp)": ["azure", "heroku", "vercel", "digitalocean", "terraform"],
    "web security & owasp": ["authentication", "jwt", "oauth", "https", "csrf"],
    "vector databases & embeddings": ["pinecone", "qdrant", "chromadb", "faiss", "weaviate", "nlp"],
    "machine learning fundamentals": ["pandas", "numpy", "statistics", "python (basic)", "data science"],
}


def _tier_related_partial_match(learner_skill: str, req_name: str) -> bool:
    """Return True if learner_skill is a curated partial/adjacent competency for req_name."""
    ls = _normalize_skill(learner_skill)
    rn = _normalize_skill(req_name)
    related_list = _RELATED_PARTIAL_SKILLS.get(rn, [])
    return ls in related_list


def _tier1_exact_or_alias_match(learner_skill: str, req_name: str, req_id: str) -> bool:
    """Return True if learner_skill matches req_name via exact string or domain alias."""
    ls = _normalize_skill(learner_skill)
    rn = _normalize_skill(req_name)
    if ls == rn or ls == _normalize_skill(req_id):
        return True
    alias_target = _SKILL_ALIASES.get(ls)
    if alias_target and alias_target == rn:
        return True
    return False

# Lightweight Semantic Vectorizer (under 30MB RAM footprint)
_vectorizer: Any = None
_all_corpus_texts: List[str] = []


def _get_vectorizer() -> Any:
    global _vectorizer
    if _vectorizer is None:
        try:
            from sklearn.feature_extraction.text import TfidfVectorizer
            # Character n-gram + word analyzer handles typos, subwords, and abbreviations flawlessly
            _vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True)
            # Fit on initial taxonomy corpus
            skills = db.list_documents("skills")
            roles = db.list_documents("roles")
            corpus = [f"{s.get('name', '')} {s.get('description', '')}" for s in skills]
            corpus.extend([f"{r.get('name', '')} {r.get('description', '')}" for r in roles])
            if corpus:
                _vectorizer.fit(corpus)
        except Exception as e:
            print(f"[GapAnalysis Warning] Could not initialize TfidfVectorizer: {e}")
            _vectorizer = "fallback"
    return _vectorizer


def get_embedding_model() -> Any:
    """Returns vectorizer for semantic matching."""
    return _get_vectorizer()


def _compute_cosine_similarity(vec_a: Any, vec_b: Any) -> float:
    if vec_a is None or vec_b is None:
        return 0.0
    try:
        if hasattr(vec_a, "toarray"):
            arr_a = vec_a.toarray().flatten()
        else:
            arr_a = np.asarray(vec_a, dtype=np.float32).flatten()
            
        if hasattr(vec_b, "toarray"):
            arr_b = vec_b.toarray().flatten()
        else:
            arr_b = np.asarray(vec_b, dtype=np.float32).flatten()

        norm_a = float(np.linalg.norm(arr_a))
        norm_b = float(np.linalg.norm(arr_b))
        if norm_a == 0.0 or norm_b == 0.0:
            return 0.0
        return float(np.dot(arr_a, arr_b) / (norm_a * norm_b))
    except Exception:
        return 0.0


def _fallback_similarity(text_a: str, text_b: str) -> float:
    """Token-level Jaccard & substring similarity fallback"""
    a_low = text_a.lower().strip()
    b_low = text_b.lower().strip()
    if a_low == b_low:
        return 1.0
    if a_low in b_low or b_low in a_low:
        return 0.85
    words_a = set(a_low.replace("(", " ").replace(")", " ").split())
    words_b = set(b_low.replace("(", " ").replace(")", " ").split())
    if not words_a or not words_b:
        return 0.0
    intersection = words_a.intersection(words_b)
    return len(intersection) / len(words_a.union(words_b))


def get_skill_embedding(skill_name: str, skill_desc: str = "") -> Optional[Any]:
    text = f"{skill_name}: {skill_desc}" if skill_desc else skill_name
    vec_engine = _get_vectorizer()
    if vec_engine != "fallback" and hasattr(vec_engine, "transform"):
        try:
            return vec_engine.transform([text])
        except Exception:
            pass
    return None


def run_gap_analysis(
    current_skills: List[str],
    target_role_id: str,
    threshold: float = SIMILARITY_THRESHOLD
) -> GapSummary:
    """
    Compares learner's current skills against target role required skills using
    the v2 3-tier hybrid matching pipeline (ADR-0002):
      Tier 1: Exact normalized match / curated domain alias dictionary
      Tier 2: Dense MiniLM cosine similarity (>= DENSE_MATCH_THRESHOLD)
      Tier 3: Calibrated partial-match band ([DENSE_PARTIAL_THRESHOLD, DENSE_MATCH_THRESHOLD))
    Falls back to character n-gram TF-IDF when dense embeddings are unavailable.
    """
    role = db.get_document("roles", target_role_id)
    if not role:
        roles = db.list_documents("roles")
        role = next((r for r in roles if str(r.get("name", "")).lower() == target_role_id.lower()), roles[0] if roles else None)

    if not role:
        return GapSummary(missing_skills=[], matched_skills=[], details=[])

    all_skills = db.list_documents("skills")
    skill_by_id = {str(s.get("skill_id")): s for s in all_skills}
    skill_by_name = {str(s.get("name", "")).lower(): s for s in all_skills}

    required_skill_ids = role.get("required_skills", [])

    # Build cached dense embeddings for required skills & current skills
    req_ids_str = [str(rid) for rid in required_skill_ids]
    req_texts = [
        f"{skill_by_id.get(rid, {}).get('name', rid)}: {skill_by_id.get(rid, {}).get('description', '')}"
        for rid in req_ids_str
    ]
    req_dense_embs = get_cached_embeddings(f"role_skills_{role.get('role_id', target_role_id)}", req_ids_str, req_texts)

    curr_texts = [
        f"{skill_by_name[cs.lower()]['name']}: {skill_by_name[cs.lower()].get('description', '')}"
        if cs.lower() in skill_by_name else cs
        for cs in current_skills
    ]
    curr_dense_embs = encode_texts(curr_texts) if (req_dense_embs is not None and current_skills) else None
    use_dense = req_dense_embs is not None and curr_dense_embs is not None

    # Prepare TF-IDF fallback only if dense embeddings are unavailable
    model = None
    has_encoder = False
    current_embeddings = []
    if not use_dense:
        model = get_embedding_model()
        has_encoder = model != "fallback" and (hasattr(model, "encode") or hasattr(model, "transform"))
        if has_encoder and current_skills:
            for cs in current_skills:
                s_obj = skill_by_name.get(cs.lower())
                desc = s_obj.get("description", "") if s_obj else ""
                emb = get_skill_embedding(cs, desc)
                if emb is not None:
                    current_embeddings.append((cs, emb))

    matched_skills: List[str] = []
    partial_skills: List[str] = []
    missing_skills: List[str] = []
    details: List[GapSkillDetail] = []

    for idx, req_id in enumerate(req_ids_str):
        req_obj = skill_by_id.get(req_id, {"name": req_id, "description": ""})
        req_name = str(req_obj.get("name", req_id))
        req_desc = str(req_obj.get("description", ""))

        best_sim = 0.0
        best_match_skill: Optional[str] = None
        match_tier = "gap"
        is_matched = False
        is_partial = False

        if current_skills:
            # Tier 1: Exact normalized / domain alias match
            tier1_hit = next(
                (cs for cs in current_skills if _tier1_exact_or_alias_match(cs, req_name, req_id)),
                None,
            )
            if tier1_hit is not None:
                best_sim = 1.0
                best_match_skill = tier1_hit
                match_tier = "exact_or_alias"
                is_matched = True
            else:
                # Tier 1.5: Explicit curated competency-transfer partial match
                related_hit = next(
                    (cs for cs in current_skills if _tier_related_partial_match(cs, req_name)),
                    None,
                )
                if related_hit is not None:
                    best_sim = 0.62
                    best_match_skill = related_hit
                    match_tier = "related_skill"
                    is_partial = True
                elif use_dense:
                    # Tier 2 & 3: Dense MiniLM cosine similarity
                    req_vec = req_dense_embs[idx]
                    sims = np.clip(curr_dense_embs @ req_vec, 0.0, 1.0)
                    best_c_idx = int(np.argmax(sims))
                    best_sim = float(sims[best_c_idx])
                    best_match_skill = current_skills[best_c_idx]
                    if best_sim >= DENSE_MATCH_THRESHOLD:
                        match_tier = "dense_semantic"
                        is_matched = True
                    elif best_sim >= DENSE_PARTIAL_THRESHOLD:
                        match_tier = "partial_match"
                        is_partial = True
                elif has_encoder and current_embeddings:
                    req_emb = get_skill_embedding(req_name, req_desc)
                    if req_emb is not None:
                        for cs_name, cs_emb in current_embeddings:
                            sim = _compute_cosine_similarity(req_emb, cs_emb)
                            if sim > best_sim:
                                best_sim = sim
                                best_match_skill = cs_name
                    if best_sim >= threshold:
                        is_matched = True
                        match_tier = "tfidf"
                    elif best_sim >= TFIDF_PARTIAL_THRESHOLD:
                        is_partial = True
                        match_tier = "partial_match"
                    else:
                        match_tier = "gap"
                else:
                    for cs_name in current_skills:
                        sim = _fallback_similarity(req_name, cs_name)
                        if sim > best_sim:
                            best_sim = sim
                            best_match_skill = cs_name
                    if best_sim >= threshold:
                        is_matched = True
                        match_tier = "fallback"
                    elif best_sim >= TFIDF_PARTIAL_THRESHOLD:
                        is_partial = True
                        match_tier = "partial_match"
                    else:
                        match_tier = "gap"

        if is_matched:
            status = "matched"
            matched_skills.append(req_name)
        elif is_partial:
            status = "partial"
            partial_skills.append(req_name)
            missing_skills.append(req_name)
        else:
            status = "missing"
            missing_skills.append(req_name)

        details.append(GapSkillDetail(
            skill_id=req_id,
            name=req_name,
            similarity_score=round(float(best_sim), 3),
            status=status,
            closest_matched_skill=best_match_skill if best_sim > 0.3 else None,
            match_tier=match_tier,
            is_partial_match=is_partial,
        ))

    return GapSummary(
        missing_skills=missing_skills,
        matched_skills=matched_skills,
        partial_skills=partial_skills,
        details=details
    )

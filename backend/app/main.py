import os
import sys

# Ensure backend directory is in sys.path so 'app' can be imported anywhere
_backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _backend_dir not in sys.path:
    sys.path.insert(0, _backend_dir)

from dotenv import load_dotenv

# Load .env from repo root (two levels up from backend/app/)
_env_path = os.path.join(os.path.dirname(__file__), "..", "..", ".env")
load_dotenv(dotenv_path=_env_path, override=False)

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import goal, recommend, feedback, explain, taxonomy
from app.services.db import db
from app.services.embedding_service import get_embedding_diagnostics
from app.services.gap_analysis import get_embedding_model
from app.version import APP_VERSION


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: ensure read-only taxonomy is loaded and warm up vectorizer
    try:
        db.load()
        get_embedding_model()
    except Exception as exc:
        print(f"[Startup Warning] Warm-up note: {exc}")
    yield


app = FastAPI(
    title="Skillo AI — Stateless Learning Path Recommender API",
    description="Stateless AI, semantic matching, and DAG roadmap engine for Skillo AI v3. Roadmaps persist locally in the user's browser.",
    version=APP_VERSION,
    lifespan=lifespan,
)

# CORS configuration for cross-domain frontend (Vercel & local dev).
# Stateless API requires no cookies or credentialed requests.
_raw_origins = os.getenv(
    "ALLOWED_ORIGINS",
    "http://localhost:3000,http://127.0.0.1:3000,https://skillo-ai.vercel.app,https://skillo-frontend-amber.vercel.app",
)
ALLOWED_ORIGINS = [origin.strip() for origin in _raw_origins.split(",") if origin.strip()]

VERCEL_ORIGIN_REGEX = (
    r"^https?://(localhost|127\.0\.0\.1|skillo[a-z0-9-]*"
    r"(-contactharrsh-8109s-projects)?\.vercel\.app|skillo(-[a-z0-9-]+)?\.vercel\.app|skillo\.ai)(:\d+)?$"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_origin_regex=VERCEL_ORIGIN_REGEX,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS", "HEAD"],
    allow_headers=["Content-Type", "Accept"],
)

API_PREFIX = "/api/v1"
app.include_router(goal.router, prefix=API_PREFIX)
app.include_router(recommend.router, prefix=API_PREFIX)
app.include_router(feedback.router, prefix=API_PREFIX)
app.include_router(explain.router, prefix=API_PREFIX)
app.include_router(taxonomy.router, prefix=API_PREFIX)


@app.get("/")
@app.get("/api/v1")
def root():
    return {
        "status": "online",
        "version": APP_VERSION,
        "mode": "stateless",
        "service": "Skillo AI — Intelligent Learning Path Recommender",
        "docs": "/docs",
        "api_v1": "/api/v1",
    }


@app.api_route("/health", methods=["GET", "HEAD"])
@app.api_route("/api/v1/health", methods=["GET", "HEAD"])
def health_check():
    taxonomy_ready = db.is_loaded
    counts = db.counts()
    emb_diag = get_embedding_diagnostics()
    overall = (
        "unhealthy"
        if not taxonomy_ready
        else ("healthy" if emb_diag["dense_embeddings_active"] else "degraded")
    )
    return {
        "status": overall,
        "version": APP_VERSION,
        "taxonomy_loaded": taxonomy_ready,
        "taxonomy_counts": counts,
        "embedding_backend": emb_diag["backend"],
        "dense_embeddings_active": emb_diag["dense_embeddings_active"],
        "fallback_active": emb_diag["fallback_active"],
        "load_duration_ms": emb_diag["load_duration_ms"],
        "fallback_reason": emb_diag["fallback_reason"],
    }

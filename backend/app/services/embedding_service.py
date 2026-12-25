"""
Skillo AI v2 — Compact Dense Embedding Service (ADR-0001)
=========================================================

Provides cached local Sentence Transformer embeddings (`all-MiniLM-L6-v2`)
for goal intent classification, hybrid skill gap analysis, and constrained
resource ranking. Gracefully reports unavailable when sentence-transformers
cannot be loaded so callers can fall back to TF-IDF.
"""

import logging
import os
import threading
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

logger = logging.getLogger(__name__)

MODEL_NAME = os.getenv("SKILLO_EMBEDDING_MODEL", "all-MiniLM-L6-v2")

_lock = threading.Lock()
_model: Any = None
_load_attempted = False
_backend_name = "unavailable"

# Simple in-memory vector cache keyed by (namespace, signature)
_vector_cache: Dict[str, Tuple[str, List[str], np.ndarray]] = {}


def get_dense_model() -> Any:
    """Lazily load `all-MiniLM-L6-v2` (prefers offline local cache first)."""
    global _model, _load_attempted, _backend_name
    if _load_attempted:
        return _model

    with _lock:
        if _load_attempted:
            return _model
        _load_attempted = True

        if os.getenv("SKILLO_DISABLE_DENSE_EMBEDDINGS", "0") == "1":
            logger.info("[EmbeddingService] Dense embeddings disabled via env flag.")
            _model = None
            _backend_name = "disabled"
            return None

        try:
            from sentence_transformers import SentenceTransformer

            # Try local cache first for fast, zero-network startup
            try:
                _model = SentenceTransformer(MODEL_NAME, local_files_only=True)
                _backend_name = f"sentence-transformers:{MODEL_NAME}"
                logger.info("[EmbeddingService] Loaded %s from local cache.", MODEL_NAME)
            except Exception:
                # Only allow online download if offline flags aren't forced
                if os.getenv("HF_HUB_OFFLINE") == "1" or os.getenv("TRANSFORMERS_OFFLINE") == "1":
                    raise
                _model = SentenceTransformer(MODEL_NAME)
                _backend_name = f"sentence-transformers:{MODEL_NAME}"
                logger.info("[EmbeddingService] Loaded %s.", MODEL_NAME)
        except Exception as exc:
            logger.warning(
                "[EmbeddingService] Could not load %s (%s). Falling back to TF-IDF.",
                MODEL_NAME,
                exc,
            )
            _model = None
            _backend_name = "fallback_tfidf"

    return _model


def get_embedding_backend() -> str:
    """Return active embedding backend identifier."""
    get_dense_model()
    return _backend_name


def encode_texts(texts: List[str]) -> Optional[np.ndarray]:
    """Encode texts into L2-normalized float32 embeddings, or None if unavailable."""
    model = get_dense_model()
    if model is None or not texts:
        return None
    try:
        vecs = model.encode(texts, normalize_embeddings=True)
        return np.asarray(vecs, dtype=np.float32)
    except Exception as exc:
        logger.warning("[EmbeddingService] Encoding failed: %s", exc)
        return None


def encode_text(text: str) -> Optional[np.ndarray]:
    """Encode a single text into an L2-normalized 1D float32 embedding."""
    vecs = encode_texts([text])
    if vecs is None or len(vecs) == 0:
        return None
    return vecs[0]


def get_cached_embeddings(
    namespace: str,
    keys: List[str],
    texts: List[str],
) -> Optional[np.ndarray]:
    """Return cached embeddings matching exact (keys, texts) signature."""
    if not keys or len(keys) != len(texts):
        return None
    signature = str(hash(tuple(zip(keys, texts))))
    cached = _vector_cache.get(namespace)
    if cached and cached[0] == signature:
        return cached[2]

    vecs = encode_texts(texts)
    if vecs is None:
        return None
    _vector_cache[namespace] = (signature, list(keys), vecs)
    return vecs


def cosine_similarity(vec_a: Any, vec_b: Any) -> float:
    """Compute cosine similarity strictly clamped to [0.0, 1.0]."""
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
        sim = float(np.dot(arr_a, arr_b) / (norm_a * norm_b))
        return max(0.0, min(1.0, sim))
    except Exception:
        return 0.0

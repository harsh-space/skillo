"""
Skillo AI v2 — Compact Dense Embedding Service (ADR-0001)
=========================================================

Provides cached local `all-MiniLM-L6-v2` embeddings with a low-memory priority order:
  1. Primary: `fastembed` (ONNX Runtime, zero PyTorch — fits 512 MB free tiers like Render)
  2. Secondary: `sentence-transformers` (PyTorch fallback when installed locally)
  3. Final fallback: returns None so callers seamlessly fall back to TF-IDF
"""

import logging
import os
import threading
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

logger = logging.getLogger(__name__)

FASTEMBED_MODEL = os.getenv(
    "SKILLO_EMBEDDING_MODEL",
    "sentence-transformers/all-MiniLM-L6-v2",
)
ST_MODEL = os.getenv("SKILLO_ST_MODEL", "all-MiniLM-L6-v2")

_lock = threading.Lock()
_model: Any = None
_model_kind: Optional[str] = None  # "fastembed" | "sentence_transformers" | None
_load_attempted = False
_backend_name = "unavailable"

# Simple in-memory vector cache keyed by namespace -> (signature, keys, matrix)
_vector_cache: Dict[str, Tuple[str, List[str], np.ndarray]] = {}


def _l2_normalize(matrix: np.ndarray) -> np.ndarray:
    """L2-normalize rows of a 2D float32 array safely."""
    arr = np.asarray(matrix, dtype=np.float32)
    if arr.ndim == 1:
        arr = arr.reshape(1, -1)
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    norms = np.where(norms == 0.0, 1.0, norms)
    return arr / norms


def get_dense_model() -> Any:
    """Lazily load ONNX `fastembed` first, then `sentence-transformers` if present."""
    global _model, _model_kind, _load_attempted, _backend_name
    if _load_attempted:
        return _model

    with _lock:
        if _load_attempted:
            return _model
        _load_attempted = True

        if os.getenv("SKILLO_DISABLE_DENSE_EMBEDDINGS", "0") == "1":
            logger.info("[EmbeddingService] Dense embeddings disabled via env flag.")
            _model = None
            _model_kind = None
            _backend_name = "disabled"
            return None

        # 1. Primary: fastembed (ONNX Runtime, zero PyTorch)
        try:
            from fastembed import TextEmbedding

            cache_dir = os.getenv("FASTEMBED_CACHE_PATH")
            kwargs: Dict[str, Any] = {"model_name": FASTEMBED_MODEL}
            if cache_dir:
                kwargs["cache_dir"] = cache_dir
            _model = TextEmbedding(**kwargs)
            _model_kind = "fastembed"
            _backend_name = f"fastembed:{FASTEMBED_MODEL}"
            logger.info("[EmbeddingService] Loaded %s via fastembed (ONNX).", FASTEMBED_MODEL)
            return _model
        except Exception as exc:
            logger.info("[EmbeddingService] fastembed unavailable (%s); trying sentence-transformers.", exc)

        # 2. Secondary: sentence-transformers (PyTorch, local cache preferred)
        try:
            from sentence_transformers import SentenceTransformer

            try:
                _model = SentenceTransformer(ST_MODEL, local_files_only=True)
                _model_kind = "sentence_transformers"
                _backend_name = f"sentence-transformers:{ST_MODEL}"
                logger.info("[EmbeddingService] Loaded %s from local cache.", ST_MODEL)
            except Exception:
                if os.getenv("HF_HUB_OFFLINE") == "1" or os.getenv("TRANSFORMERS_OFFLINE") == "1":
                    raise
                _model = SentenceTransformer(ST_MODEL)
                _model_kind = "sentence_transformers"
                _backend_name = f"sentence-transformers:{ST_MODEL}"
                logger.info("[EmbeddingService] Loaded %s.", ST_MODEL)
            return _model
        except Exception as exc:
            logger.warning(
                "[EmbeddingService] Could not load dense model (%s). Falling back to TF-IDF.",
                exc,
            )
            _model = None
            _model_kind = None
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
        if _model_kind == "fastembed":
            vecs = list(model.embed(texts))
            return _l2_normalize(np.asarray(vecs, dtype=np.float32))
        vecs = model.encode(texts, normalize_embeddings=True)
        return _l2_normalize(np.asarray(vecs, dtype=np.float32))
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

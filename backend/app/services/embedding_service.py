"""
Skillo AI v3 — Compact Dense Embedding Service (ADR-0001)
=========================================================

Provides cached local `all-MiniLM-L6-v2` embeddings with a low-memory priority order:
  1. Primary: `fastembed` (ONNX Runtime, zero PyTorch — matches Dockerfile / 512 MB hosts)
  2. Secondary: `sentence-transformers` (PyTorch fallback when installed locally)
  3. Final fallback: returns None so callers fall back to TF-IDF (`fallback_tfidf`)

Notes:
  - Model initialization is cached once per process; call `reset_model_state()` to
    retry after a transient failure, or restart the process.
  - Vector cache keys use deterministic SHA-256 digests.
"""

import hashlib
import logging
import os
import threading
import time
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
_load_duration_ms: Optional[float] = None
_fallback_reason: Optional[str] = None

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
    global _model, _model_kind, _load_attempted, _backend_name, _load_duration_ms, _fallback_reason
    if _load_attempted:
        return _model

    with _lock:
        if _load_attempted:
            return _model
        _load_attempted = True
        t0 = time.perf_counter()

        if os.getenv("SKILLO_DISABLE_DENSE_EMBEDDINGS", "0") == "1":
            logger.info("[EmbeddingService] Dense embeddings disabled via env flag.")
            _model = None
            _model_kind = None
            _backend_name = "disabled"
            _fallback_reason = "disabled_via_env"
            _load_duration_ms = round((time.perf_counter() - t0) * 1000, 2)
            return None

        # 1. Primary: fastembed (ONNX Runtime, zero PyTorch — matches Dockerfile)
        try:
            from fastembed import TextEmbedding

            cache_dir = os.getenv("FASTEMBED_CACHE_PATH")
            kwargs: Dict[str, Any] = {"model_name": FASTEMBED_MODEL}
            if cache_dir:
                kwargs["cache_dir"] = cache_dir
            _model = TextEmbedding(**kwargs)
            _model_kind = "fastembed"
            _backend_name = f"fastembed:{FASTEMBED_MODEL}"
            _fallback_reason = None
            _load_duration_ms = round((time.perf_counter() - t0) * 1000, 2)
            logger.info("[EmbeddingService] Loaded %s via fastembed (ONNX) in %.1fms.", FASTEMBED_MODEL, _load_duration_ms)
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
                _fallback_reason = None
                _load_duration_ms = round((time.perf_counter() - t0) * 1000, 2)
                logger.info("[EmbeddingService] Loaded %s from local cache in %.1fms.", ST_MODEL, _load_duration_ms)
            except Exception:
                if os.getenv("HF_HUB_OFFLINE") == "1" or os.getenv("TRANSFORMERS_OFFLINE") == "1":
                    raise
                _model = SentenceTransformer(ST_MODEL)
                _model_kind = "sentence_transformers"
                _backend_name = f"sentence-transformers:{ST_MODEL}"
                _fallback_reason = None
                _load_duration_ms = round((time.perf_counter() - t0) * 1000, 2)
                logger.info("[EmbeddingService] Loaded %s in %.1fms.", ST_MODEL, _load_duration_ms)
            return _model
        except Exception as exc:
            logger.warning(
                "[EmbeddingService] Could not load dense model (%s). Falling back to TF-IDF.",
                exc,
            )
            _model = None
            _model_kind = None
            _backend_name = "fallback_tfidf"
            _fallback_reason = f"dense_unavailable: {type(exc).__name__}"
            _load_duration_ms = round((time.perf_counter() - t0) * 1000, 2)

    return _model


def get_embedding_backend() -> str:
    """Return active embedding backend identifier."""
    get_dense_model()
    return _backend_name


def get_embedding_diagnostics() -> Dict[str, Any]:
    """Return runtime diagnostics distinguishing dense mode from TF-IDF fallback."""
    get_dense_model()
    dense_active = _model is not None and _model_kind in ("fastembed", "sentence_transformers")
    return {
        "backend": _backend_name,
        "model_kind": _model_kind,
        "dense_embeddings_active": dense_active,
        "fallback_active": not dense_active,
        "load_duration_ms": _load_duration_ms,
        "fallback_reason": _fallback_reason,
    }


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


def reset_model_state() -> None:
    """Reset initialization state so the next call retries loading the dense model."""
    global _model, _model_kind, _load_attempted, _backend_name, _load_duration_ms, _fallback_reason
    with _lock:
        _model = None
        _model_kind = None
        _load_attempted = False
        _backend_name = "unavailable"
        _load_duration_ms = None
        _fallback_reason = None
        _vector_cache.clear()


def get_cached_embeddings(
    namespace: str,
    keys: List[str],
    texts: List[str],
) -> Optional[np.ndarray]:
    """Return cached embeddings matching exact (keys, texts) SHA-256 signature."""
    if not keys or len(keys) != len(texts):
        return None
    digest = hashlib.sha256()
    for k, t in zip(keys, texts):
        digest.update(k.encode("utf-8"))
        digest.update(b"\x00")
        digest.update(t.encode("utf-8"))
        digest.update(b"\x00")
    signature = digest.hexdigest()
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

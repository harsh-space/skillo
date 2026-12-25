FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FASTEMBED_CACHE_PATH=/app/.fastembed_cache

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Copy backend requirements and install (ONNX Runtime via fastembed — zero PyTorch)
COPY backend/requirements.txt requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Pre-download the quantized ONNX model during build so Render cold starts stay fast & low-RAM
RUN python -c "from fastembed import TextEmbedding; TextEmbedding(model_name='sentence-transformers/all-MiniLM-L6-v2', cache_dir='/app/.fastembed_cache')"

# Copy backend code and data
COPY backend/ /app/backend/
COPY scripts/ /app/scripts/

# Seed initial database on build
WORKDIR /app/backend
RUN python ../scripts/seed_db.py

EXPOSE 8000

# Respect Render's $PORT env var while defaulting to 8000 locally; single worker fits 512MB RAM
CMD ["sh", "-c", "python -m uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --timeout-keep-alive 75"]

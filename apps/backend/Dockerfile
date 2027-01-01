FROM python:3.12-slim-trixie

ENV NLTK_DATA=/usr/local/nltk_data
ENV SPACY_MODEL_DIR=/data/models/spacy
ENV HF_HOME=/data/models/huggingface
ENV HF_HUB_CACHE=/data/models/huggingface/hub
ENV HUGGINGFACE_HUB_CACHE=/data/models/huggingface/hub
ENV SHIELD_MODEL_FORCE_REFRESH=0
ENV ENABLE_ONNX=false
ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=/app:/data/models/spacy
ENV UV_PROJECT_ENVIRONMENT="/usr/local/"

WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        libmagic1 \
        tesseract-ocr \
        tesseract-ocr-eng \
        tesseract-ocr-fra \
        poppler-utils && \
    rm -rf /var/lib/apt/lists/* && apt-get clean

COPY pyproject.toml ./
RUN uv sync --no-dev --no-editable --extra onnx

COPY . .

# Ensure model caches are writable when running under non-root UIDs (e.g. Hugging Face Spaces UID 1000).
RUN mkdir -p /data/models/spacy /data/models/huggingface/hub /usr/local/nltk_data && \
    chmod -R 0777 /data /usr/local/nltk_data

EXPOSE 8000

ENTRYPOINT ["sh", "-c", "python scripts/download_models.py && exec \"$@\"", "--"]

# Single async worker so the optional ONNX model (~1.5 GB) is loaded only once in RAM.
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]

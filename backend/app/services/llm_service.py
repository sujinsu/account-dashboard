import logging
from typing import Any

import requests

from app.core.config import settings

OLLAMA_GENERATE_URL = f"{settings.OLLAMA_BASE_URL}/api/generate"
OLLAMA_EMBEDDINGS_URL = f"{settings.OLLAMA_BASE_URL}/api/embeddings"
EMBED_TIMEOUT_SECONDS = 120
logger = logging.getLogger(__name__)


def generate_text(model_name: str, prompt: str, timeout_seconds: int = 120) -> str:
    payload = {
        "model": model_name,
        "prompt": prompt,
        "stream": False,
    }
    response = requests.post(OLLAMA_GENERATE_URL, json=payload, timeout=timeout_seconds)
    response.raise_for_status()

    data: dict[str, Any] = response.json()
    text = data.get("response")
    if not isinstance(text, str):
        raise ValueError("Ollama response is missing generated text")
    return text


def generate_embedding(
    model_name: str,
    text: str,
    timeout_seconds: int = EMBED_TIMEOUT_SECONDS,
) -> list[float]:
    payload = {
        "model": model_name,
        "prompt": text,
    }
    response = requests.post(OLLAMA_EMBEDDINGS_URL, json=payload, timeout=timeout_seconds)
    if not response.ok:
        logger.error(
            "Ollama embeddings request failed (status=%s, body=%s)",
            response.status_code,
            response.text[:500],
        )
    response.raise_for_status()

    data: dict[str, Any] = response.json()
    embedding = data.get("embedding")
    if not isinstance(embedding, list) or not embedding:
        raise ValueError("Ollama response is missing embedding data")

    if not all(isinstance(value, int | float) for value in embedding):
        raise ValueError("Ollama embedding contains non-numeric values")

    return [float(value) for value in embedding]

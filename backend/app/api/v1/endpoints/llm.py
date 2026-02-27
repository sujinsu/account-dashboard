import requests
from fastapi import APIRouter, HTTPException, status

from app.services.llm_service import generate_text

router = APIRouter(prefix="/llm", tags=["llm"])


@router.get("/test")
def llm_connectivity_test() -> dict[str, str]:
    model_name = "mistral"
    prompt = "Say hello from InsightFlow"

    try:
        generated_text = generate_text(model_name=model_name, prompt=prompt)
    except requests.RequestException as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to reach Ollama service",
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc

    return {
        "model": model_name,
        "prompt": prompt,
        "response": generated_text,
    }

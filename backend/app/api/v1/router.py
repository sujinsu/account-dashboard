from fastapi import APIRouter

from app.api.v1.endpoints import articles, health, llm, search

router = APIRouter()
router.include_router(health.router, tags=["health"])
router.include_router(articles.router)
router.include_router(search.router)
router.include_router(llm.router)

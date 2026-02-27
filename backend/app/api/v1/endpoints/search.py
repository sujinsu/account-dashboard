from typing import Annotated

import requests
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.article import SearchMode, SearchResultItem
from app.services.search_service import search_articles

router = APIRouter(prefix="/search", tags=["search"])
DBSession = Annotated[Session, Depends(get_db)]


@router.get("", response_model=list[SearchResultItem])
def search_endpoint(
    db: DBSession,
    q: Annotated[str, Query(min_length=1, max_length=512)],
    mode: SearchMode = Query(default=SearchMode.HYBRID),
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[SearchResultItem]:
    try:
        return search_articles(
            db,
            query_text=q,
            mode=mode,
            limit=limit,
            offset=offset,
        )
    except requests.RequestException as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to reach embedding service",
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc

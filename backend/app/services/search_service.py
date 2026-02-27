import math
import uuid
from typing import Any

from sqlalchemy import case, desc, func, or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.article import Article
from app.models.article_chunk import ArticleChunk
from app.schemas.article import SearchMode, SearchResultItem
from app.services.article_service import build_chunk_snippet, extract_tldr, keyword_score_from_text
from app.services.llm_service import generate_embedding


def _similarity_from_distance(distance: float) -> float:
    return 1.0 / (1.0 + distance)


def _coerce_embedding(values: list[float] | None, expected_length: int) -> list[float] | None:
    if values is None or len(values) != expected_length:
        return None
    if not all(isinstance(value, int | float) for value in values):
        return None
    return [float(value) for value in values]


def _distance(a: list[float], b: list[float]) -> float:
    return math.sqrt(sum((left - right) ** 2 for left, right in zip(a, b, strict=True)))


def _build_result(
    article: Article,
    *,
    score: float,
    chunk_text: str | None = None,
    distance: float | None = None,
) -> SearchResultItem:
    return SearchResultItem(
        id=article.id,
        url=article.url,
        status=article.status,
        tldr=extract_tldr(article.summary_json),
        score=score,
        chunk_preview=build_chunk_snippet(chunk_text) if chunk_text else None,
        distance=distance,
    )


def _search_python_fallback(
    db: Session,
    *,
    query_text: str,
    mode: SearchMode,
    limit: int,
    offset: int,
) -> list[SearchResultItem]:
    articles = db.query(Article).order_by(desc(Article.created_at)).all()
    normalized_query = query_text.strip().lower()

    best_chunks: dict[uuid.UUID, tuple[float, float, str]] = {}
    if mode in {SearchMode.SEMANTIC, SearchMode.HYBRID}:
        query_embedding = generate_embedding(settings.OLLAMA_EMBED_MODEL, query_text)
        for chunk in db.query(ArticleChunk).all():
            chunk_embedding = _coerce_embedding(chunk.embedding, len(query_embedding))
            if chunk_embedding is None:
                continue
            distance = _distance(chunk_embedding, query_embedding)
            similarity = _similarity_from_distance(distance)
            existing = best_chunks.get(chunk.article_id)
            if existing is None or distance < existing[0]:
                best_chunks[chunk.article_id] = (distance, similarity, chunk.text)

    scored_rows: list[tuple[Article, float, str | None, float | None]] = []
    for article in articles:
        keyword_score = keyword_score_from_text(
            query=normalized_query,
            title=article.title,
            extracted_text=article.extracted_text,
        )
        best_chunk = best_chunks.get(article.id)
        semantic_score = best_chunk[1] if best_chunk else 0.0
        distance = best_chunk[0] if best_chunk else None
        chunk_text = best_chunk[2] if best_chunk else None

        if mode == SearchMode.KEYWORD and keyword_score == 0.0:
            continue
        if mode == SearchMode.SEMANTIC and best_chunk is None:
            continue
        if mode == SearchMode.HYBRID and keyword_score == 0.0 and best_chunk is None:
            continue

        if mode == SearchMode.KEYWORD:
            score = keyword_score
        elif mode == SearchMode.SEMANTIC:
            score = semantic_score
        else:
            score = keyword_score + semantic_score

        if score == 0.0:
            continue
        scored_rows.append((article, score, chunk_text, distance))

    scored_rows.sort(key=lambda row: (row[1], row[0].created_at), reverse=True)
    sliced_rows = scored_rows[offset : offset + limit]
    return [
        _build_result(
            article,
            score=score,
            chunk_text=chunk_text,
            distance=distance,
        )
        for article, score, chunk_text, distance in sliced_rows
    ]


def _best_chunks_subquery(db: Session, query_embedding: list[float]) -> Any:
    distance_expr = ArticleChunk.embedding.l2_distance(query_embedding)
    ranked_chunks = (
        db.query(
            ArticleChunk.article_id.label("article_id"),
            ArticleChunk.text.label("chunk_text"),
            distance_expr.label("distance"),
            func.row_number()
            .over(
                partition_by=ArticleChunk.article_id,
                order_by=distance_expr.asc(),
            )
            .label("rn"),
        )
        .filter(ArticleChunk.embedding.isnot(None))
        .subquery()
    )
    return (
        db.query(
            ranked_chunks.c.article_id.label("article_id"),
            ranked_chunks.c.chunk_text.label("chunk_text"),
            ranked_chunks.c.distance.label("distance"),
        )
        .filter(ranked_chunks.c.rn == 1)
        .subquery()
    )


def _search_postgres(
    db: Session,
    *,
    query_text: str,
    mode: SearchMode,
    limit: int,
    offset: int,
) -> list[SearchResultItem]:
    search_pattern = f"%{query_text.strip()}%"
    title_match_expr = func.coalesce(Article.title, "").ilike(search_pattern)
    body_match_expr = func.coalesce(Article.extracted_text, "").ilike(search_pattern)
    keyword_score_expr = (
        case((title_match_expr, 2.0), else_=0.0) + case((body_match_expr, 1.0), else_=0.0)
    )

    if mode == SearchMode.KEYWORD:
        score_expr = keyword_score_expr.label("score")
        rows = (
            db.query(Article, score_expr)
            .filter(or_(title_match_expr, body_match_expr))
            .order_by(desc(score_expr), desc(Article.created_at))
            .offset(offset)
            .limit(limit)
            .all()
        )
        return [
            _build_result(
                article,
                score=float(score),
            )
            for article, score in rows
        ]

    query_embedding = generate_embedding(settings.OLLAMA_EMBED_MODEL, query_text)
    if len(query_embedding) != settings.ARTICLE_EMBEDDING_DIMENSION:
        raise ValueError(
            f"Unexpected query embedding length {len(query_embedding)}; expected "
            f"{settings.ARTICLE_EMBEDDING_DIMENSION}",
        )
    best_chunks = _best_chunks_subquery(db, query_embedding)

    if mode == SearchMode.SEMANTIC:
        score_expr = (1.0 / (1.0 + best_chunks.c.distance)).label("score")
        rows = (
            db.query(Article, best_chunks.c.chunk_text, best_chunks.c.distance, score_expr)
            .join(best_chunks, best_chunks.c.article_id == Article.id)
            .order_by(best_chunks.c.distance.asc(), desc(Article.created_at))
            .offset(offset)
            .limit(limit)
            .all()
        )
        return [
            _build_result(
                article,
                score=float(score),
                chunk_text=chunk_text,
                distance=float(distance),
            )
            for article, chunk_text, distance, score in rows
        ]

    semantic_score_expr = case(
        (best_chunks.c.distance.isnot(None), 1.0 / (1.0 + best_chunks.c.distance)),
        else_=0.0,
    )
    score_expr = (keyword_score_expr + semantic_score_expr).label("score")
    rows = (
        db.query(Article, best_chunks.c.chunk_text, best_chunks.c.distance, score_expr)
        .outerjoin(best_chunks, best_chunks.c.article_id == Article.id)
        .filter(or_(title_match_expr, body_match_expr, best_chunks.c.article_id.isnot(None)))
        .order_by(
            desc(score_expr),
            best_chunks.c.distance.asc().nullslast(),
            desc(Article.created_at),
        )
        .offset(offset)
        .limit(limit)
        .all()
    )
    return [
        _build_result(
            article,
            score=float(score),
            chunk_text=chunk_text,
            distance=float(distance) if distance is not None else None,
        )
        for article, chunk_text, distance, score in rows
    ]


def search_articles(
    db: Session,
    *,
    query_text: str,
    mode: SearchMode,
    limit: int = 20,
    offset: int = 0,
) -> list[SearchResultItem]:
    dialect_name = db.bind.dialect.name if db.bind is not None else ""
    if dialect_name != "postgresql":
        return _search_python_fallback(
            db,
            query_text=query_text,
            mode=mode,
            limit=limit,
            offset=offset,
        )
    return _search_postgres(
        db,
        query_text=query_text,
        mode=mode,
        limit=limit,
        offset=offset,
    )

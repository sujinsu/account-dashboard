import math

from sqlalchemy import case, desc, func, or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.article import Article
from app.schemas.article import SearchMode, SearchResultItem
from app.services.article_service import extract_tldr, keyword_score_from_text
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


def _build_result(article: Article, score: float) -> SearchResultItem:
    return SearchResultItem(
        id=article.id,
        url=article.url,
        status=article.status,
        tldr=extract_tldr(article.summary_json),
        score=score,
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

    query_embedding: list[float] | None = None
    if mode in {SearchMode.SEMANTIC, SearchMode.HYBRID}:
        query_embedding = generate_embedding(settings.OLLAMA_EMBED_MODEL, query_text)

    scored_rows: list[tuple[Article, float]] = []
    for article in articles:
        keyword_score = keyword_score_from_text(
            query=normalized_query,
            title=article.title,
            extracted_text=article.extracted_text,
        )
        semantic_score = 0.0

        if query_embedding is not None:
            article_embedding = _coerce_embedding(article.embedding, len(query_embedding))
            if article_embedding is not None:
                semantic_score = _similarity_from_distance(
                    _distance(article_embedding, query_embedding),
                )

        if mode == SearchMode.KEYWORD and keyword_score == 0.0:
            continue
        if mode == SearchMode.SEMANTIC and semantic_score == 0.0:
            continue

        if mode == SearchMode.KEYWORD:
            score = keyword_score
        elif mode == SearchMode.SEMANTIC:
            score = semantic_score
        else:
            score = keyword_score + semantic_score

        if score == 0.0:
            continue
        scored_rows.append((article, score))

    scored_rows.sort(key=lambda row: row[1], reverse=True)
    sliced_rows = scored_rows[offset : offset + limit]
    return [_build_result(article, score) for article, score in sliced_rows]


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
        return [_build_result(article, float(score)) for article, score in rows]

    query_embedding = generate_embedding(settings.OLLAMA_EMBED_MODEL, query_text)
    if len(query_embedding) != settings.ARTICLE_EMBEDDING_DIMENSION:
        raise ValueError(
            f"Unexpected query embedding length {len(query_embedding)}; expected "
            f"{settings.ARTICLE_EMBEDDING_DIMENSION}",
        )

    distance_expr = Article.embedding.l2_distance(query_embedding)
    semantic_score_expr = (
        case(
            (Article.embedding.isnot(None), 1.0 / (1.0 + distance_expr)),
            else_=0.0,
        )
    )

    if mode == SearchMode.SEMANTIC:
        score_expr = semantic_score_expr.label("score")
        rows = (
            db.query(Article, score_expr)
            .filter(Article.embedding.isnot(None))
            .order_by(distance_expr.asc(), desc(Article.created_at))
            .offset(offset)
            .limit(limit)
            .all()
        )
        return [_build_result(article, float(score)) for article, score in rows]

    score_expr = (keyword_score_expr + semantic_score_expr).label("score")
    rows = (
        db.query(Article, score_expr)
        .filter(or_(title_match_expr, body_match_expr, Article.embedding.isnot(None)))
        .order_by(desc(score_expr), desc(Article.created_at))
        .offset(offset)
        .limit(limit)
        .all()
    )
    return [_build_result(article, float(score)) for article, score in rows]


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

from time import sleep
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import models  # noqa: F401
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.article import Article, ArticleStatus
from app.models.article_chunk import ArticleChunk
from app.models.job import Job, JobStatus


@pytest.fixture()
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    testing_session_local = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db: Session = testing_session_local()
        try:
            yield db
        finally:
            db.close()

    monkeypatch.setattr(
        "app.api.v1.endpoints.articles.enqueue_extract_job",
        lambda article_id, job_id: "mock-rq-job-id",
    )

    app.state.testing_session_local = testing_session_local
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    if hasattr(app.state, "testing_session_local"):
        delattr(app.state, "testing_session_local")
    Base.metadata.drop_all(bind=engine)


def test_create_article(client: TestClient) -> None:
    response = client.post("/api/v1/articles", json={"url": "https://example.com/article-1"})
    assert response.status_code == 201

    payload = response.json()
    assert payload["url"] == "https://example.com/article-1"
    assert payload["status"] == "new"
    assert payload["existing"] is False
    assert payload["tldr"] is None
    assert "id" in payload


def test_create_article_returns_existing_payload_for_duplicate_url(client: TestClient) -> None:
    first = client.post("/api/v1/articles", json={"url": "https://example.com/article-dup"})
    assert first.status_code == 201

    second = client.post("/api/v1/articles", json={"url": "https://example.com/article-dup"})
    assert second.status_code == 200

    first_payload = first.json()
    second_payload = second.json()
    assert second_payload["id"] == first_payload["id"]
    assert second_payload["existing"] is True
    assert second_payload["status"] == first_payload["status"]


def test_create_article_enqueue_failure_returns_helpful_503(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def raise_enqueue_failure(_article_id, _job_id):
        raise RuntimeError("Failed to enqueue job to Redis at redis:6379: Connection refused")

    monkeypatch.setattr(
        "app.api.v1.endpoints.articles.enqueue_extract_job",
        raise_enqueue_failure,
    )

    response = client.post("/api/v1/articles", json={"url": "https://example.com/enqueue-fail"})
    assert response.status_code == 503
    payload = response.json()
    detail = payload["detail"]
    assert detail["message"] == "Article created but extraction job enqueue failed"
    assert "redis:6379" in detail["hint"]
    assert "Redis" in detail["error"]


def test_list_articles_newest_first(client: TestClient) -> None:
    first = client.post("/api/v1/articles", json={"url": "https://example.com/article-old"})
    assert first.status_code == 201

    sleep(0.01)

    second = client.post("/api/v1/articles", json={"url": "https://example.com/article-new"})
    assert second.status_code == 201

    response = client.get("/api/v1/articles")
    assert response.status_code == 200

    payload = response.json()
    assert len(payload) == 2
    assert payload[0]["url"] == "https://example.com/article-new"
    assert payload[1]["url"] == "https://example.com/article-old"
    assert payload[0]["tldr"] is None


def test_get_article_detail_includes_last_error(client: TestClient) -> None:
    create_response = client.post(
        "/api/v1/articles",
        json={"url": "https://example.com/article-detail"},
    )
    assert create_response.status_code == 201
    article_id = UUID(create_response.json()["id"])

    session_factory = app.state.testing_session_local
    with session_factory() as db:
        article = db.query(Article).filter(Article.id == article_id).first()
        job = db.query(Job).filter(Job.article_id == article_id).first()
        assert article is not None
        assert job is not None

        article.status = ArticleStatus.FAILED.value
        job.status = JobStatus.FAILED.value
        job.error = "Extraction failed in test"
        db.commit()

    detail_response = client.get(f"/api/v1/articles/{article_id}")
    assert detail_response.status_code == 200
    detail_payload = detail_response.json()
    assert detail_payload["id"] == str(article_id)
    assert detail_payload["status"] == "failed"
    assert detail_payload["last_error"] == "Extraction failed in test"
    assert "summary_json" in detail_payload


def test_list_article_jobs(client: TestClient) -> None:
    create_response = client.post(
        "/api/v1/articles",
        json={"url": "https://example.com/article-job"},
    )
    assert create_response.status_code == 201

    article_id = create_response.json()["id"]

    jobs_response = client.get(f"/api/v1/articles/{article_id}/jobs")
    assert jobs_response.status_code == 200

    jobs_payload = jobs_response.json()
    assert len(jobs_payload) == 1
    assert jobs_payload[0]["type"] == "extract"
    assert jobs_payload[0]["status"] == "queued"
    assert jobs_payload[0]["article_id"] == article_id


def test_search_modes(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    first = client.post("/api/v1/articles", json={"url": "https://example.com/graph"})
    second = client.post("/api/v1/articles", json={"url": "https://example.com/cooking"})
    assert first.status_code == 201
    assert second.status_code == 201

    first_id = UUID(first.json()["id"])
    second_id = UUID(second.json()["id"])

    session_factory = app.state.testing_session_local
    with session_factory() as db:
        first_article = db.query(Article).filter(Article.id == first_id).first()
        second_article = db.query(Article).filter(Article.id == second_id).first()
        assert first_article is not None
        assert second_article is not None

        first_article.title = "Graph Neural Networks"
        first_article.extracted_text = "A practical guide to graph representation learning."
        first_article.summary_json = {"tldr": "Graph ML primer."}

        second_article.title = "Kitchen Basics"
        second_article.extracted_text = "How to bake sourdough bread at home."
        second_article.summary_json = {"tldr": "Baking tips."}

        db.add_all(
            [
                ArticleChunk(
                    article_id=first_article.id,
                    chunk_index=0,
                    text="Graph representation learning with neural networks",
                    embedding=[0.0] * 768,
                ),
                ArticleChunk(
                    article_id=second_article.id,
                    chunk_index=0,
                    text="Baking sourdough bread at home",
                    embedding=[1.0] * 768,
                ),
            ]
        )
        db.commit()

    monkeypatch.setattr(
        "app.services.search_service.generate_embedding",
        lambda _model_name, _query: [0.0] * 768,
    )

    keyword_response = client.get("/api/v1/search", params={"q": "graph", "mode": "keyword"})
    assert keyword_response.status_code == 200
    keyword_payload = keyword_response.json()
    assert len(keyword_payload) == 1
    assert keyword_payload[0]["url"] == "https://example.com/graph"
    assert keyword_payload[0]["tldr"] == "Graph ML primer."

    semantic_response = client.get("/api/v1/search", params={"q": "anything", "mode": "semantic"})
    assert semantic_response.status_code == 200
    semantic_payload = semantic_response.json()
    assert len(semantic_payload) == 2
    assert semantic_payload[0]["url"] == "https://example.com/graph"

    hybrid_response = client.get("/api/v1/search", params={"q": "graph", "mode": "hybrid"})
    assert hybrid_response.status_code == 200
    hybrid_payload = hybrid_response.json()
    assert len(hybrid_payload) == 2
    assert hybrid_payload[0]["url"] == "https://example.com/graph"


def test_delete_article_removes_article_and_jobs(client: TestClient) -> None:
    create_response = client.post("/api/v1/articles", json={"url": "https://example.com/delete-me"})
    assert create_response.status_code == 201
    article_id = create_response.json()["id"]

    delete_response = client.delete(f"/api/v1/articles/{article_id}")
    assert delete_response.status_code == 204

    detail_response = client.get(f"/api/v1/articles/{article_id}")
    assert detail_response.status_code == 404

    jobs_response = client.get(f"/api/v1/articles/{article_id}/jobs")
    assert jobs_response.status_code == 404


def test_resummarize_article(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    create_response = client.post("/api/v1/articles", json={"url": "https://example.com/re-sum"})
    assert create_response.status_code == 201
    article_id = UUID(create_response.json()["id"])

    session_factory = app.state.testing_session_local
    with session_factory() as db:
        article = db.query(Article).filter(Article.id == article_id).first()
        assert article is not None
        article.extracted_text = "Extracted text for resummarize test."
        article.status = ArticleStatus.EMBEDDED.value
        db.commit()

    enqueue_kwargs: dict[str, object] = {}

    def fake_enqueue(_article_id, _job_id, **kwargs):
        enqueue_kwargs.update(kwargs)
        return "mock-rq-summarize-job-id"

    monkeypatch.setattr("app.api.v1.endpoints.articles.enqueue_summarize_job", fake_enqueue)

    response = client.post(f"/api/v1/articles/{article_id}/resummarize")
    assert response.status_code == 202
    payload = response.json()
    assert payload["status"] == "extracted"

    jobs_response = client.get(f"/api/v1/articles/{article_id}/jobs")
    assert jobs_response.status_code == 200
    jobs_payload = jobs_response.json()
    assert len(jobs_payload) == 2
    assert jobs_payload[-1]["type"] == "summarize"
    assert jobs_payload[-1]["status"] == "queued"
    assert enqueue_kwargs["enqueue_embed"] is False
    assert enqueue_kwargs["final_status"] == "embedded"


def test_resummarize_enqueue_failure_returns_helpful_503(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    create_response = client.post("/api/v1/articles", json={"url": "https://example.com/re-sum-fail"})
    assert create_response.status_code == 201
    article_id = UUID(create_response.json()["id"])

    session_factory = app.state.testing_session_local
    with session_factory() as db:
        article = db.query(Article).filter(Article.id == article_id).first()
        assert article is not None
        article.extracted_text = "Extracted text for enqueue failure test."
        article.status = ArticleStatus.SUMMARIZED.value
        db.commit()

    def raise_enqueue_failure(_article_id, _job_id, **_kwargs):
        raise RuntimeError("Failed to enqueue job to Redis at redis:6379: Connection refused")

    monkeypatch.setattr("app.api.v1.endpoints.articles.enqueue_summarize_job", raise_enqueue_failure)

    response = client.post(f"/api/v1/articles/{article_id}/resummarize")
    assert response.status_code == 503
    payload = response.json()
    detail = payload["detail"]
    assert detail["message"] == "Resummarize enqueue failed"
    assert "redis:6379" in detail["hint"]
    assert "Redis" in detail["error"]


def test_resummarize_requires_extracted_text(client: TestClient) -> None:
    create_response = client.post("/api/v1/articles", json={"url": "https://example.com/reject"})
    assert create_response.status_code == 201
    article_id = create_response.json()["id"]

    response = client.post(f"/api/v1/articles/{article_id}/resummarize")
    assert response.status_code == 409


def test_list_article_chunks(client: TestClient) -> None:
    create_response = client.post("/api/v1/articles", json={"url": "https://example.com/chunks"})
    assert create_response.status_code == 201
    article_id = UUID(create_response.json()["id"])

    session_factory = app.state.testing_session_local
    with session_factory() as db:
        db.add_all(
            [
                ArticleChunk(
                    article_id=article_id,
                    chunk_index=0,
                    text="First chunk sentence " * 20,
                    embedding=[0.0] * 768,
                ),
                ArticleChunk(
                    article_id=article_id,
                    chunk_index=1,
                    text="Second chunk sentence " * 20,
                    embedding=[0.1] * 768,
                ),
            ]
        )
        db.commit()

    response = client.get(f"/api/v1/articles/{article_id}/chunks")
    assert response.status_code == 200
    payload = response.json()
    assert len(payload) == 2
    assert payload[0]["chunk_index"] == 0
    assert payload[1]["chunk_index"] == 1
    assert isinstance(payload[0]["snippet"], str)

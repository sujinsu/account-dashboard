from time import sleep

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import models  # noqa: F401
from app.db.base import Base
from app.db.session import get_db
from app.main import app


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

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)


def test_create_article(client: TestClient) -> None:
    response = client.post("/api/v1/articles", json={"url": "https://example.com/article-1"})
    assert response.status_code == 201

    payload = response.json()
    assert payload["url"] == "https://example.com/article-1"
    assert payload["status"] == "new"
    assert payload["summary_json"] is None
    assert "id" in payload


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


def test_list_article_jobs(client: TestClient) -> None:
    create_response = client.post("/api/v1/articles", json={"url": "https://example.com/article-job"})
    assert create_response.status_code == 201

    article_id = create_response.json()["id"]

    jobs_response = client.get(f"/api/v1/articles/{article_id}/jobs")
    assert jobs_response.status_code == 200

    jobs_payload = jobs_response.json()
    assert len(jobs_payload) == 1
    assert jobs_payload[0]["type"] == "extract"
    assert jobs_payload[0]["status"] == "queued"
    assert jobs_payload[0]["article_id"] == article_id

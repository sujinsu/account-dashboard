import uuid

from sqlalchemy.orm import Session

from app.models.article import Article, ArticleStatus


def get_article_by_url(db: Session, url: str) -> Article | None:
    return db.query(Article).filter(Article.url == url).first()


def create_article(db: Session, url: str) -> Article:
    article = Article(url=url, status=ArticleStatus.NEW.value)
    db.add(article)
    db.commit()
    db.refresh(article)
    return article


def list_articles(db: Session) -> list[Article]:
    return db.query(Article).order_by(Article.created_at.desc()).all()


def get_article(db: Session, article_id: uuid.UUID) -> Article | None:
    return db.query(Article).filter(Article.id == article_id).first()


def update_article_status(db: Session, article: Article, status: ArticleStatus) -> Article:
    article.status = status.value
    db.commit()
    db.refresh(article)
    return article

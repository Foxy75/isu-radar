"""Offline tests for UMAP + HDBSCAN + c-TF-IDF topic clustering."""

from __future__ import annotations

from datetime import UTC, date, datetime

import numpy as np
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

import nlp.topics as topics_mod
from nlp.embeddings import EMBEDDING_DIM
from nlp.topics import extract_cluster_keywords, main, run_topics
from pipeline.models import Article, ArticleEmbedding, ArticleTopic, Base, Source, Topic


def _unit_vec(seed_idx: int, rng: np.random.Generator) -> list[float]:
    vec = rng.normal(0.0, 0.02, size=EMBEDDING_DIM).astype(np.float32)
    vec[seed_idx] = 1.0
    vec /= float(np.linalg.norm(vec))
    return vec.tolist()


def _seed_articles(db: Session, *, day: date, count_per_cluster: int) -> None:
    src = db.scalar(select(Source).where(Source.name == "kompas"))
    if src is None:
        src = Source(name="kompas", base_url="https://kompas.com")
        db.add(src)
        db.flush()

    rng = np.random.default_rng(42)
    published = datetime(day.year, day.month, day.day, 8, 0, tzinfo=UTC)
    clusters = [
        ("inflasi", "Inflasi dan suku bunga bank sentral menekan kredit nasional"),
        ("gempa", "Gempa tektonik dan aktivitas gunung berapi dipantau bmkg"),
    ]
    idx = 0
    for c_idx, (tag, text) in enumerate(clusters):
        for n in range(count_per_cluster):
            idx += 1
            art = Article(
                source_id=src.id,
                url=f"https://kompas.com/{day.isoformat()}/{tag}/{n}",
                title=f"{text} laporan {n}",
                body=f"{text} analisis lanjutan {tag}",
                published_at=published,
                content_hash=f"hash-{day.isoformat()}-{tag}-{n}-{idx}",
            )
            db.add(art)
            db.flush()
            db.add(
                ArticleEmbedding(
                    article_id=art.id,
                    vector=_unit_vec(c_idx * 10, rng),
                    model_name="mock-minilm",
                    model_version="v1",
                )
            )
    db.commit()


def test_extract_cluster_keywords_removes_stopwords() -> None:
    kw = extract_cluster_keywords(
        {
            0: ["yang dan di inflasi bank sentral inflasi suku bunga"],
            1: ["yang di gempa bmkg gempa tektonik gunung berapi"],
        },
        top_n_words=3,
    )
    assert "inflasi" in kw[0]
    assert "gempa" in kw[1]
    assert "yang" not in kw[0]


def test_run_topics_discovers_clusters_and_is_idempotent() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal: sessionmaker[Session] = sessionmaker(bind=engine, expire_on_commit=False)

    run_day = date(2026, 12, 1)
    with SessionLocal() as db:
        _seed_articles(db, day=run_day, count_per_cluster=6)
        # Outside 7-day rolling window -> must be excluded.
        _seed_articles(db, day=date(2026, 11, 1), count_per_cluster=2)

        created = run_topics(
            db,
            target_date=run_day,
            window_days=7,
            min_cluster_size=4,
            n_components=3,
            top_n_words=4,
        )
        assert created == 2

        topics = list(db.scalars(select(Topic).where(Topic.created_for_date == run_day)))
        assert len(topics) == 2
        assert sum(t.article_count for t in topics) == 12
        all_kw = {w for t in topics for w in t.keywords}
        assert "inflasi" in all_kw
        assert "gempa" in all_kw

        assignments = list(db.scalars(select(ArticleTopic)))
        assert len(assignments) == 12

        # Re-running the same date replaces the snapshot cleanly without duplicates.
        created_again = run_topics(
            db,
            target_date=run_day,
            window_days=7,
            min_cluster_size=4,
            n_components=3,
        )
        assert created_again == 2
        assert len(list(db.scalars(select(Topic)))) == 2
        assert len(list(db.scalars(select(ArticleTopic)))) == 12

        # Running for the next day preserves the previous day's snapshot.
        created_next = run_topics(
            db,
            target_date=date(2026, 12, 2),
            window_days=7,
            min_cluster_size=4,
            n_components=3,
        )
        assert created_next == 2
        assert len(list(db.scalars(select(Topic)))) == 4


def test_run_topics_edge_cases_and_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal: sessionmaker[Session] = sessionmaker(bind=engine, expire_on_commit=False)

    with SessionLocal() as db:
        assert run_topics(db, target_date=date(2026, 12, 1)) == 0

        # Small corpus (< min_cluster_size) falls back to one cluster cleanly.
        _seed_articles(db, day=date(2026, 12, 1), count_per_cluster=1)
        assert run_topics(db, target_date=date(2026, 12, 1), min_cluster_size=5) == 1

        # All-noise HDBSCAN output (-1) produces 0 topics without error.
        monkeypatch.setattr(
            topics_mod,
            "cluster_embeddings",
            lambda vectors, **_: (np.full(len(vectors), -1), np.zeros(len(vectors))),
        )
        assert run_topics(db, target_date=date(2026, 12, 1), min_cluster_size=5) == 0

    monkeypatch.setattr(topics_mod, "get_engine", lambda: engine)
    monkeypatch.setattr(topics_mod, "get_session_factory", lambda _e: SessionLocal)
    assert main(["--date", "2026-12-01", "--min-cluster-size", "5"]) == 0


def test_topics_cli_reads_env_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, int] = {}

    class _Ctx:
        def __enter__(self) -> object:
            return object()

        def __exit__(self, *_: object) -> bool:
            return False

    monkeypatch.setattr(topics_mod, "get_engine", lambda: None)
    monkeypatch.setattr(
        topics_mod, "get_session_factory", lambda _e=None: (lambda: _Ctx())
    )
    monkeypatch.setattr(
        topics_mod,
        "run_topics",
        lambda _db, **kwargs: captured.update(kwargs) or 0,
    )
    monkeypatch.setenv("TOPICS_WINDOW_DAYS", "10")
    monkeypatch.setenv("TOPICS_MIN_CLUSTER_SIZE", "8")
    monkeypatch.setenv("TOPICS_N_COMPONENTS", "4")
    monkeypatch.setenv("TOPICS_TOP_N_WORDS", "6")
    assert main(["--date", "2026-12-01"]) == 0
    assert captured == {
        "target_date": date(2026, 12, 1),
        "window_days": 10,
        "min_cluster_size": 8,
        "n_components": 4,
        "top_n_words": 6,
    }

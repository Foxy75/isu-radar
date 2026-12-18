"""Topic clustering using UMAP + HDBSCAN + c-TF-IDF over stored embeddings."""

from __future__ import annotations

import argparse
import os
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta

import hdbscan
import numpy as np
import umap
from sklearn.feature_extraction.text import CountVectorizer
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from pipeline.db import get_engine, get_session_factory
from pipeline.models import Article, ArticleEmbedding, ArticleTopic, Topic

ID_STOPWORDS = frozenset({
    "yang", "dan", "di", "ke", "dari", "ini", "itu", "untuk", "pada",
    "dengan", "adalah", "atau", "juga", "tidak", "akan", "dalam",
    "oleh", "sebagai", "telah", "sudah", "bisa", "ada", "karena",
    "saat", "lebih", "tersebut", "hal", "dapat", "tahun", "hari",
})


def extract_cluster_keywords(
    cluster_docs: dict[int, list[str]],
    top_n_words: int = 5,
) -> dict[int, list[str]]:
    """Compute c-TF-IDF keywords per cluster, filtering Indonesian stopwords."""
    if not cluster_docs:
        return {}
    cids = sorted(cluster_docs.keys())
    joined = [" ".join(cluster_docs[cid]) for cid in cids]
    vec = CountVectorizer(stop_words=list(ID_STOPWORDS), token_pattern=r"(?u)\b[a-zA-Z]{2,}\b")
    try:
        tf = vec.fit_transform(joined).toarray().astype(np.float64)
    except ValueError:
        return {cid: [] for cid in cids}
    vocab = vec.get_feature_names_out()
    total_words = tf.sum(axis=1, keepdims=True)
    total_words[total_words == 0] = 1.0
    tf_norm = tf / total_words
    avg_words_per_class = float(tf.sum()) / max(len(cids), 1)
    df = tf.sum(axis=0)
    idf = np.log(1.0 + avg_words_per_class / np.maximum(df, 1.0))
    scores = tf_norm * idf
    result: dict[int, list[str]] = {}
    for row_idx, cid in enumerate(cids):
        top_idx = np.argsort(scores[row_idx])[::-1][:top_n_words]
        result[cid] = [str(vocab[i]) for i in top_idx if scores[row_idx, i] > 0]
    return result


def cluster_embeddings(
    vectors: np.ndarray,
    *,
    min_cluster_size: int = 5,
    n_components: int = 5,
) -> tuple[np.ndarray, np.ndarray]:
    """Reduce embeddings with UMAP and cluster with HDBSCAN."""
    n = len(vectors)
    if n == 0:
        return np.array([], dtype=int), np.array([], dtype=float)
    if n < min_cluster_size:
        return np.zeros(n, dtype=int), np.ones(n, dtype=float)
    n_neighbors = max(2, min(15, n - 1))
    comp = max(1, min(n_components, n - 2))
    reduced = umap.UMAP(
        n_neighbors=n_neighbors,
        n_components=comp,
        metric="cosine",
        random_state=42,
    ).fit_transform(vectors)
    clusterer = hdbscan.HDBSCAN(
        min_cluster_size=min_cluster_size,
        metric="euclidean",
    )
    labels = clusterer.fit_predict(reduced)
    probs = getattr(clusterer, "probabilities_", np.ones(n, dtype=float))
    return np.asarray(labels, dtype=int), np.asarray(probs, dtype=float)


def _env_int(key: str, default: int) -> int:
    raw = os.getenv(key)
    if raw is None or not str(raw).strip():
        return default
    try:
        return int(str(raw).strip())
    except ValueError:
        return default


def run_topics(
    db: Session,
    *,
    target_date: date,
    window_days: int | None = None,
    min_cluster_size: int | None = None,
    n_components: int | None = None,
    top_n_words: int | None = None,
) -> int:
    """Discover topics for target_date over a rolling window and persist idempotently."""
    window_days = _env_int("TOPICS_WINDOW_DAYS", 7) if window_days is None else window_days
    min_cluster_size = (
        _env_int("TOPICS_MIN_CLUSTER_SIZE", 5)
        if min_cluster_size is None
        else min_cluster_size
    )
    n_components = (
        _env_int("TOPICS_N_COMPONENTS", 5) if n_components is None else n_components
    )
    top_n_words = (
        _env_int("TOPICS_TOP_N_WORDS", 5) if top_n_words is None else top_n_words
    )
    existing_ids = list(
        db.scalars(select(Topic.id).where(Topic.created_for_date == target_date))
    )
    if existing_ids:
        db.execute(delete(ArticleTopic).where(ArticleTopic.topic_id.in_(existing_ids)))
        db.execute(delete(Topic).where(Topic.id.in_(existing_ids)))
        db.flush()

    start_dt = datetime(
        target_date.year, target_date.month, target_date.day, tzinfo=UTC
    ) - timedelta(days=window_days - 1)
    end_dt = datetime(
        target_date.year, target_date.month, target_date.day, 23, 59, 59, tzinfo=UTC
    )
    rows = db.execute(
        select(Article, ArticleEmbedding.vector)
        .join(ArticleEmbedding, ArticleEmbedding.article_id == Article.id)
        .where(Article.published_at >= start_dt, Article.published_at <= end_dt)
        .order_by(Article.id)
    ).all()
    if not rows:
        db.commit()
        return 0

    articles = [r[0] for r in rows]
    vectors = np.asarray([r[1] for r in rows], dtype=np.float32)
    labels, probs = cluster_embeddings(
        vectors, min_cluster_size=min_cluster_size, n_components=n_components
    )

    cluster_articles: dict[int, list[tuple[Article, float]]] = defaultdict(list)
    cluster_docs: dict[int, list[str]] = defaultdict(list)
    for art, lbl, prob in zip(articles, labels, probs, strict=True):
        cid = int(lbl)
        if cid == -1:
            continue
        cluster_articles[cid].append((art, float(prob)))
        cluster_docs[cid].append(f"{art.title} {art.body}")

    if not cluster_articles:
        db.commit()
        return 0

    keywords_map = extract_cluster_keywords(cluster_docs, top_n_words=top_n_words)
    created = 0
    for cid in sorted(cluster_articles.keys()):
        kw = keywords_map.get(cid, [])
        label = ", ".join(kw[:3]) if kw else f"topic-{cid}"
        items = cluster_articles[cid]
        topic = Topic(
            label=label,
            keywords=kw,
            created_for_date=target_date,
            article_count=len(items),
        )
        db.add(topic)
        db.flush()
        for art, prob in items:
            db.add(ArticleTopic(article_id=art.id, topic_id=topic.id, probability=prob))
        created += 1
    db.commit()
    return created


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run topic clustering.")
    parser.add_argument("--date", type=date.fromisoformat, default=date.today())
    parser.add_argument("--window-days", type=int, default=None)
    parser.add_argument("--min-cluster-size", type=int, default=None)
    parser.add_argument("--n-components", type=int, default=None)
    parser.add_argument("--top-n-words", type=int, default=None)
    args = parser.parse_args(argv)
    window_days = args.window_days if args.window_days is not None else _env_int("TOPICS_WINDOW_DAYS", 7)
    min_cluster_size = (
        args.min_cluster_size
        if args.min_cluster_size is not None
        else _env_int("TOPICS_MIN_CLUSTER_SIZE", 5)
    )
    n_components = (
        args.n_components if args.n_components is not None else _env_int("TOPICS_N_COMPONENTS", 5)
    )
    top_n_words = (
        args.top_n_words if args.top_n_words is not None else _env_int("TOPICS_TOP_N_WORDS", 5)
    )
    engine = get_engine()
    session_factory = get_session_factory(engine)
    with session_factory() as db:
        run_topics(
            db,
            target_date=args.date,
            window_days=window_days,
            min_cluster_size=min_cluster_size,
            n_components=n_components,
            top_n_words=top_n_words,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

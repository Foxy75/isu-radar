"""Offline unit and integration tests for nlp.sentiment."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from tokenizers import Tokenizer
from tokenizers.models import WordLevel
from tokenizers.pre_tokenizers import Whitespace

from nlp.sentiment import (
    OnnxSentimentClassifier,
    TfidfSentimentClassifier,
    main,
    run_sentiment,
)
from pipeline.models import Article, ArticleSentiment, Base, Source


class _FakeInput:
    def __init__(self, name: str) -> None:
        self.name = name


class _FakeInferenceSession:
    def get_inputs(self) -> list[_FakeInput]:
        return [_FakeInput("input_ids"), _FakeInput("attention_mask")]

    def run(self, _output_names: object, feeds: dict[str, np.ndarray]) -> list[np.ndarray]:
        batch_size = feeds["input_ids"].shape[0]
        logits = np.tile(np.array([[0.1, 0.2, 2.5]], dtype=np.float32), (batch_size, 1))
        return [logits]


def _make_tokenizer() -> Tokenizer:
    vocab = {"[UNK]": 0, "[PAD]": 1, "ekonomi": 2, "tumbuh": 3, "positif": 4}
    tok = Tokenizer(WordLevel(vocab=vocab, unk_token="[UNK]"))
    tok.pre_tokenizer = Whitespace()
    return tok


def test_onnx_sentiment_classifier_offline() -> None:
    clf = OnnxSentimentClassifier(
        session=_FakeInferenceSession(),
        tokenizer=_make_tokenizer(),
        id2label={0: "negative", 1: "neutral", 2: "positive"},
    )
    label, score = clf.predict_one("ekonomi tumbuh positif")
    assert label == "positive"
    assert 0.7 < score <= 1.0


def test_tfidf_sentiment_classifier_roundtrip(tmp_path: Path) -> None:
    texts = [
        "ekonomi tumbuh kuat dan positif",
        "investasi meningkat tajam",
        "harga turun dan rugi besar",
        "krisis memburuk dan defisit",
        "rapat berlangsung sesuai jadwal",
        "laporan rutin bulanan dirilis",
    ]
    labels = ["positive", "positive", "negative", "negative", "neutral", "neutral"]
    clf = TfidfSentimentClassifier().fit(texts, labels)
    model_path = clf.save(tmp_path / "tfidf.pkl")
    loaded = TfidfSentimentClassifier.load(model_path)
    label, score = loaded.predict_one("ekonomi tumbuh positif")
    assert label == "positive"
    assert 0.0 < score <= 1.0


def test_run_sentiment_persistence_and_idempotency() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    clf = OnnxSentimentClassifier(session=_FakeInferenceSession(), tokenizer=_make_tokenizer())

    with Session(engine) as session:
        src = Source(name="kompas", base_url="https://kompas.com")
        session.add(src)
        session.flush()
        session.add(
            Article(
                source_id=src.id,
                url="https://kompas.com/1",
                title="Ekonomi tumbuh",
                body="Pertumbuhan positif.",
                content_hash="hash1",
            )
        )
        session.commit()

        first = run_sentiment(session, clf, model_version="v1")
        second = run_sentiment(session, clf, model_version="v1")
        rows = list(session.scalars(select(ArticleSentiment)).all())

    assert first == 1
    assert second == 0
    assert len(rows) == 1
    assert rows[0].label == "positive"


def test_cli_smoke(tmp_path: Path, monkeypatch) -> None:
    texts = ["bagus sekali", "buruk sekali", "biasa saja"] * 2
    labels = ["positive", "negative", "neutral"] * 2
    pkl_path = TfidfSentimentClassifier().fit(texts, labels).save(tmp_path / "tfidf.pkl")

    db_path = tmp_path / "test.db"
    engine = create_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        src = Source(name="tempo", base_url="https://tempo.co")
        session.add(src)
        session.flush()
        session.add(
            Article(
                source_id=src.id,
                url="https://tempo.co/1",
                title="Berita bagus",
                body="bagus sekali",
                content_hash="hash-cli",
            )
        )
        session.commit()

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path}")
    rc = main(["--backend", "tfidf", "--model-dir", str(pkl_path), "--limit", "5"])
    assert rc == 0

"""Offline tests for ONNX embeddings and sequential subprocess runner."""

from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass
from typing import Any

import numpy as np
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from tokenizers import Tokenizer
from tokenizers.models import WordLevel
from tokenizers.pre_tokenizers import Whitespace

from nlp.embeddings import EMBEDDING_DIM, OnnxEmbedder, run_embeddings
from nlp.run import StageResult, run_pipeline
from pipeline.models import Article, ArticleEmbedding, Base, Source


@dataclass
class _InputMeta:
    name: str


class _FakeSession:
    def __init__(self, *, expect_token_type_ids: bool = False) -> None:
        self.expect_token_type_ids = expect_token_type_ids
        self.calls: list[dict[str, np.ndarray]] = []

    def get_inputs(self) -> list[_InputMeta]:
        names = ["input_ids", "attention_mask"]
        if self.expect_token_type_ids:
            names.append("token_type_ids")
        return [_InputMeta(name=n) for n in names]

    def run(self, _outputs: Any, feeds: dict[str, np.ndarray]) -> list[np.ndarray]:
        self.calls.append(feeds)
        batch_size, seq_len = feeds["input_ids"].shape
        hidden = np.zeros((batch_size, seq_len, EMBEDDING_DIM), dtype=np.float32)
        for b in range(batch_size):
            for t in range(seq_len):
                token_id = int(feeds["input_ids"][b, t])
                hidden[b, t, token_id % EMBEDDING_DIM] = float(token_id + 1)
        return [hidden]


def _make_tokenizer() -> Tokenizer:
    vocab = {
        "[UNK]": 0,
        "berita": 1,
        "ekonomi": 2,
        "indonesia": 3,
        "politik": 4,
    }
    tok = Tokenizer(WordLevel(vocab=vocab, unk_token="[UNK]"))
    tok.pre_tokenizer = Whitespace()
    return tok


def test_onnx_embedder_mean_pooling_l2_and_token_type_ids() -> None:
    tok = _make_tokenizer()
    sess_no_type = _FakeSession(expect_token_type_ids=False)
    embedder = OnnxEmbedder(session=sess_no_type, tokenizer=tok, batch_size=2)

    vecs = embedder.embed(["berita ekonomi", "politik", "indonesia berita ekonomi"])
    assert vecs.shape == (3, EMBEDDING_DIM)
    assert vecs.dtype == np.float32
    norms = np.linalg.norm(vecs, axis=1)
    np.testing.assert_allclose(norms, np.ones(3), atol=1e-5)
    assert len(sess_no_type.calls) == 2
    assert "token_type_ids" not in sess_no_type.calls[0]

    sess_with_type = _FakeSession(expect_token_type_ids=True)
    embedder2 = OnnxEmbedder(session=sess_with_type, tokenizer=tok, batch_size=4)
    vecs2 = embedder2.embed(["berita ekonomi"])
    assert vecs2.shape == (1, EMBEDDING_DIM)
    assert "token_type_ids" in sess_with_type.calls[0]


def test_run_embeddings_persists_and_is_idempotent() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionLocal: sessionmaker[Session] = sessionmaker(bind=engine, expire_on_commit=False)

    with SessionLocal() as db:
        src = Source(name="kompas", base_url="https://kompas.com")
        db.add(src)
        db.flush()
        db.add_all(
            [
                Article(
                    source_id=src.id,
                    url="https://kompas.com/1",
                    title="berita ekonomi",
                    body="indonesia",
                    content_hash="h1",
                ),
                Article(
                    source_id=src.id,
                    url="https://kompas.com/2",
                    title="politik",
                    body="berita",
                    content_hash="h2",
                ),
            ]
        )
        db.commit()

        embedder = OnnxEmbedder(
            session=_FakeSession(), tokenizer=_make_tokenizer(), batch_size=1
        )
        inserted = run_embeddings(db, embedder=embedder)
        assert inserted == 2

        rows = list(db.scalars(select(ArticleEmbedding)))
        assert len(rows) == 2
        assert len(rows[0].vector) == EMBEDDING_DIM
        assert rows[0].model_version == "v1"

        inserted_again = run_embeddings(db, embedder=embedder)
        assert inserted_again == 0


def test_run_pipeline_sequential_and_fail_fast(monkeypatch: pytest.MonkeyPatch) -> None:
    invoked: list[list[str]] = []

    def fake_run(cmd: list[str], check: bool = False) -> subprocess.CompletedProcess[str]:
        invoked.append(cmd)
        return subprocess.CompletedProcess(args=cmd, returncode=0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    results = run_pipeline(stages=["ner", "sentiment", "embeddings"], limit=5)
    assert len(results) == 3
    assert all(isinstance(r, StageResult) and r.returncode == 0 for r in results)
    assert invoked == [
        [sys.executable, "-m", "nlp.ner", "--limit", "5"],
        [sys.executable, "-m", "nlp.sentiment", "--limit", "5"],
        [sys.executable, "-m", "nlp.embeddings", "--limit", "5"],
    ]

    def fake_fail(cmd: list[str], check: bool = False) -> subprocess.CompletedProcess[str]:
        invoked.append(cmd)
        code = 2 if "nlp.sentiment" in cmd else 0
        return subprocess.CompletedProcess(args=cmd, returncode=code)

    invoked.clear()
    monkeypatch.setattr(subprocess, "run", fake_fail)
    with pytest.raises(RuntimeError, match="sentiment"):
        run_pipeline(stages=["ner", "sentiment", "embeddings"])
    assert len(invoked) == 2

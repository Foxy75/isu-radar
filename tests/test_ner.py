"""Offline tests for ONNX NER extraction, alias resolution, and DB persistence."""

from __future__ import annotations

from dataclasses import dataclass
from unittest.mock import patch

import numpy as np
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from tokenizers import Tokenizer
from tokenizers.models import WordPiece
from tokenizers.normalizers import Lowercase
from tokenizers.pre_tokenizers import Whitespace

from nlp.aliases import AliasResolver
from nlp.ner import DEFAULT_ID2LABEL, OnnxNerExtractor, main, run_ner
from pipeline.models import Article, ArticleEntity, Base, Entity, EntityAlias, Source


@dataclass
class _MockInput:
    name: str


class _MockInferenceSession:
    def __init__(self, label_by_token: dict[str, str]) -> None:
        self._label_by_token = label_by_token
        self._label_to_id = {v: k for k, v in DEFAULT_ID2LABEL.items()}
        self._tokenizer_vocab_inv: dict[int, str] = {}

    def bind_vocab(self, vocab: dict[str, int]) -> None:
        self._tokenizer_vocab_inv = {idx: tok for tok, idx in vocab.items()}

    def get_inputs(self) -> list[_MockInput]:
        return [_MockInput("input_ids"), _MockInput("attention_mask")]

    def run(self, _output_names: object, feed: dict[str, np.ndarray]) -> list[np.ndarray]:
        input_ids = feed["input_ids"][0].tolist()
        num_labels = len(DEFAULT_ID2LABEL)
        logits = np.zeros((1, len(input_ids), num_labels), dtype=np.float32)
        for pos, tok_id in enumerate(input_ids):
            tok = self._tokenizer_vocab_inv.get(int(tok_id), "[UNK]")
            label = self._label_by_token.get(tok, "O")
            logits[0, pos, self._label_to_id[label]] = 10.0
        return [logits]


def _build_test_tokenizer() -> Tokenizer:
    vocab = {
        "[UNK]": 0,
        "joko": 1,
        "##wi": 2,
        "ke": 3,
        "kemen": 4,
        "##keu": 5,
        "di": 6,
        "jak": 7,
        "##arta": 8,
        "dan": 9,
        "prabowo": 10,
    }
    tok = Tokenizer(WordPiece(vocab=vocab, unk_token="[UNK]"))
    tok.normalizer = Lowercase()
    tok.pre_tokenizer = Whitespace()
    return tok


def test_bio_subword_merging() -> None:
    tokenizer = _build_test_tokenizer()
    mock_session = _MockInferenceSession(
        {
            "joko": "B-PER",
            "##wi": "I-PER",
            "kemen": "B-ORG",
            "##keu": "I-ORG",
            "jak": "B-LOC",
            "##arta": "I-LOC",
        }
    )
    mock_session.bind_vocab(tokenizer.get_vocab())
    extractor = OnnxNerExtractor(session=mock_session, tokenizer=tokenizer)

    entities = extractor.extract("Jokowi ke Kemenkeu di Jakarta")
    assert entities == [("jokowi", "PER"), ("kemenkeu", "ORG"), ("jakarta", "LOC")]


def test_alias_canonicalization() -> None:
    resolver = AliasResolver()
    assert resolver.resolve("jokowi", "PER") == ("Joko Widodo", "PER")
    assert resolver.resolve("Kemenkeu", "ORG") == ("Kementerian Keuangan", "ORG")
    assert resolver.resolve("DKI Jakarta", "LOC") == ("Jakarta", "LOC")
    assert resolver.resolve("  Entitas   Baru  ", "ORG") == ("Entitas Baru", "ORG")


def test_db_persistence_and_idempotency() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    tokenizer = _build_test_tokenizer()
    mock_session = _MockInferenceSession(
        {
            "joko": "B-PER",
            "##wi": "I-PER",
            "kemen": "B-ORG",
            "##keu": "I-ORG",
        }
    )
    mock_session.bind_vocab(tokenizer.get_vocab())
    extractor = OnnxNerExtractor(session=mock_session, tokenizer=tokenizer)

    with Session(engine) as db:
        src = Source(name="kompas", base_url="https://kompas.com")
        db.add(src)
        db.flush()
        db.add(
            Article(
                source_id=src.id,
                url="https://kompas.com/1",
                title="Jokowi ke Kemenkeu",
                body="Jokowi dan Kemenkeu",
                content_hash="hash1",
            )
        )
        db.commit()

        first_count = run_ner(db, extractor)
        assert first_count == 1
        second_count = run_ner(db, extractor)
        assert second_count == 0

        entities = db.execute(select(Entity)).scalars().all()
        aliases = db.execute(select(EntityAlias)).scalars().all()
        mentions = db.execute(select(ArticleEntity)).scalars().all()
        assert len(entities) == 2
        assert len(aliases) == 2
        assert {m.count for m in mentions} == {2}


def test_cli_smoke() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    tokenizer = _build_test_tokenizer()
    mock_session = _MockInferenceSession({"prabowo": "B-PER"})
    mock_session.bind_vocab(tokenizer.get_vocab())

    with (
        patch("nlp.ner.OnnxNerExtractor", return_value=OnnxNerExtractor(session=mock_session, tokenizer=tokenizer)),
        patch("nlp.ner.get_engine", return_value=engine),
    ):
        exit_code = main(["--limit", "5"])
    assert exit_code == 0

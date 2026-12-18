"""INT8 ONNX NER extractor and article entity persistence pipeline."""

from __future__ import annotations

import argparse
import json
import os
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import onnxruntime as ort
from huggingface_hub import snapshot_download
from sqlalchemy import select
from sqlalchemy.orm import Session
from tokenizers import Tokenizer

from nlp.aliases import (
    AliasResolver,
    clean_mention,
    upsert_entity,
    upsert_entity_alias,
)
from pipeline.db import get_engine, get_session_factory
from pipeline.models import Article, ArticleEntity

DEFAULT_HF_REPO = "cahya/bert-base-indonesian-NER"
DEFAULT_MODEL_VERSION = "ner-onnx-int8-v1"
ALLOWED_ENTITY_TYPES = {"PER", "ORG", "LOC"}
DEFAULT_ID2LABEL: dict[int, str] = {
    0: "O",
    1: "B-PER",
    2: "I-PER",
    3: "B-ORG",
    4: "I-ORG",
    5: "B-LOC",
    6: "I-LOC",
}


def _resolve_model_dir(model_dir: str | Path | None, hf_repo: str | None) -> Path:
    local_dir = model_dir or os.getenv("NER_MODEL_DIR")
    if local_dir:
        return Path(local_dir)
    repo = hf_repo or os.getenv("NER_ONNX_REPO") or DEFAULT_HF_REPO
    downloaded = snapshot_download(repo_id=repo)
    return Path(downloaded)


def _find_onnx_file(model_path: Path) -> Path:
    onnx_files = sorted(model_path.glob("*.onnx"))
    if not onnx_files:
        raise FileNotFoundError(f"No .onnx model file found in {model_path}")
    for candidate in onnx_files:
        if "int8" in candidate.name.lower():
            return candidate
    return onnx_files[0]


def _load_id2label(model_path: Path) -> dict[int, str]:
    config_path = model_path / "config.json"
    if not config_path.exists():
        return dict(DEFAULT_ID2LABEL)
    config = json.loads(config_path.read_text(encoding="utf-8"))
    raw = config.get("id2label")
    if not isinstance(raw, dict):
        return dict(DEFAULT_ID2LABEL)
    return {int(k): str(v) for k, v in raw.items()}


def _decode_bio_tokens(tokens: list[str], labels: list[str]) -> list[tuple[str, str]]:
    """Merge WordPiece subwords (##) and decode BIO spans into (mention, type)."""
    spans: list[tuple[str, str]] = []
    current_pieces: list[str] = []
    current_type: str | None = None

    def flush() -> None:
        nonlocal current_pieces, current_type
        if current_pieces and current_type in ALLOWED_ENTITY_TYPES:
            mention = clean_mention(" ".join(current_pieces))
            if mention:
                spans.append((mention, current_type))
        current_pieces = []
        current_type = None

    for token, label in zip(tokens, labels, strict=False):
        if token in {"[CLS]", "[SEP]", "[PAD]", "<s>", "</s>", "<pad>"}:
            flush()
            continue

        is_subword = token.startswith("##")
        piece = token[2:] if is_subword else token

        if label == "O" or "-" not in label:
            if is_subword and current_pieces:
                current_pieces[-1] += piece
            else:
                flush()
            continue

        prefix, ent_type = label.split("-", 1)
        ent_type = ent_type.upper()
        if ent_type not in ALLOWED_ENTITY_TYPES:
            flush()
            continue

        if is_subword and current_pieces and current_type == ent_type:
            current_pieces[-1] += piece
        elif prefix == "I" and current_pieces and current_type == ent_type:
            current_pieces.append(piece)
        else:
            flush()
            current_pieces = [piece]
            current_type = ent_type

    flush()
    return spans


class OnnxNerExtractor:
    """Extract PER/ORG/LOC entities using an ONNX Runtime NER model."""

    def __init__(
        self,
        session: Any = None,
        tokenizer: Any = None,
        id2label: dict[int, str] | None = None,
        model_dir: str | Path | None = None,
        hf_repo: str | None = None,
        max_length: int = 512,
    ) -> None:
        self.max_length = min(max_length, 512)
        if session is not None and tokenizer is not None:
            self.session = session
            self.tokenizer = tokenizer
            self.id2label = id2label or dict(DEFAULT_ID2LABEL)
            return

        resolved_dir = _resolve_model_dir(model_dir, hf_repo)
        self.tokenizer = tokenizer or Tokenizer.from_file(str(resolved_dir / "tokenizer.json"))
        self.id2label = id2label or _load_id2label(resolved_dir)
        if session is not None:
            self.session = session
        else:
            onnx_file = _find_onnx_file(resolved_dir)
            self.session = ort.InferenceSession(
                str(onnx_file), providers=["CPUExecutionProvider"]
            )

    def _predict_chunk(self, ids: list[int], attention_mask: list[int], tokens: list[str]) -> list[tuple[str, str]]:
        input_names = {inp.name for inp in self.session.get_inputs()}
        feed: dict[str, np.ndarray] = {
            "input_ids": np.array([ids], dtype=np.int64),
        }
        if "attention_mask" in input_names:
            feed["attention_mask"] = np.array([attention_mask], dtype=np.int64)
        if "token_type_ids" in input_names:
            feed["token_type_ids"] = np.zeros((1, len(ids)), dtype=np.int64)

        logits = self.session.run(None, feed)[0][0]
        pred_ids = np.argmax(logits, axis=-1).tolist()
        labels = [self.id2label.get(int(idx), "O") for idx in pred_ids]
        return _decode_bio_tokens(tokens, labels)

    def extract(self, text: str) -> list[tuple[str, str]]:
        """Extract (mention_text, entity_type) pairs from text."""
        cleaned = clean_mention(text)
        if not cleaned:
            return []

        encoding = self.tokenizer.encode(cleaned)
        ids = list(encoding.ids)
        attention_mask = list(encoding.attention_mask)
        tokens = list(encoding.tokens)
        if not ids:
            return []

        results: list[tuple[str, str]] = []
        for start in range(0, len(ids), self.max_length):
            end = start + self.max_length
            results.extend(
                self._predict_chunk(
                    ids[start:end],
                    attention_mask[start:end],
                    tokens[start:end],
                )
            )
        return results


def run_ner(
    session: Session,
    extractor: OnnxNerExtractor,
    resolver: AliasResolver | None = None,
    limit: int | None = None,
) -> int:
    """Run NER on articles lacking ArticleEntity rows and persist results."""
    active_resolver = resolver or AliasResolver()
    stmt = (
        select(Article)
        .where(~Article.entity_mentions.any())
        .order_by(Article.id)
    )
    if limit is not None:
        stmt = stmt.limit(limit)

    articles = session.execute(stmt).scalars().all()
    processed = 0
    for article in articles:
        text = f"{article.title or ''}\n{article.body or ''}".strip()
        mentions = extractor.extract(text)
        counts: Counter[tuple[str, str, str]] = Counter()
        for mention_text, ent_type in mentions:
            canonical_name, resolved_type = active_resolver.resolve(mention_text, ent_type)
            if canonical_name:
                counts[(canonical_name, resolved_type, mention_text)] += 1

        for (canonical_name, resolved_type, mention_text), count in counts.items():
            entity = upsert_entity(session, canonical_name, resolved_type)
            upsert_entity_alias(session, entity.id, mention_text)
            existing = session.execute(
                select(ArticleEntity).where(
                    ArticleEntity.article_id == article.id,
                    ArticleEntity.entity_id == entity.id,
                    ArticleEntity.mention_text == mention_text,
                )
            ).scalar_one_or_none()
            if existing is None:
                session.add(
                    ArticleEntity(
                        article_id=article.id,
                        entity_id=entity.id,
                        mention_text=mention_text,
                        count=count,
                    )
                )
            else:
                existing.count = count
        processed += 1

    session.commit()
    return processed


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for running NER over unprocessed articles."""
    parser = argparse.ArgumentParser(description="Run INT8 ONNX NER on articles.")
    parser.add_argument("--limit", type=int, default=None, help="Max articles to process")
    parser.add_argument("--hf-repo", type=str, default=None, help="HuggingFace repo ID")
    parser.add_argument("--model-dir", type=str, default=None, help="Local ONNX model directory")
    parser.add_argument("--model-version", type=str, default=DEFAULT_MODEL_VERSION, help="Model version tag")
    args = parser.parse_args(argv)

    extractor = OnnxNerExtractor(model_dir=args.model_dir, hf_repo=args.hf_repo)
    resolver = AliasResolver()
    engine = get_engine()
    session_factory = get_session_factory(engine)
    with session_factory() as session:
        processed = run_ner(session, extractor, resolver=resolver, limit=args.limit)
    print(f"Processed {processed} articles (model={args.model_version}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

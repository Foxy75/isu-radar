"""INT8 ONNX dense embedding stage for IsuRadar articles."""

from __future__ import annotations

import argparse
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from pipeline.db import get_engine, get_session_factory
from pipeline.models import Article, ArticleEmbedding

EMBEDDING_DIM = 384
DEFAULT_MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
DEFAULT_MODEL_VERSION = "v1"
DEFAULT_BATCH_SIZE = 16


def _resolve_model_files(
    hf_repo: str,
    model_dir: str | Path | None = None,
) -> tuple[Path, Path]:
    """Return (onnx_model_path, tokenizer_json_path) from local dir or HF Hub."""
    local_dir = model_dir or os.getenv("EMBED_MODEL_DIR")
    if local_dir:
        base = Path(local_dir)
        onnx_candidates = [
            base / "model_quantized.onnx",
            base / "onnx" / "model_quantized.onnx",
            base / "model.onnx",
            base / "onnx" / "model.onnx",
        ]
        onnx_path = next((p for p in onnx_candidates if p.is_file()), None)
        tok_path = base / "tokenizer.json"
        if onnx_path is None or not tok_path.is_file():
            raise FileNotFoundError(
                f"Missing ONNX model or tokenizer.json in {base}"
            )
        return onnx_path, tok_path

    from huggingface_hub import hf_hub_download
    from huggingface_hub.errors import EntryNotFoundError

    repo_id = os.getenv("EMBED_ONNX_REPO") or hf_repo
    try:
        onnx_file = hf_hub_download(repo_id=repo_id, filename="onnx/model_quantized.onnx")
    except (EntryNotFoundError, OSError):
        onnx_file = hf_hub_download(repo_id=repo_id, filename="onnx/model.onnx")
    tok_file = hf_hub_download(repo_id=repo_id, filename="tokenizer.json")
    return Path(onnx_file), Path(tok_file)


def _env_int(key: str, default: int) -> int:
    raw = os.getenv(key)
    if raw is None or not str(raw).strip():
        return default
    try:
        return int(str(raw).strip())
    except ValueError:
        return default


def _pad_encodings(encodings: list[Any]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Pad tokenizers.Encoding objects into int64 (B, T) arrays."""
    max_len = max((len(enc.ids) for enc in encodings), default=0)
    batch_size = len(encodings)
    input_ids = np.zeros((batch_size, max_len), dtype=np.int64)
    attention_mask = np.zeros((batch_size, max_len), dtype=np.int64)
    token_type_ids = np.zeros((batch_size, max_len), dtype=np.int64)
    for i, enc in enumerate(encodings):
        n = len(enc.ids)
        if n == 0:
            continue
        input_ids[i, :n] = enc.ids
        attention_mask[i, :n] = enc.attention_mask
        if getattr(enc, "type_ids", None):
            token_type_ids[i, :n] = enc.type_ids
    return input_ids, attention_mask, token_type_ids


class OnnxEmbedder:
    """ONNX Runtime embedder using attention-weighted mean pooling and L2 norm."""

    def __init__(
        self,
        session: Any | None = None,
        tokenizer: Any | None = None,
        *,
        model_name: str = DEFAULT_MODEL_NAME,
        model_dir: str | Path | None = None,
        batch_size: int | None = None,
    ) -> None:
        if batch_size is None:
            batch_size = _env_int("EMBED_BATCH_SIZE", DEFAULT_BATCH_SIZE)
        if batch_size < 1:
            raise ValueError("batch_size must be >= 1")
        self.model_name = model_name
        self.batch_size = batch_size

        if session is None or tokenizer is None:
            onnx_path, tok_path = _resolve_model_files(model_name, model_dir=model_dir)
            if session is None:
                import onnxruntime as ort

                session = ort.InferenceSession(
                    str(onnx_path), providers=["CPUExecutionProvider"]
                )
            if tokenizer is None:
                from tokenizers import Tokenizer

                tokenizer = Tokenizer.from_file(str(tok_path))

        self.session = session
        self.tokenizer = tokenizer
        self._expected_inputs = {inp.name for inp in self.session.get_inputs()}

    def embed(self, texts: Sequence[str]) -> np.ndarray:
        """Encode texts into L2-normalized float32 embeddings of shape (N, 384)."""
        if not texts:
            return np.empty((0, EMBEDDING_DIM), dtype=np.float32)

        batches: list[np.ndarray] = []
        for start in range(0, len(texts), self.batch_size):
            chunk = list(texts[start : start + self.batch_size])
            encodings = self.tokenizer.encode_batch(chunk)
            input_ids, attention_mask, token_type_ids = _pad_encodings(encodings)

            feeds: dict[str, np.ndarray] = {
                "input_ids": input_ids,
                "attention_mask": attention_mask,
            }
            if "token_type_ids" in self._expected_inputs:
                feeds["token_type_ids"] = token_type_ids

            last_hidden_state = np.asarray(
                self.session.run(None, feeds)[0], dtype=np.float32
            )
            mask = attention_mask[..., None].astype(np.float32)
            summed = (last_hidden_state * mask).sum(axis=1)
            counts = np.clip(mask.sum(axis=1), a_min=1e-9, a_max=None)
            pooled = summed / counts

            norms = np.clip(
                np.linalg.norm(pooled, axis=1, keepdims=True), a_min=1e-12, a_max=None
            )
            batches.append((pooled / norms).astype(np.float32))

        return np.vstack(batches).astype(np.float32)


def _article_text(article: Article) -> str:
    parts = [p.strip() for p in (article.title, article.body) if p and p.strip()]
    return "\n".join(parts)


def run_embeddings(
    db_session: Session,
    embedder: OnnxEmbedder | None = None,
    *,
    limit: int | None = None,
    batch_size: int | None = None,
    model_name: str = DEFAULT_MODEL_NAME,
    model_version: str = DEFAULT_MODEL_VERSION,
) -> int:
    """Compute and persist embeddings for articles missing ArticleEmbedding rows."""
    stmt = (
        select(Article)
        .outerjoin(ArticleEmbedding, ArticleEmbedding.article_id == Article.id)
        .where(ArticleEmbedding.id.is_(None))
        .order_by(Article.id)
    )
    if limit is not None:
        stmt = stmt.limit(limit)

    articles = list(db_session.scalars(stmt))
    if not articles:
        return 0

    active_embedder = embedder or OnnxEmbedder(
        model_name=model_name, batch_size=batch_size
    )
    texts = [_article_text(a) for a in articles]
    vectors = active_embedder.embed(texts)

    for article, vec in zip(articles, vectors, strict=True):
        db_session.add(
            ArticleEmbedding(
                article_id=article.id,
                vector=vec.tolist(),
                model_name=active_embedder.model_name,
                model_version=model_version,
            )
        )
    db_session.commit()
    return len(articles)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run ONNX article embeddings.")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--batch-size", type=int, default=None)
    parser.add_argument("--hf-repo", type=str, default=DEFAULT_MODEL_NAME)
    parser.add_argument("--model-dir", type=str, default=None)
    parser.add_argument("--model-version", type=str, default=DEFAULT_MODEL_VERSION)
    args = parser.parse_args(argv)

    embedder = OnnxEmbedder(
        model_name=args.hf_repo,
        model_dir=args.model_dir,
        batch_size=args.batch_size,
    )
    engine = get_engine()
    session_factory = get_session_factory(engine)
    with session_factory() as db_session:
        count = run_embeddings(
            db_session,
            embedder=embedder,
            limit=args.limit,
            batch_size=args.batch_size,
            model_name=args.hf_repo,
            model_version=args.model_version,
        )
    print(f"Embedded {count} articles.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

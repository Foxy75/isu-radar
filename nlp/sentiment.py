"""Indonesian news sentiment classification (INT8 ONNX and TF-IDF baseline)."""

from __future__ import annotations

import argparse
import json
import os
import pickle
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import onnxruntime as ort
from huggingface_hub import hf_hub_download
from huggingface_hub.errors import EntryNotFoundError
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sqlalchemy import select
from sqlalchemy.orm import Session
from tokenizers import Tokenizer

from pipeline.db import get_engine, get_session_factory
from pipeline.models import Article, ArticleSentiment

DEFAULT_LABELS: tuple[str, ...] = ("negative", "neutral", "positive")
DEFAULT_ID2LABEL: dict[int, str] = {0: "negative", 1: "neutral", 2: "positive"}
DEFAULT_ONNX_REPO = os.getenv("SENTIMENT_ONNX_REPO", "")
DEFAULT_BATCH_SIZE = 32
MAX_TOKENS = 512


def _env_int(key: str, default: int) -> int:
    raw = os.getenv(key)
    if raw is None or not str(raw).strip():
        return default
    try:
        return int(str(raw).strip())
    except ValueError:
        return default


def _softmax(logits: np.ndarray) -> np.ndarray:
    shifted = logits - np.max(logits, axis=-1, keepdims=True)
    exp = np.exp(shifted)
    return exp / np.sum(exp, axis=-1, keepdims=True)


def _normalize_id2label(raw: dict[Any, str] | None) -> dict[int, str]:
    if not raw:
        return dict(DEFAULT_ID2LABEL)
    return {int(k): str(v).lower() for k, v in raw.items()}


class OnnxSentimentClassifier:
    """3-class sentiment classifier backed by ONNX Runtime and tokenizers."""

    def __init__(
        self,
        model_dir: str | Path | None = None,
        hf_repo: str | None = None,
        session: ort.InferenceSession | None = None,
        tokenizer: Tokenizer | None = None,
        id2label: dict[int, str] | None = None,
        model_name: str | None = None,
        max_length: int = MAX_TOKENS,
    ) -> None:
        self.max_length = min(max_length, MAX_TOKENS)
        runtime_repo = os.getenv("SENTIMENT_ONNX_REPO") or DEFAULT_ONNX_REPO
        self.hf_repo = hf_repo if hf_repo is not None else runtime_repo
        local_dir = model_dir or os.getenv("SENTIMENT_MODEL_DIR")
        self.model_dir = Path(local_dir) if local_dir else None
        self.model_name = model_name or self.hf_repo or (str(self.model_dir) if self.model_dir else "onnx-sentiment")

        if session is not None and tokenizer is not None:
            self.session = session
            self.tokenizer = tokenizer
            self.id2label = _normalize_id2label(id2label)
        else:
            onnx_path, tok_path, cfg_path = self._resolve_artifacts()
            self.session = session or ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
            self.tokenizer = tokenizer or Tokenizer.from_file(str(tok_path))
            loaded_id2label = id2label
            if loaded_id2label is None and cfg_path and cfg_path.exists():
                cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
                loaded_id2label = cfg.get("id2label")
            self.id2label = _normalize_id2label(loaded_id2label)

        self.tokenizer.enable_truncation(max_length=self.max_length)
        self.tokenizer.enable_padding(length=None)
        self._input_names = {inp.name for inp in self.session.get_inputs()}

    def _resolve_artifacts(self) -> tuple[Path, Path, Path | None]:
        if self.model_dir is not None:
            onnx_path = self.model_dir / "model_quantized.onnx"
            if not onnx_path.exists():
                onnx_path = self.model_dir / "model.onnx"
            tok_path = self.model_dir / "tokenizer.json"
            cfg_path = self.model_dir / "config.json"
            return onnx_path, tok_path, cfg_path if cfg_path.exists() else None

        if not self.hf_repo:
            raise ValueError("Provide model_dir, hf_repo, or SENTIMENT_ONNX_REPO.")

        try:
            onnx_file = hf_hub_download(repo_id=self.hf_repo, filename="model_quantized.onnx")
        except (EntryNotFoundError, OSError):
            onnx_file = hf_hub_download(repo_id=self.hf_repo, filename="model.onnx")
        tok_file = hf_hub_download(repo_id=self.hf_repo, filename="tokenizer.json")
        try:
            cfg_file: Path | None = Path(hf_hub_download(repo_id=self.hf_repo, filename="config.json"))
        except (EntryNotFoundError, OSError):
            cfg_file = None
        return Path(onnx_file), Path(tok_file), cfg_file

    def predict(self, texts: Sequence[str]) -> list[tuple[str, float]]:
        if not texts:
            return []
        encodings = self.tokenizer.encode_batch(list(texts))
        input_ids = np.array([enc.ids for enc in encodings], dtype=np.int64)
        attention_mask = np.array([enc.attention_mask for enc in encodings], dtype=np.int64)

        feeds: dict[str, np.ndarray] = {
            "input_ids": input_ids,
            "attention_mask": attention_mask,
        }
        if "token_type_ids" in self._input_names:
            feeds["token_type_ids"] = np.array([enc.type_ids for enc in encodings], dtype=np.int64)

        logits = self.session.run(None, feeds)[0]
        probs = _softmax(np.asarray(logits, dtype=np.float64))
        results: list[tuple[str, float]] = []
        for row in probs:
            idx = int(np.argmax(row))
            results.append((self.id2label.get(idx, str(idx)), float(row[idx])))
        return results

    def predict_one(self, text: str) -> tuple[str, float]:
        return self.predict([text])[0]


class TfidfSentimentClassifier:
    """Baseline TF-IDF + LogisticRegression sentiment classifier."""

    def __init__(self, max_features: int = 20000, ngram_range: tuple[int, int] = (1, 2)) -> None:
        self.model_name = "tfidf-logreg"
        self.pipeline = Pipeline([
            ("tfidf", TfidfVectorizer(max_features=max_features, ngram_range=ngram_range)),
            ("clf", LogisticRegression(max_iter=1000, class_weight="balanced")),
        ])

    def fit(self, texts: Sequence[str], labels: Sequence[str]) -> TfidfSentimentClassifier:
        self.pipeline.fit(list(texts), list(labels))
        return self

    def predict(self, texts: Sequence[str]) -> list[tuple[str, float]]:
        if not texts:
            return []
        probs = self.pipeline.predict_proba(list(texts))
        classes = list(self.pipeline.classes_)
        results: list[tuple[str, float]] = []
        for row in probs:
            idx = int(np.argmax(row))
            results.append((str(classes[idx]), float(row[idx])))
        return results

    def predict_one(self, text: str) -> tuple[str, float]:
        return self.predict([text])[0]

    def save(self, path: str | Path) -> Path:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("wb") as f:
            pickle.dump(self.pipeline, f)
        return out

    @classmethod
    def load(cls, path: str | Path) -> TfidfSentimentClassifier:
        obj = cls()
        with Path(path).open("rb") as f:
            obj.pipeline = pickle.load(f)
        return obj


def _article_text(article: Article) -> str:
    parts = [p.strip() for p in (article.title, article.body) if p and p.strip()]
    return "\n".join(parts)


def run_sentiment(
    session: Session,
    classifier: OnnxSentimentClassifier | TfidfSentimentClassifier,
    model_version: str = "v1",
    limit: int | None = None,
    batch_size: int | None = None,
) -> int:
    """Score articles lacking ArticleSentiment rows and persist results."""
    if batch_size is None:
        batch_size = _env_int("SENTIMENT_BATCH_SIZE", DEFAULT_BATCH_SIZE)
    stmt = (
        select(Article)
        .outerjoin(ArticleSentiment, ArticleSentiment.article_id == Article.id)
        .where(ArticleSentiment.id.is_(None))
        .order_by(Article.id.asc())
    )
    if limit is not None:
        stmt = stmt.limit(limit)

    articles = list(session.scalars(stmt).all())
    if not articles:
        return 0

    model_name = getattr(classifier, "model_name", type(classifier).__name__)
    scored = 0
    for start in range(0, len(articles), batch_size):
        batch = articles[start : start + batch_size]
        texts = [_article_text(a) for a in batch]
        preds = classifier.predict(texts)
        for article, (label, score) in zip(batch, preds, strict=True):
            session.add(
                ArticleSentiment(
                    article_id=article.id,
                    label=label,
                    score=score,
                    model_name=model_name,
                    model_version=model_version,
                )
            )
            scored += 1
    session.commit()
    return scored


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run sentiment classification on unscored articles.")
    parser.add_argument("--limit", type=int, default=None, help="Max articles to score")
    parser.add_argument("--hf-repo", type=str, default=None, help="Hugging Face repo with ONNX model")
    parser.add_argument("--model-dir", type=str, default=None, help="Local directory with ONNX or TF-IDF model")
    parser.add_argument("--model-version", type=str, default="v1", help="Model version tag")
    parser.add_argument("--backend", choices=["onnx", "tfidf"], default=None, help="Classifier backend (env SENTIMENT_BACKEND)")
    parser.add_argument("--batch-size", type=int, default=None, help="Articles per batch (env SENTIMENT_BATCH_SIZE)")
    return parser


def main(argv: Iterable[str] | None = None) -> int:
    args = _build_parser().parse_args(list(argv) if argv is not None else None)
    backend = args.backend or (os.getenv("SENTIMENT_BACKEND") or "onnx").strip().lower()
    if backend == "onnx":
        classifier: OnnxSentimentClassifier | TfidfSentimentClassifier = OnnxSentimentClassifier(
            model_dir=args.model_dir,
            hf_repo=args.hf_repo,
        )
    else:
        local_dir = args.model_dir or os.getenv("SENTIMENT_MODEL_DIR")
        if not local_dir:
            raise ValueError("--model-dir is required for tfidf backend (path to .pkl).")
        classifier = TfidfSentimentClassifier.load(local_dir)

    engine = get_engine()
    session_factory = get_session_factory(engine)
    with session_factory() as session:
        count = run_sentiment(
            session,
            classifier,
            model_version=args.model_version,
            limit=args.limit,
            batch_size=args.batch_size,
        )
    print(f"Scored {count} articles")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

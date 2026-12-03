"""Colab T4 3-way Indonesian news sentiment evaluation and INT8 ONNX export.

Run in Google Colab with GPU (T4):
    pip install -q transformers datasets accelerate scikit-learn onnxruntime optimum huggingface_hub
    python scripts/colab_sentiment_eval.py --csv data/sentiment_labeled.csv --output-dir artifacts/sentiment
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix, f1_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline

LABELS = ["negative", "neutral", "positive"]
LABEL2ID = {label: i for i, label in enumerate(LABELS)}
ID2LABEL = {i: label for i, label in enumerate(LABELS)}


def load_dataset(csv_path: Path) -> tuple[list[str], list[str]]:
    texts: list[str] = []
    labels: list[str] = []
    with csv_path.open("r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            text = (row.get("text") or "").strip()
            label = (row.get("label") or "").strip().lower()
            if text and label in LABEL2ID:
                texts.append(text)
                labels.append(label)
    if not (300 <= len(texts) <= 500):
        print(f"Warning: expected 300-500 rows, got {len(texts)}")
    return texts, labels


def eval_tfidf(x_train: list[str], y_train: list[str], x_test: list[str], y_test: list[str]) -> dict:
    pipe = Pipeline([
        ("tfidf", TfidfVectorizer(max_features=20000, ngram_range=(1, 2))),
        ("clf", LogisticRegression(max_iter=1000, class_weight="balanced")),
    ])
    pipe.fit(x_train, y_train)
    preds = pipe.predict(x_test)
    return {
        "macro_f1": float(f1_score(y_test, preds, labels=LABELS, average="macro")),
        "confusion_matrix": confusion_matrix(y_test, preds, labels=LABELS).tolist(),
    }


def eval_pretrained_indonesian_sentiment(x_test: list[str], y_test: list[str]) -> dict:
    from transformers import pipeline

    clf = pipeline("sentiment-analysis", model="taufiqdp/indonesian-sentiment", truncation=True, max_length=512)
    raw_preds = clf(x_test, batch_size=16)
    label_map = {"positif": "positive", "netral": "neutral", "negatif": "negative"}
    preds = [label_map.get(p["label"].lower(), p["label"].lower()) for p in raw_preds]
    return {
        "macro_f1": float(f1_score(y_test, preds, labels=LABELS, average="macro")),
        "confusion_matrix": confusion_matrix(y_test, preds, labels=LABELS).tolist(),
    }


def train_and_export_indobert(
    x_train: list[str],
    y_train: list[str],
    x_test: list[str],
    y_test: list[str],
    output_dir: Path,
    epochs: int = 3,
) -> dict:
    import torch
    from onnxruntime.quantization import QuantType, quantize_dynamic
    from torch.utils.data import Dataset
    from transformers import (
        AutoModelForSequenceClassification,
        AutoTokenizer,
        Trainer,
        TrainingArguments,
    )

    base_model = "indolem/indobert-base-uncased"
    tokenizer = AutoTokenizer.from_pretrained(base_model)
    model = AutoModelForSequenceClassification.from_pretrained(
        base_model, num_labels=len(LABELS), id2label=ID2LABEL, label2id=LABEL2ID
    )

    class _TextDS(Dataset):
        def __init__(self, texts: list[str], labels: list[str]) -> None:
            self.enc = tokenizer(texts, truncation=True, padding=True, max_length=512)
            self.labels = [LABEL2ID[y] for y in labels]

        def __len__(self) -> int:
            return len(self.labels)

        def __getitem__(self, idx: int) -> dict:
            item = {k: torch.tensor(v[idx]) for k, v in self.enc.items()}
            item["labels"] = torch.tensor(self.labels[idx])
            return item

    train_ds = _TextDS(x_train, y_train)
    test_ds = _TextDS(x_test, y_test)

    train_dir = output_dir / "indobert_ft"
    args = TrainingArguments(
        output_dir=str(train_dir),
        num_train_epochs=epochs,
        per_device_train_batch_size=16,
        per_device_eval_batch_size=32,
        learning_rate=2e-5,
        eval_strategy="epoch",
        save_strategy="no",
        fp16=torch.cuda.is_available(),
        report_to="none",
    )
    trainer = Trainer(model=model, args=args, train_dataset=train_ds, eval_dataset=test_ds)
    trainer.train()

    raw = trainer.predict(test_ds)
    pred_ids = np.argmax(raw.predictions, axis=-1)
    preds = [ID2LABEL[int(i)] for i in pred_ids]
    metrics = {
        "macro_f1": float(f1_score(y_test, preds, labels=LABELS, average="macro")),
        "confusion_matrix": confusion_matrix(y_test, preds, labels=LABELS).tolist(),
    }

    onnx_dir = output_dir / "onnx"
    onnx_dir.mkdir(parents=True, exist_ok=True)
    fp32_path = onnx_dir / "model.onnx"
    int8_path = onnx_dir / "model_quantized.onnx"

    model.eval().cpu()
    dummy = tokenizer("contoh berita indonesia", return_tensors="pt", max_length=512, truncation=True)
    torch.onnx.export(
        model,
        (dummy["input_ids"], dummy["attention_mask"]),
        str(fp32_path),
        input_names=["input_ids", "attention_mask"],
        output_names=["logits"],
        dynamic_axes={
            "input_ids": {0: "batch", 1: "seq"},
            "attention_mask": {0: "batch", 1: "seq"},
            "logits": {0: "batch"},
        },
        opset_version=14,
    )
    quantize_dynamic(str(fp32_path), str(int8_path), weight_type=QuantType.QInt8)
    tokenizer.save_pretrained(str(onnx_dir))
    model.config.save_pretrained(str(onnx_dir))
    return metrics


def main() -> None:
    parser = argparse.ArgumentParser(description="3-way sentiment eval + INT8 ONNX export.")
    parser.add_argument("--csv", type=Path, required=True, help="Labeled CSV with text,label columns")
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/sentiment"))
    parser.add_argument("--upload-repo", type=str, default=None, help="Optional HF Hub repo to upload ONNX")
    args = parser.parse_args()

    texts, labels = load_dataset(args.csv)
    x_train, x_test, y_train, y_test = train_test_split(
        texts, labels, test_size=0.2, random_state=42, stratify=labels
    )

    results = {
        "dataset_size": len(texts),
        "labels": LABELS,
        "tfidf_logreg": eval_tfidf(x_train, y_train, x_test, y_test),
        "taufiqdp_indonesian_sentiment": eval_pretrained_indonesian_sentiment(x_test, y_test),
        "indobert_finetuned": train_and_export_indobert(x_train, y_train, x_test, y_test, args.output_dir),
    }

    args.output_dir.mkdir(parents=True, exist_ok=True)
    report_path = args.output_dir / "eval_results.json"
    report_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2))

    if args.upload_repo:
        from huggingface_hub import HfApi

        api = HfApi()
        api.create_repo(repo_id=args.upload_repo, exist_ok=True)
        api.upload_folder(folder_path=str(args.output_dir / "onnx"), repo_id=args.upload_repo)
        print(f"Uploaded ONNX artifacts to {args.upload_repo}")


if __name__ == "__main__":
    main()

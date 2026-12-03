# Indonesian News Sentiment Evaluation Report

## Protocol

- **Task**: 3-class document-level Indonesian news sentiment (`negative`, `neutral`, `positive`).
- **Dataset**: `PENDING USER INPUT` (300-500 labeled Indonesian news articles, CSV with `text,label` columns).
- **Split**: Stratified 80/20 train/test split (`random_state=42`).
- **Approaches**:
  1. `TF-IDF + LogisticRegression` (`TfidfSentimentClassifier` baseline)
  2. `taufiqdp/indonesian-sentiment` (off-the-shelf pretrained)
  3. `indolem/indobert-base-uncased` (fine-tuned on Colab T4, exported to INT8 dynamic quantized ONNX)
- **Primary Metric**: Macro-F1 and 3x3 confusion matrix (`negative`, `neutral`, `positive`).

## Label Mapping

| ID | Label |
| --- | --- |
| 0 | `negative` |
| 1 | `neutral` |
| 2 | `positive` |

## Results (Colab T4)

| Approach | Macro-F1 | Confusion Matrix |
| --- | --- | --- |
| TF-IDF + LogisticRegression | `PENDING USER INPUT` | `PENDING USER INPUT` |
| `taufiqdp/indonesian-sentiment` | `PENDING USER INPUT` | `PENDING USER INPUT` |
| Fine-tuned `indolem/indobert-base-uncased` (INT8 ONNX) | `PENDING USER INPUT` | `PENDING USER INPUT` |

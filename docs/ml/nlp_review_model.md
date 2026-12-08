# V3-16 model card: review sentiment and delivery-complaint classifier

Optional extension, not part of the mandatory MVP. Rana wrote the initial model; Wageeh is co-owner and integrator. Approved by the team lead on 2026-12-08. Instructor confirmation of the academic scope is **not yet recorded** (Master Plan §16 item 7).

Model version `nlp-review-bilstm-attn-20261208-7fafca6b`, trained 2026-12-08 on CPU with `torch==2.14.1`.

## Intended use

A retrospective academic estimate for one Portuguese review: sentiment, and whether the text complains about delivery. It is not a delivery prediction. Its outputs never enter `src/ml/features.py`, the delivery model, or `POST /api/v1/predict`. Do not use it for decisions about a customer, seller or order.

## Read this first

- **Both targets are weak labels.** Sentiment comes from the star score and the complaint label from text rules. No human-annotated ground truth exists.
- **The complaint metrics mainly show how well the network copies the rules.** They are not real-world accuracy.
- **Negated delays are often wrong.** The model flags "nunca atrasou", "não chegou atrasado" and "não demorou" as complaints, although the rules label them 0. See [Known failures](#known-failures).
- **The neutral class is weak** (test F1 0.19).

## Data

Source: `data/raw/olist_order_reviews_dataset.csv` (local, ignored by git). No delivery date or other order field is an input; `order_id` is used only to group the split.

| Stage | Rows |
|---|---|
| Source rows | 99,224 |
| One row per `review_id` | 98,410 |
| With a non-empty message | 40,641 |
| With at least one token after cleaning (modelled) | 40,551 |

A repeated `review_id` in the source is attached to different orders; the first row is kept.

Cleaning: lowercase; URLs, e-mail addresses, CPF/CNPJ numbers and phone numbers replaced by placeholders; `!` and `?` kept as tokens; other common punctuation removed; Portuguese accents and negation words kept.

## Label definitions

**Sentiment:** `review_score` 1–2 negative, 3 neutral, 4–5 positive. Counts: 10,753 negative, 3,520 neutral, 26,278 positive.

**Delivery complaint** (`delivery-complaint-rules-v2` in `src/ml/nlp_reviews.py`): 1 when the message complains that delivery was late or slow, or that some or all ordered goods were not received. 5,889 of 40,551 reviews (14.5%) are 1.

Rules run on the lowercased raw message, so punctuation stops a negation from reaching into the next clause. Spans that deny a problem are removed first, then delay and non-receipt patterns are searched.

| Family | Example phrases | Label |
|---|---|---|
| Late or slow | "atrasou", "muita demora", "fora do prazo", "o prazo já venceu" | 1 |
| Not received | "não recebi", "ainda não chegou", "não foi entregue", "nunca chegou" | 1 |
| Partly received | "só recebi um", "recebi apenas 1" | 1 |
| Denied delay | "nunca atrasou", "sem atrasos", "não chegou atrasado", "não demorou" | 0 |
| Slow but inside the promise | "demorou um pouco, mas chegou antes do prazo" | 0 |
| Something else not received | invoice, reply, refund, coupon, manual | 0 |
| Not about delivery | slow product effect or customer service, defects | 0 |

## Label audit

**Who checked:** an AI assistant (Claude), on 2026-12-08. **This is not a human hand check.** The check by a person that `RANA_EXECUTION_PLAN.md` asks for is still open.

**Method:** `create_validation_sample(sample_size=100, random_state=2026)` drew 100 reviews per weak label. The sample was judged without seeing the weak labels, after the rules were frozen, and the rules were not changed afterwards. The rules were written while reading other masked samples from the whole corpus, so some reviews may have been seen before.

| | Judged complaint | Judged not a complaint |
|---|---|---|
| Rule label 1 | 93 | 7 |
| Rule label 0 | 4 | 96 |

- Precision of label 1: 93%.
- Missed complaints among label 0: 4%. Because label 0 is the large group, this implies an **estimated recall of about 80%**. With only 100 rows per group the uncertainty is large.
- False positives were mostly slowness of something else (invoice, stock notice, returns, tracking messages) or product issues.
- Misses were mostly unusual wording for a missing item or for non-delivery.

The judged IDs and labels (no text) are in `models/local/nlp_reviews/label_audit_seed2026.csv`, which is local and ignored.

## Split

Stratified group split by `order_id` (seed 42), about 70/15/15. Every `review_id` and `order_id` is in exactly one split. Vocabulary and sequence length are fitted on training rows only.

| Split | Reviews | Negative | Neutral | Positive | Complaints |
|---|---|---|---|---|---|
| Train | 28,381 | 7,559 | 2,433 | 18,389 | 4,120 |
| Validation | 6,084 | 1,567 | 541 | 3,976 | 853 |
| Test | 6,086 | 1,627 | 546 | 3,913 | 916 |

## Model and training

Embedding (128) → bidirectional LSTM (128 per direction) → attention → a 3-class sentiment head and a 1-output complaint head. Vocabulary 6,318 (words seen at least twice). Maximum length 33 tokens (95th percentile of training lengths). Adam, learning rate 0.001, batch 32, 10 epochs; complaint loss weighted 5.89 for the minority class.

Epoch 6 was selected on validation (mean of sentiment macro-F1 and complaint average precision). The complaint threshold, **0.95**, maximises validation F1. The test split was scored once, after both were fixed.

## Results

| Metric | Validation | Test | Test, texts not in training |
|---|---|---|---|
| Sentiment macro-F1 | 0.638 | 0.636 | 0.635 |
| F1 negative / neutral / positive | 0.80 / 0.20 / 0.92 | 0.80 / 0.19 / 0.91 | 0.80 / 0.20 / 0.90 |
| Complaint ROC-AUC | 0.995 | 0.996 | 0.995 |
| Complaint average precision | 0.985 | 0.988 | 0.985 |
| Complaint precision | 0.962 | 0.970 | 0.967 |
| Complaint recall | 0.962 | 0.960 | 0.956 |
| Complaint F1 | 0.962 | 0.965 | 0.961 |

The complaint rows measure agreement with the rules.

Test sentiment confusion matrix (rows are the weak label):

| | Predicted negative | Predicted neutral | Predicted positive |
|---|---|---|---|
| Negative | 1,371 | 114 | 142 |
| Neutral | 228 | 81 | 237 |
| Positive | 195 | 102 | 3,616 |

Test complaint confusion matrix:

| | Predicted 0 | Predicted 1 |
|---|---|---|
| Rule label 0 | 5,143 | 27 |
| Rule label 1 | 37 | 879 |

Validation matrices are in `metadata.json`.

## Known failures

On 16 invented sentences the trained model got the complaint flag right for 13. All 8 delay or non-receipt sentences were flagged. The 3 errors were denied delays: "nunca atrasou", "não chegou atrasado", "não demorou". Only 30 of the 28,381 training reviews negate a delay word, so the network mostly learned that a delay word means a complaint.

## Limitations

- **Repeated texts:** about 17% of validation and test texts also appear word for word in training (short generic reviews). The last results column excludes them.
- **Scores are not calibrated probabilities.** `delay_complaint_prob` is a sigmoid output from a class-weighted loss. A score of 0.90 is still "not detected". The chosen threshold sits at the top of the searched range (0.05–0.95).
- **Truncation:** only the first 33 tokens are read (4.8% of training reviews are longer).
- **PII masking is partial.** Names, street addresses, postcodes (CEP), some spaced phone formats and web addresses without `http` or `www` are not masked. `top_tokens` can repeat such words back to the sender, and `vocab.json` can contain them. Keep the artifacts local.
- **Attention is not an explanation.** `top_tokens` shows where the model put weight, not why it decided.
- Portuguese e-commerce reviews from this dataset only. Other languages or domains still get a score, which is meaningless.
- Seeds are fixed, but bit-for-bit repeat training was not verified.

No raw review rows or personal identifiers are included in this document or in any tracked file. Example phrases are generic or invented.

## Artifacts and reproduction

`models/local/nlp_reviews/` (ignored): `model.pt` (state dict only), `vocab.json`, `metadata.json` (version, labels, metrics, checksums). If PyTorch or any file is missing or invalid, `POST /api/v1/analyze-review` returns `503 MODEL_UNAVAILABLE`.

```bash
.venv/bin/pip install -r requirements-app.txt -r requirements-nlp.txt
```

```bash
.venv/bin/python -m src.ml.train_nlp_reviews
```

Retraining produces a new `model_version`; update this card with the new numbers.

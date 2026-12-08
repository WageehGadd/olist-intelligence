"""Inference for the V3-16 review analyzer (Shared Contracts §11).

Importing this module never imports PyTorch. Every problem with PyTorch or
with the local artifacts is reported as ModelUnavailableError. Review text is
never logged or written anywhere by this module.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
from datetime import datetime
from pathlib import Path

from src.ml.nlp_dataset import (
    MAX_ALLOWED_SEQUENCE_LENGTH,
    PAD_ID,
    PAD_TOKEN,
    SENTIMENT_TO_ID,
    UNK_ID,
    UNK_TOKEN,
)
from src.ml.nlp_reviews import ARTIFACTS_DIR, clean_review_text

SCHEMA_VERSION = "1"
MODEL_FILE = "model.pt"
VOCAB_FILE = "vocab.json"
METADATA_FILE = "metadata.json"
MAX_TOP_TOKENS = 10
MAX_VOCAB_SIZE = 200_000
MAX_LAYER_SIZE = 1024
REVIEW_NOTICE = "Retrospective academic estimate of review text. Not a delivery prediction."

ID_TO_SENTIMENT = {value: key for key, value in SENTIMENT_TO_ID.items()}


class ModelUnavailableError(RuntimeError):
    """PyTorch or the local review-model artifacts are missing or invalid."""


class EmptyReviewError(ValueError):
    """The review has no usable token after cleaning."""


def _require(condition: bool, reason: str) -> None:
    if not condition:
        raise ModelUnavailableError(f"Review model artifact is invalid: {reason}")


def _is_int(value, low: int, high: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


def _is_share(value) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and 0 <= value <= 1
    )


def _validate_metadata(metadata) -> None:
    _require(isinstance(metadata, dict), "metadata is not an object")
    _require(metadata.get("schema_version") == SCHEMA_VERSION, "unsupported schema_version")
    version = metadata.get("model_version")
    _require(isinstance(version, str) and bool(version.strip()), "model_version")
    datetime.fromisoformat(metadata["trained_at_utc"])

    definitions = metadata.get("label_definitions")
    _require(
        isinstance(definitions, dict)
        and all(definitions.get(key) for key in ("sentiment", "delivery_complaint")),
        "label_definitions",
    )

    for split in ("validation", "test"):
        metrics = metadata["metrics"][split]
        _require(_is_share(metrics.get("macro_f1")), f"{split} macro_f1")
        _require(_is_share(metrics.get("roc_auc")), f"{split} roc_auc")
        for key, size in (("sentiment_confusion_matrix", 3), ("complaint_confusion_matrix", 2)):
            matrix = metrics.get(key)
            _require(
                isinstance(matrix, list)
                and len(matrix) == size
                and all(isinstance(row, list) and len(row) == size for row in matrix),
                f"{split} {key}",
            )

    config = metadata["config"]
    _require(_is_int(config.get("vocab_size"), 2, MAX_VOCAB_SIZE), "vocab_size")
    _require(_is_int(config.get("embedding_dim"), 1, MAX_LAYER_SIZE), "embedding_dim")
    _require(_is_int(config.get("hidden_dim"), 1, MAX_LAYER_SIZE), "hidden_dim")
    _require(config.get("num_sentiment_classes") == len(SENTIMENT_TO_ID), "num_sentiment_classes")
    _require(
        _is_int(config.get("max_sequence_length"), 1, MAX_ALLOWED_SEQUENCE_LENGTH),
        "max_sequence_length",
    )
    _require(metadata.get("sentiment_labels") == SENTIMENT_TO_ID, "sentiment_labels")
    _require(_is_share(metadata.get("complaint_threshold")), "complaint_threshold")


def _validate_vocabulary(vocabulary, vocab_size: int) -> None:
    _require(isinstance(vocabulary, dict) and len(vocabulary) == vocab_size, "vocabulary size")
    _require(
        all(_is_int(index, 0, vocab_size - 1) for index in vocabulary.values())
        and len(set(vocabulary.values())) == vocab_size,
        "vocabulary indices",
    )
    _require(vocabulary.get(PAD_TOKEN) == PAD_ID, "PAD mapping")
    _require(vocabulary.get(UNK_TOKEN) == UNK_ID, "UNK mapping")


def load_nlp_model(artifacts_dir: Path | None = None) -> dict:
    """Load and validate model.pt, vocab.json and metadata.json."""

    directory = Path(artifacts_dir) if artifacts_dir is not None else ARTIFACTS_DIR

    try:
        import torch

        from src.ml.nlp_model import load_state_dict_model

        contents = {
            name: (directory / name).read_bytes()
            for name in (MODEL_FILE, VOCAB_FILE, METADATA_FILE)
        }
        metadata = json.loads(contents[METADATA_FILE].decode("utf-8"))
        _validate_metadata(metadata)

        for name in (MODEL_FILE, VOCAB_FILE):
            _require(
                hashlib.sha256(contents[name]).hexdigest() == metadata["artifact_sha256"][name],
                f"{name} checksum",
            )

        vocabulary = json.loads(contents[VOCAB_FILE].decode("utf-8"))
        _validate_vocabulary(vocabulary, metadata["config"]["vocab_size"])

        model = load_state_dict_model(io.BytesIO(contents[MODEL_FILE]), metadata["config"])
        _require(
            all(bool(torch.isfinite(value).all()) for value in model.state_dict().values()),
            "non-finite weights",
        )
    except ModelUnavailableError:
        raise
    except Exception as exc:  # any load failure means the model cannot be served
        raise ModelUnavailableError("Review model is unavailable") from exc

    return {
        "model": model,
        "vocabulary": vocabulary,
        "max_length": metadata["config"]["max_sequence_length"],
        "complaint_threshold": float(metadata["complaint_threshold"]),
        "model_version": metadata["model_version"],
    }


def review_tokens(text: str) -> list[str]:
    """Clean text exactly as in training and split it into tokens."""

    tokens = clean_review_text(text).split()
    if not tokens:
        raise EmptyReviewError("Review text has no usable words")
    return tokens


def predict_review(text: str, artifacts: dict) -> dict:
    """Return the §11 response fields for one review."""

    import torch

    max_length = artifacts["max_length"]
    tokens = review_tokens(text)[:max_length]
    vocabulary = artifacts["vocabulary"]
    ids = [vocabulary.get(token, UNK_ID) for token in tokens]
    ids += [PAD_ID] * (max_length - len(ids))

    with torch.no_grad():
        sentiment_logits, complaint_logits, attention = artifacts["model"](
            torch.tensor([ids], dtype=torch.long),
            return_attention=True,
        )
        sentiment_probs = torch.softmax(sentiment_logits, dim=1)[0].tolist()
        complaint_probability = float(torch.sigmoid(complaint_logits)[0])
        weights = attention[0][: len(tokens)].tolist()

    if not all(math.isfinite(value) for value in [*sentiment_probs, complaint_probability, *weights]):
        raise ModelUnavailableError("Review model produced a non-finite output")

    best = max(range(len(sentiment_probs)), key=sentiment_probs.__getitem__)
    ranked = sorted(range(len(tokens)), key=lambda index: (-weights[index], index))

    return {
        "sentiment": ID_TO_SENTIMENT[best],
        "confidence": min(1.0, max(0.0, sentiment_probs[best])),
        "is_delivery_complaint": complaint_probability >= artifacts["complaint_threshold"],
        "delay_complaint_prob": complaint_probability,
        "top_tokens": [
            {"token": tokens[index], "attention": min(1.0, max(0.0, weights[index]))}
            for index in ranked[:MAX_TOP_TOKENS]
        ],
        "model_version": artifacts["model_version"],
        "notice": REVIEW_NOTICE,
    }


def analyze_review(text: str, artifacts_dir: Path | None = None) -> dict:
    """Validate the text, load the local model, and score one review."""

    review_tokens(text)  # reject unusable text before touching the model
    return predict_review(text, load_nlp_model(artifacts_dir))


def predict_batch(reviews: list, artifacts: dict) -> list[dict]:
    """Score several reviews with one loaded model."""

    if not isinstance(reviews, list) or not reviews:
        raise ValueError("Reviews must be a nonempty list.")
    return [predict_review(review, artifacts) for review in reviews]

"""Inference pipeline for Olist NLP review classification."""

from __future__ import annotations
import pandas as pd

import torch

from src.ml.nlp_dataset import (
    SENTIMENT_TO_ID,
    PAD_TOKEN,
    UNK_TOKEN,
    PAD_ID,
    UNK_ID,
    texts_to_sequences,
    pad_sequences,
)

from src.ml.nlp_model import load_checkpoint

from src.ml.nlp_reviews import (
    ARTIFACTS_DIR,
    clean_review_text,
)


# ==========================================
# 1. Configuration
# ==========================================

MODEL_PATH = ARTIFACTS_DIR / "model.pt"

DEVICE = torch.device(
    "cuda" if torch.cuda.is_available() else "cpu"
)

ID_TO_SENTIMENT = {
    value: key
    for key, value in SENTIMENT_TO_ID.items()
}

# ==========================================
# 2. Model Loading
# ==========================================

def load_nlp_model():

    """Load the trained NLP model and its saved artifacts."""

    model, checkpoint = load_checkpoint(
        MODEL_PATH,
        DEVICE,
    )

    vocabulary = checkpoint["vocabulary"]

    max_length = checkpoint["config"]["max_sequence_length"]

    complaint_threshold = checkpoint["complaint_threshold"]

    if not isinstance(vocabulary, dict) or not vocabulary:
        raise ValueError("Saved vocabulary is invalid.")

    if not isinstance(max_length, int) or max_length <= 0:
        raise ValueError("Saved maximum sequence length is invalid.")

    if not 0 <= complaint_threshold <= 1:
        raise ValueError("Saved complaint threshold is invalid.")

    if vocabulary.get(PAD_TOKEN) != PAD_ID:
        raise ValueError("Invalid PAD token mapping.")

    if vocabulary.get(UNK_TOKEN) != UNK_ID:
        raise ValueError("Invalid UNK token mapping.")

    model.eval()

    return {
        "model": model,
        "vocabulary": vocabulary,
        "max_length": max_length,
        "complaint_threshold": complaint_threshold,
        "device": DEVICE,
    }

# ==========================================
# 3. Review Preprocessing
# ==========================================

def prepare_review(text, vocabulary, max_length, device):

    """Clean and convert a review into model input IDs."""

    if not isinstance(text, str) or not text.strip():
        raise ValueError("Review text must be a nonempty string.")

    # Apply the same cleaning used during training.
    cleaned_text = clean_review_text(text)

    if not cleaned_text:
        raise ValueError("Review text is empty after cleaning.")

    # Convert cleaned text into token IDs.
    sequences = texts_to_sequences(
        pd.Series([cleaned_text]),
        vocabulary,
    )

    # Apply the same sequence length used during training.
    padded = pad_sequences(
        sequences,
        max_length,
    )

    # Convert to a PyTorch tensor.
    input_ids = torch.tensor(
        padded,
        dtype=torch.long,
        device=device,
    )

    return input_ids

# ==========================================
# 4. Review Prediction
# ==========================================

def predict_review(text, artifacts):

    """Predict sentiment and delivery complaint for one review."""

    model = artifacts["model"]
    vocabulary = artifacts["vocabulary"]
    max_length = artifacts["max_length"]
    threshold = artifacts["complaint_threshold"]
    device = artifacts["device"]

    # Prepare the review.
    input_ids = prepare_review(
        text,
        vocabulary,
        max_length,
        device,
    )

    model.eval()

    with torch.no_grad():

        sentiment_logits, complaint_logits = model(input_ids)

        # Convert sentiment logits into probabilities.
        sentiment_probs = torch.softmax(
            sentiment_logits,
            dim=1,
        )

        sentiment_id = int(
            torch.argmax(sentiment_probs, dim=1).item()
        )

        # Convert complaint logits into a probability.
        complaint_probability = float(
            torch.sigmoid(complaint_logits).item()
        )

    sentiment = ID_TO_SENTIMENT[sentiment_id]

    is_complaint = complaint_probability >= threshold

    return {
        "sentiment": sentiment,
        "sentiment_probabilities": {
            ID_TO_SENTIMENT[index]: float(probability)
            for index, probability in enumerate(
                sentiment_probs[0].cpu().tolist()
            )
        },
        "delivery_complaint": (
            "Complaint" if is_complaint else "No Complaint"
        ),
        "complaint_probability": complaint_probability,
        "complaint_threshold": threshold,
    }

# ==========================================
# 5. Batch Review Prediction
# ==========================================

def predict_batch(reviews, artifacts):
    """Predict sentiment and delivery complaints for multiple reviews."""
    model = artifacts["model"]
    vocabulary = artifacts["vocabulary"]
    max_length = artifacts["max_length"]
    threshold = artifacts["complaint_threshold"]
    device = artifacts["device"]

    if not isinstance(reviews, list) or not reviews:
        raise ValueError("Reviews must be a nonempty list.")

    if not all(
        isinstance(review, str) and review.strip()
        for review in reviews
    ):
        raise ValueError("All reviews must be nonempty strings.")

    cleaned_reviews = [
        clean_review_text(review)
        for review in reviews
    ]

    if any(not review for review in cleaned_reviews):
        raise ValueError("One or more reviews are empty after cleaning.")

    sequences = texts_to_sequences(
        pd.Series(cleaned_reviews),
        vocabulary,
    )

    padded = pad_sequences(
        sequences,
        max_length,
    )

    input_ids = torch.tensor(
        padded,
        dtype=torch.long,
        device=device,
    )

    model.eval()

    with torch.no_grad():

        sentiment_logits, complaint_logits = model(input_ids)

        sentiment_probs = torch.softmax(
            sentiment_logits,
            dim=1,
        )

        sentiment_ids = torch.argmax(
            sentiment_probs,
            dim=1,
        )

        complaint_probabilities = torch.sigmoid(
            complaint_logits
        ).reshape(-1)

        results = []

        for index in range(len(reviews)):

            sentiment_id = int(sentiment_ids[index].item())

            complaint_probability = float(
                complaint_probabilities[index].item()
            )

            is_complaint = complaint_probability >= threshold

            results.append({
                "sentiment": ID_TO_SENTIMENT[sentiment_id],

                "sentiment_probabilities": {
                    ID_TO_SENTIMENT[class_id]: float(probability)
                    for class_id, probability in enumerate(
                        sentiment_probs[index].cpu().tolist()
                    )
                },

                "delivery_complaint": (
                    "Complaint" if is_complaint else "No Complaint"
                ),

                "complaint_probability": complaint_probability,

                "complaint_threshold": threshold,
            })

    return results
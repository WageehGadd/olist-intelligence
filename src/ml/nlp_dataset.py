
"""
Dataset preparation for Olist NLP models.

This module handles:
- Group-aware train, validation and test splitting.
- Training-only vocabulary construction.
- Text-to-sequence conversion.
- Sequence length selection and padding.
- Label encoding.
- PyTorch Dataset creation.

PyTorch and scikit-learn are imported only where they are needed, so
inference code can import this module in a torch-free environment.
"""

from collections import Counter

import numpy as np
import pandas as pd


PAD_TOKEN = "<PAD>"
UNK_TOKEN = "<UNK>"

PAD_ID = 0
UNK_ID = 1

SENTIMENT_TO_ID = {
    "negative": 0,
    "neutral": 1,
    "positive": 2,
}

# Default sequence length for backward compatibility.
# Training should use choose_max_length() instead.
MAX_SEQUENCE_LENGTH = 40

LENGTH_PERCENTILE = 95
MAX_ALLOWED_SEQUENCE_LENGTH = 128

# 20 group folds:
# 14 train folds = 70%
# 3 validation folds = 15%
# 3 test folds = 15%
N_SPLIT_FOLDS = 20
TEST_FOLDS = 3
VALIDATION_FOLDS = 3


def split_reviews(
    reviews_df: pd.DataFrame,
    random_state: int = 42,
):
    """
    Split reviews into train, validation and test sets.

    Reviews belonging to the same order_id always stay in the
    same split to prevent group leakage.

    Stratification attempts to preserve the joint distribution
    of sentiment and delivery complaint labels.
    """

    required_columns = [
        "review_id",
        "order_id",
        "cleaned_text",
        "sentiment",
        "is_delivery_complaint",
    ]

    missing_columns = [
        column
        for column in required_columns
        if column not in reviews_df.columns
    ]

    if missing_columns:
        raise ValueError(
            f"Review dataset is missing required columns: {missing_columns}"
        )

    if reviews_df.empty:
        raise ValueError("Review dataset cannot be empty.")

    if reviews_df["review_id"].isna().any():
        raise ValueError("Review IDs cannot contain missing values.")

    if reviews_df["review_id"].duplicated().any():
        raise ValueError("Review IDs must be unique.")

    if reviews_df["order_id"].isna().any():
        raise ValueError("Order IDs cannot contain missing values.")

    if reviews_df["order_id"].nunique() < N_SPLIT_FOLDS:
        raise ValueError(
            f"At least {N_SPLIT_FOLDS} different orders are required."
        )

    if reviews_df["cleaned_text"].isna().any():
        raise ValueError("Review texts cannot contain missing values.")

    if not reviews_df["cleaned_text"].map(
        lambda text: isinstance(text, str)
    ).all():
        raise ValueError("All review texts must be strings.")

    if reviews_df["cleaned_text"].str.strip().eq("").any():
        raise ValueError("Review texts cannot be empty.")

    if not reviews_df["sentiment"].isin(
        SENTIMENT_TO_ID
    ).all():
        raise ValueError("Invalid sentiment labels.")

    if not reviews_df["is_delivery_complaint"].isin(
        [0, 1]
    ).all():
        raise ValueError(
            "Delivery complaint labels must be 0 or 1."
        )

    reviews_df = reviews_df.reset_index(drop=True)

    # Combine both targets to preserve their joint distribution.
    stratify_labels = (
        reviews_df["sentiment"].astype(str)
        + "_"
        + reviews_df["is_delivery_complaint"].astype(str)
    ).to_numpy()

    groups = reviews_df["order_id"].to_numpy()

    from sklearn.model_selection import StratifiedGroupKFold

    splitter = StratifiedGroupKFold(
        n_splits=N_SPLIT_FOLDS,
        shuffle=True,
        random_state=random_state,
    )

    fold_of_row = np.empty(
        len(reviews_df),
        dtype=int,
    )

    for fold, (_, fold_indices) in enumerate(
        splitter.split(
            reviews_df,
            stratify_labels,
            groups,
        )
    ):
        fold_of_row[fold_indices] = fold

    # First 3 folds: Test
    # Next 3 folds: Validation
    # Remaining 14 folds: Training
    is_test = fold_of_row < TEST_FOLDS

    is_validation = (
        (fold_of_row >= TEST_FOLDS)
        & (
            fold_of_row
            < TEST_FOLDS + VALIDATION_FOLDS
        )
    )

    is_train = ~(is_test | is_validation)

    train_df = reviews_df[is_train].reset_index(drop=True)

    validation_df = reviews_df[
        is_validation
    ].reset_index(drop=True)

    test_df = reviews_df[is_test].reset_index(drop=True)

    splits = [
        ("train", train_df),
        ("validation", validation_df),
        ("test", test_df),
    ]

    # Verify that no order appears in multiple splits.
    for index, (first_name, first_df) in enumerate(splits):

        for second_name, second_df in splits[index + 1:]:

            shared_orders = (
                set(first_df["order_id"])
                & set(second_df["order_id"])
            )

            if shared_orders:
                raise RuntimeError(
                    f"order_id leakage between "
                    f"{first_name} and {second_name}."
                )

    # Verify that every split supports both prediction tasks.
    for name, split_df in splits:

        if not split_df["sentiment"].isin(
            SENTIMENT_TO_ID
        ).all():
            raise ValueError(
                f"Invalid sentiment labels in {name} split."
            )

        if split_df["sentiment"].nunique() != len(
            SENTIMENT_TO_ID
        ):
            raise ValueError(
                f"The {name} split is missing a sentiment class."
            )

        if split_df["is_delivery_complaint"].nunique() != 2:
            raise ValueError(
                f"The {name} split is missing a complaint class."
            )

    return train_df, validation_df, test_df


def build_vocabulary(
    train_df: pd.DataFrame,
    min_freq: int = 1,
) -> dict:
    """
    Build a vocabulary using training reviews only.

    Words appearing fewer than min_freq times are excluded
    and mapped to the UNK token.

    Training should use min_freq=2 so that the UNK embedding
    can receive training examples.
    """

    if not isinstance(min_freq, int) or min_freq < 1:
        raise ValueError(
            "min_freq must be a positive integer."
        )

    if "cleaned_text" not in train_df.columns:
        raise ValueError(
            "Training data must contain cleaned_text."
        )

    if train_df.empty:
        raise ValueError("Training data cannot be empty.")

    if train_df["cleaned_text"].isna().any():
        raise ValueError(
            "Training texts cannot contain missing values."
        )

    if not train_df["cleaned_text"].map(
        lambda text: isinstance(text, str)
    ).all():
        raise ValueError(
            "All training texts must be strings."
        )

    if train_df["cleaned_text"].str.strip().eq("").any():
        raise ValueError("Training texts cannot be empty.")

    word_counts = Counter()

    for text in train_df["cleaned_text"]:
        word_counts.update(text.split())

    vocabulary = {
        PAD_TOKEN: PAD_ID,
        UNK_TOKEN: UNK_ID,
    }

    sorted_words = sorted(
        word_counts.items(),
        key=lambda item: (-item[1], item[0]),
    )

    for word, count in sorted_words:

        if count >= min_freq:
            vocabulary[word] = len(vocabulary)

    return vocabulary


def texts_to_sequences(
    texts: pd.Series,
    vocabulary: dict,
) -> list:
    """Convert review texts into sequences of token IDs."""

    if not isinstance(texts, pd.Series):
        raise TypeError("texts must be a pandas Series.")

    if texts.isna().any():
        raise ValueError(
            "Texts cannot contain missing values."
        )

    if not texts.map(
        lambda text: isinstance(text, str)
    ).all():
        raise ValueError("All texts must be strings.")

    if texts.str.strip().eq("").any():
        raise ValueError("Texts cannot be empty.")

    if vocabulary.get(PAD_TOKEN) != PAD_ID:
        raise ValueError("Invalid PAD token mapping.")

    if vocabulary.get(UNK_TOKEN) != UNK_ID:
        raise ValueError("Invalid UNK token mapping.")

    return [
        [
            vocabulary.get(token, UNK_ID)
            for token in text.split()
        ]
        for text in texts
    ]


def choose_max_length(
    train_sequences: list,
    percentile: float = LENGTH_PERCENTILE,
    max_allowed: int = MAX_ALLOWED_SEQUENCE_LENGTH,
) -> int:
    """
    Choose the sequence length using training sequences only.

    The selected percentile keeps most review text while
    the maximum cap limits memory and training time.
    """

    if not train_sequences:
        raise ValueError(
            "Training sequences cannot be empty."
        )

    if not 0 < percentile <= 100:
        raise ValueError(
            "percentile must be greater than 0 and at most 100."
        )

    if not isinstance(max_allowed, int) or max_allowed <= 0:
        raise ValueError(
            "max_allowed must be a positive integer."
        )

    if any(
        not isinstance(sequence, (list, tuple))
        or len(sequence) == 0
        for sequence in train_sequences
    ):
        raise ValueError(
            "Training sequences must be non-empty lists or tuples."
        )

    lengths = np.array(
        [len(sequence) for sequence in train_sequences]
    )

    selected_length = int(
        np.ceil(
            np.percentile(lengths, percentile)
        )
    )

    return max(
        1,
        min(selected_length, max_allowed),
    )


def pad_sequences(
    sequences: list,
    max_length: int = MAX_SEQUENCE_LENGTH,
) -> list:
    """Pad or truncate sequences to a fixed length."""

    if not isinstance(max_length, int) or max_length <= 0:
        raise ValueError(
            "Maximum sequence length must be a positive integer."
        )

    if any(len(sequence) == 0 for sequence in sequences):
        raise ValueError(
            "Sequences cannot be empty."
        )

    padded_sequences = []

    for sequence in sequences:

        truncated = sequence[:max_length]

        padding_length = max_length - len(truncated)

        padded_sequence = (
            truncated
            + [PAD_ID] * padding_length
        )

        padded_sequences.append(padded_sequence)

    return padded_sequences


def encode_labels(
    labels: pd.Series,
    label_mapping: dict,
) -> list:
    """Convert categorical labels into numerical IDs."""

    if labels.isna().any():
        raise ValueError(
            "Labels cannot contain missing values."
        )

    if not labels.isin(
        list(label_mapping)
    ).all():
        raise ValueError(
            "Labels contain unknown values."
        )

    return [
        label_mapping[label]
        for label in labels
    ]


class ReviewDataset:
    """Map-style dataset for review text and classification labels."""

    def __init__(
        self,
        input_ids: list,
        sentiment_labels: list,
        complaint_labels: list,
    ):

        if not (
            len(input_ids)
            == len(sentiment_labels)
            == len(complaint_labels)
        ):
            raise ValueError(
                "Inputs and labels must have the same length."
            )

        if len(input_ids) == 0:
            raise ValueError(
                "Dataset cannot be empty."
            )

        import torch

        input_tensor = torch.tensor(
            input_ids,
            dtype=torch.long,
        )

        sentiment_tensor = torch.tensor(
            sentiment_labels,
            dtype=torch.long,
        )

        complaint_tensor = torch.tensor(
            complaint_labels,
            dtype=torch.float32,
        )

        if input_tensor.ndim != 2:
            raise ValueError(
                "Input IDs must be a 2D padded sequence array."
            )

        if sentiment_tensor.ndim != 1:
            raise ValueError(
                "Sentiment labels must be one-dimensional."
            )

        if complaint_tensor.ndim != 1:
            raise ValueError(
                "Complaint labels must be one-dimensional."
            )

        if not torch.isin(
            sentiment_tensor,
            torch.tensor([0, 1, 2]),
        ).all():
            raise ValueError(
                "Sentiment labels must be 0, 1 or 2."
            )

        if not torch.isin(
            complaint_tensor,
            torch.tensor([0.0, 1.0]),
        ).all():
            raise ValueError(
                "Complaint labels must be 0 or 1."
            )

        self.input_ids = input_tensor
        self.sentiment_labels = sentiment_tensor
        self.complaint_labels = complaint_tensor

    def __len__(self):
        return len(self.input_ids)

    def __getitem__(self, index):

        return {
            "input_ids": self.input_ids[index],
            "sentiment_label": self.sentiment_labels[index],
            "complaint_label": self.complaint_labels[index],
        }

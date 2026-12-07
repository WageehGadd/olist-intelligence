"""Neural network architecture for Olist NLP tasks."""

import torch
import torch.nn as nn
from torch.nn.utils.rnn import (
    pack_padded_sequence,
    pad_packed_sequence,
)


# ==========================================
# Model Configuration
# ==========================================

EMBEDDING_DIM = 128
HIDDEN_DIM = 128
NUM_CLASSES = 3


# ==========================================
# Review Classification Model
# ==========================================

class ReviewClassifier(nn.Module):
    """Multi-task BiLSTM with Attention for review classification."""

    def __init__(
        self,
        vocab_size: int,
        embedding_dim: int = EMBEDDING_DIM,
        hidden_dim: int = HIDDEN_DIM,
        num_classes: int = NUM_CLASSES,
    ):
        super().__init__()

        self.embedding = nn.Embedding(
            num_embeddings=vocab_size,
            embedding_dim=embedding_dim,
            padding_idx=0,
        )

        self.lstm = nn.LSTM(
            input_size=embedding_dim,
            hidden_size=hidden_dim,
            batch_first=True,
            bidirectional=True,
        )

        self.attention = nn.Sequential(
            nn.Linear(hidden_dim * 2, hidden_dim),
            nn.Tanh(),
            nn.Linear(hidden_dim, 1, bias=False),
        )

        self.sentiment_head = nn.Linear(
            hidden_dim * 2,
            num_classes,
        )

        self.complaint_head = nn.Linear(
            hidden_dim * 2,
            1,
        )

    def forward(self, input_ids, return_attention=False):

        # Validate input dimensions.
        if input_ids.ndim != 2:
            raise ValueError(
                "input_ids must have shape (batch_size, sequence_length)."
            )

        # Convert token IDs into embedding vectors.
        embedded = self.embedding(input_ids)

        # Calculate actual review lengths, excluding padding.
        sequence_lengths = (input_ids != 0).sum(dim=1).cpu()

        # Empty sequences are not supported by pack_padded_sequence.
        if torch.any(sequence_lengths == 0):
            raise ValueError(
                "Empty review sequences are not allowed."
            )

        # Pack sequences to exclude padding from LSTM processing.
        packed_embedded = pack_padded_sequence(
            embedded,
            sequence_lengths,
            batch_first=True,
            enforce_sorted=False,
        )

        # Process sequences using BiLSTM.
        packed_output, _ = self.lstm(packed_embedded)

        # Restore the original padded sequence length.
        lstm_output, _ = pad_packed_sequence(
            packed_output,
            batch_first=True,
            total_length=input_ids.size(1),
        )

        # Calculate attention scores.
        attention_scores = self.attention(
            lstm_output
        ).squeeze(-1)

        # Mask padding positions.
        mask = input_ids != 0

        attention_scores = attention_scores.masked_fill(
            ~mask,
            float("-inf"),
        )

        # Normalize attention scores.
        attention_weights = torch.softmax(
            attention_scores,
            dim=1,
        )

        # Build the shared review representation.
        context_vector = torch.sum(
            lstm_output * attention_weights.unsqueeze(-1),
            dim=1,
        )

        # Sentiment prediction: Negative / Neutral / Positive.
        sentiment_logits = self.sentiment_head(context_vector)

        # Delivery complaint prediction.
        complaint_logits = self.complaint_head(
            context_vector
        ).squeeze(-1)

        if return_attention:
            return (
                sentiment_logits,
                complaint_logits,
                attention_weights,
            )

        return sentiment_logits, complaint_logits


# ==========================================
# Checkpoint Loading
# ==========================================

def load_checkpoint(path, device="cpu"):
    """Load a saved checkpoint and rebuild the trained model."""

    checkpoint = torch.load(
        path,
        map_location=device,
        weights_only=True,
    )

    config = checkpoint["config"]

    model = ReviewClassifier(
        vocab_size=config["vocab_size"],
        embedding_dim=config["embedding_dim"],
        hidden_dim=config["hidden_dim"],
        num_classes=config["num_sentiment_classes"],
    )

    model.load_state_dict(
        checkpoint["model_state_dict"]
    )

    model.to(device)
    model.eval()

    return model, checkpoint
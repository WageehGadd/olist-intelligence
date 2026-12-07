import pytest
import torch

import src.ml.predict_nlp_reviews as nlp_inference

from src.ml.predict_nlp_reviews import (
    prepare_review,
    predict_review,
    predict_batch,
)


class DummyReviewModel(torch.nn.Module):

    def forward(self, input_ids):

        batch_size = input_ids.shape[0]
        device = input_ids.device

        sentiment_logits = torch.tensor(
            [[3.0, 0.0, 0.0]],
            device=device,
        ).repeat(batch_size, 1)

        complaint_logits = torch.full(
            (batch_size,),
            2.0,
            device=device,
        )

        return sentiment_logits, complaint_logits


@pytest.fixture
def mock_artifacts():
    return {
        "model": DummyReviewModel(),
        "vocabulary": {
            "<PAD>": 0,
            "<UNK>": 1,
            "meu": 2,
            "pedido": 3,
        },
        "max_length": 5,
        "complaint_threshold": 0.47,
        "device": torch.device("cpu"),
    }

def test_prepare_review_returns_correct_tensor(mock_artifacts):

    result = prepare_review(
        "Meu pedido chegou atrasado.",
        mock_artifacts["vocabulary"],
        mock_artifacts["max_length"],
        mock_artifacts["device"],
    )

    assert isinstance(result, torch.Tensor)
    assert result.shape == (1, 5)
    assert result.dtype == torch.long
    assert result.device.type == "cpu"


def test_predict_review_returns_expected_structure(mock_artifacts):

    result = predict_review(
        "Meu pedido chegou atrasado.",
        mock_artifacts,
    )

    assert result["sentiment"] == "negative"
    assert result["delivery_complaint"] == "Complaint"

    assert set(result["sentiment_probabilities"]) == {
        "negative",
        "neutral",
        "positive",
    }


def test_predict_batch_returns_results_for_all_reviews(mock_artifacts):

    reviews = [
        "Meu pedido chegou atrasado.",
        "O pedido chegou no prazo.",
        "O produto é péssimo.",
    ]

    results = predict_batch(reviews, mock_artifacts)

    assert len(results) == len(reviews)

    assert all(isinstance(result, dict) for result in results)

    assert all("sentiment" in result for result in results)

    assert all("delivery_complaint" in result for result in results)


def test_predict_batch_rejects_empty_list(mock_artifacts):

    with pytest.raises(ValueError, match="nonempty list"):
        predict_batch([], mock_artifacts)



def test_predict_batch_rejects_blank_reviews(mock_artifacts):

    reviews = [
        "Meu pedido chegou atrasado.",
        "   ",
    ]

    with pytest.raises(ValueError):
        predict_batch(reviews, mock_artifacts)


def test_predict_review_rejects_empty_text(mock_artifacts):

    with pytest.raises(
        ValueError,
        match="Review text must be a nonempty string",
    ):
        predict_review("", mock_artifacts)


def test_predict_review_rejects_text_empty_after_cleaning(
    mock_artifacts,
    monkeypatch,
):

    monkeypatch.setattr(
        "src.ml.predict_nlp_reviews.clean_review_text",
        lambda text: "",
    )

    with pytest.raises(
        ValueError,
        match="empty after cleaning",
    ):
        predict_review(
            "Some review text",
            mock_artifacts,
        )


def test_load_nlp_model_returns_expected_artifacts(monkeypatch):

    fake_checkpoint = {
        "vocabulary": {
            "<PAD>": 0,
            "<UNK>": 1,
            "meu": 2,
            "pedido": 3,
        },
        "config": {
            "max_sequence_length": 5,
        },
        "complaint_threshold": 0.47,
    }

    fake_model = DummyReviewModel()

    def fake_load_checkpoint(model_path, device):
        return fake_model, fake_checkpoint

    monkeypatch.setattr(
        nlp_inference,
        "load_checkpoint",
        fake_load_checkpoint,
    )

    result = nlp_inference.load_nlp_model()

    assert result["model"] is fake_model
    assert result["vocabulary"] == fake_checkpoint["vocabulary"]
    assert result["max_length"] == 5
    assert result["complaint_threshold"] == 0.47
    assert result["device"] == nlp_inference.DEVICE

    assert not result["model"].training


def test_load_nlp_model_rejects_empty_vocabulary(monkeypatch):

    fake_checkpoint = {
        "vocabulary": {},
        "config": {
            "max_sequence_length": 5,
        },
        "complaint_threshold": 0.47,
    }

    fake_model = DummyReviewModel()

    def fake_load_checkpoint(model_path, device):
        return fake_model, fake_checkpoint

    monkeypatch.setattr(
        nlp_inference,
        "load_checkpoint",
        fake_load_checkpoint,
    )

    with pytest.raises(
        ValueError,
        match="Saved vocabulary is invalid",
    ):
        nlp_inference.load_nlp_model()


def test_load_nlp_model_rejects_invalid_vocabulary_type(monkeypatch):

    fake_checkpoint = {
        "vocabulary": None,
        "config": {
            "max_sequence_length": 5,
        },
        "complaint_threshold": 0.47,
    }

    fake_model = DummyReviewModel()

    def fake_load_checkpoint(model_path, device):
        return fake_model, fake_checkpoint

    monkeypatch.setattr(
        nlp_inference,
        "load_checkpoint",
        fake_load_checkpoint,
    )

    with pytest.raises(
        ValueError,
        match="Saved vocabulary is invalid",
    ):
        nlp_inference.load_nlp_model()


def test_load_nlp_model_rejects_invalid_max_length(monkeypatch):

    fake_checkpoint = {
        "vocabulary": {
            "<PAD>": 0,
            "<UNK>": 1,
        },
        "config": {
            "max_sequence_length": 0,
        },
        "complaint_threshold": 0.47,
    }

    fake_model = DummyReviewModel()

    def fake_load_checkpoint(model_path, device):
        return fake_model, fake_checkpoint

    monkeypatch.setattr(
        nlp_inference,
        "load_checkpoint",
        fake_load_checkpoint,
    )

    with pytest.raises(
        ValueError,
        match="Saved maximum sequence length is invalid",
    ):
        nlp_inference.load_nlp_model()


def test_load_nlp_model_rejects_invalid_max_length_type(monkeypatch):

    fake_checkpoint = {
        "vocabulary": {
            "<PAD>": 0,
            "<UNK>": 1,
        },
        "config": {
            "max_sequence_length": "5",
        },
        "complaint_threshold": 0.47,
    }

    fake_model = DummyReviewModel()

    def fake_load_checkpoint(model_path, device):
        return fake_model, fake_checkpoint

    monkeypatch.setattr(
        nlp_inference,
        "load_checkpoint",
        fake_load_checkpoint,
    )

    with pytest.raises(
        ValueError,
        match="Saved maximum sequence length is invalid",
    ):
        nlp_inference.load_nlp_model()


def test_load_nlp_model_rejects_invalid_complaint_threshold(monkeypatch):

    fake_checkpoint = {
        "vocabulary": {
            "<PAD>": 0,
            "<UNK>": 1,
        },
        "config": {
            "max_sequence_length": 5,
        },
        "complaint_threshold": 1.5,
    }

    fake_model = DummyReviewModel()

    def fake_load_checkpoint(model_path, device):
        return fake_model, fake_checkpoint

    monkeypatch.setattr(
        nlp_inference,
        "load_checkpoint",
        fake_load_checkpoint,
    )

    with pytest.raises(
        ValueError,
        match="Saved complaint threshold is invalid",
    ):
        nlp_inference.load_nlp_model()


def test_load_nlp_model_rejects_invalid_pad_mapping(monkeypatch):

    fake_checkpoint = {
        "vocabulary": {
            "<PAD>": 5,
            "<UNK>": 1,
        },
        "config": {
            "max_sequence_length": 5,
        },
        "complaint_threshold": 0.47,
    }

    fake_model = DummyReviewModel()

    def fake_load_checkpoint(model_path, device):
        return fake_model, fake_checkpoint

    monkeypatch.setattr(
        nlp_inference,
        "load_checkpoint",
        fake_load_checkpoint,
    )

    with pytest.raises(
        ValueError,
        match="Invalid PAD token mapping",
    ):
        nlp_inference.load_nlp_model()


def test_load_nlp_model_rejects_invalid_unk_mapping(monkeypatch):

    fake_checkpoint = {
        "vocabulary": {
            "<PAD>": 0,
            "<UNK>": 5,
        },
        "config": {
            "max_sequence_length": 5,
        },
        "complaint_threshold": 0.47,
    }

    fake_model = DummyReviewModel()

    def fake_load_checkpoint(model_path, device):
        return fake_model, fake_checkpoint

    monkeypatch.setattr(
        nlp_inference,
        "load_checkpoint",
        fake_load_checkpoint,
    )

    with pytest.raises(
        ValueError,
        match="Invalid UNK token mapping",
    ):
        nlp_inference.load_nlp_model()


def test_prepare_review_rejects_invalid_input_type(mock_artifacts):

    with pytest.raises(
        ValueError,
        match="Review text must be a nonempty string",
    ):
        prepare_review(
            None,
            mock_artifacts["vocabulary"],
            mock_artifacts["max_length"],
            mock_artifacts["device"],
        )


def test_predict_batch_rejects_invalid_input_type(mock_artifacts):

    with pytest.raises(
        ValueError,
        match="nonempty list",
    ):
        predict_batch(
            "Meu pedido chegou atrasado.",
            mock_artifacts,
        )


def test_predict_batch_rejects_non_string_review(mock_artifacts):

    reviews = [
        "Meu pedido chegou atrasado.",
        None,
    ]

    with pytest.raises(
        ValueError,
        match="All reviews must be nonempty strings",
    ):
        predict_batch(reviews, mock_artifacts)


def test_predict_batch_rejects_text_empty_after_cleaning(
    mock_artifacts,
    monkeypatch,
):

    monkeypatch.setattr(
        "src.ml.predict_nlp_reviews.clean_review_text",
        lambda text: "",
    )

    reviews = [
        "Some review text",
        "Another review text",
    ]

    with pytest.raises(
        ValueError,
        match="empty after cleaning",
    ):
        predict_batch(reviews, mock_artifacts)
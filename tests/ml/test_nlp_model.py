import pytest

torch = pytest.importorskip("torch")

from src.ml.nlp_model import ReviewClassifier, load_state_dict_model  # noqa: E402

def test_model_output_shapes():
    vocab_size = 1000
    batch_size = 4
    sequence_length = 40

    model = ReviewClassifier(vocab_size)

    # Create dummy input
    input_ids = torch.randint(
        low=1,
        high=vocab_size,
        size=(batch_size, sequence_length)
    )

    sentiment_logits, complaint_logits = model(input_ids)

    assert sentiment_logits.shape == (batch_size, 3)
    assert complaint_logits.shape == (batch_size,)

    assert torch.isfinite(sentiment_logits).all()
    assert torch.isfinite(complaint_logits).all()

def test_attention_weights_and_padding():
    vocab_size = 1000
    model = ReviewClassifier(vocab_size)
    model.eval()

    # Create reviews with different actual lengths.
    input_ids = torch.tensor([
        [10, 20, 30, 0, 0],
        [15, 25, 35, 45, 0],
        [12, 22, 0, 0, 0],
        [18, 28, 38, 48, 58],
    ])

    with torch.no_grad():
        sentiment_logits, complaint_logits, attention_weights = model(
            input_ids,
            return_attention=True
        )

    # Check attention weights sum to 1 for each review.
    attention_sums = attention_weights.sum(dim=1)

    assert torch.allclose(
        attention_sums,
        torch.ones(4),
        atol=1e-6
    )

    # Check that padding positions receive zero attention.
    padding_mask = input_ids == 0

    assert torch.all(
        attention_weights[padding_mask] == 0
    )

    # Check output shapes.
    assert sentiment_logits.shape == (4, 3)
    assert complaint_logits.shape == (4,)



def test_model_rejects_empty_sequences():
    model = ReviewClassifier(vocab_size=1000)

    input_ids = torch.tensor([
        [10, 20, 30, 0],
        [0, 0, 0, 0],
    ])

    with pytest.raises(ValueError, match="Empty review sequences"):
        model(input_ids)


def test_model_rejects_invalid_input_dimensions():
    model = ReviewClassifier(vocab_size=1000)

    # Invalid 1D input instead of a 2D batch.
    input_ids = torch.tensor([10, 20, 30, 40])

    with pytest.raises(ValueError, match="input_ids must have shape"):
        model(input_ids)

def test_state_dict_loading_reproduces_outputs(tmp_path):
    config = {"vocab_size": 100, "embedding_dim": 16, "hidden_dim": 8, "num_sentiment_classes": 3}
    model = ReviewClassifier(vocab_size=100, embedding_dim=16, hidden_dim=8)
    model.eval()

    path = tmp_path / "model.pt"
    torch.save(model.state_dict(), path)

    loaded = load_state_dict_model(path, config)
    input_ids = torch.randint(1, 100, (2, 10))

    with torch.no_grad():
        original_output = model(input_ids)
        loaded_output = loaded(input_ids)

    assert loaded.training is False
    assert torch.allclose(original_output[0], loaded_output[0])
    assert torch.allclose(original_output[1], loaded_output[1])

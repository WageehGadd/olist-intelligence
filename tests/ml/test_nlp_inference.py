"""V3-16 inference and artifact tests. Every artifact and sentence is synthetic."""

import hashlib
import json
import math
import sys

import pytest

torch = pytest.importorskip("torch")

import src.ml.predict_nlp_reviews as inference  # noqa: E402
from src.ml.nlp_model import ReviewClassifier  # noqa: E402
from src.ml.train_nlp_reviews import save_artifacts  # noqa: E402

VOCABULARY = {"<PAD>": 0, "<UNK>": 1, "meu": 2, "pedido": 3, "não": 4, "chegou": 5}
CONTRACT_FIELDS = {
    "sentiment", "confidence", "is_delivery_complaint", "delay_complaint_prob",
    "top_tokens", "model_version", "notice",
}


def synthetic_metadata():
    metrics = {
        "macro_f1": 0.5,
        "roc_auc": 0.5,
        "sentiment_confusion_matrix": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
        "complaint_confusion_matrix": [[1, 0], [0, 1]],
    }
    return {
        "label_definitions": {"sentiment": "synthetic", "delivery_complaint": "synthetic"},
        "config": {
            "vocab_size": len(VOCABULARY), "embedding_dim": 8, "hidden_dim": 4,
            "num_sentiment_classes": 3, "max_sequence_length": 12,
        },
        "sentiment_labels": {"negative": 0, "neutral": 1, "positive": 2},
        "complaint_threshold": 0.5,
        "metrics": {"validation": dict(metrics), "test": dict(metrics)},
    }


def write_artifacts(directory):
    torch.manual_seed(0)
    model = ReviewClassifier(vocab_size=len(VOCABULARY), embedding_dim=8, hidden_dim=4)
    return save_artifacts(directory, model.state_dict(), VOCABULARY, synthetic_metadata())


def rewrite_metadata(directory, change):
    path = directory / "metadata.json"
    metadata = json.loads(path.read_text(encoding="utf-8"))
    change(metadata)
    path.write_text(json.dumps(metadata), encoding="utf-8")


def replace_artifact(directory, name, content):
    """Replace a file and record its new checksum, to reach the deeper checks."""
    (directory / name).write_bytes(content)
    rewrite_metadata(directory, lambda m: m["artifact_sha256"].update({name: hashlib.sha256(content).hexdigest()}))


@pytest.fixture
def artifacts_dir(tmp_path):
    write_artifacts(tmp_path)
    return tmp_path


def test_saved_artifacts_follow_contract(artifacts_dir):
    state_dict = torch.load(artifacts_dir / "model.pt", weights_only=True)
    metadata = json.loads((artifacts_dir / "metadata.json").read_text(encoding="utf-8"))

    assert state_dict and all(isinstance(value, torch.Tensor) for value in state_dict.values())
    assert json.loads((artifacts_dir / "vocab.json").read_text(encoding="utf-8")) == VOCABULARY
    for key in ("model_version", "schema_version", "trained_at_utc", "label_definitions", "metrics"):
        assert metadata[key]
    assert not list(artifacts_dir.glob("*.tmp"))


def test_load_returns_a_model_in_eval_mode(artifacts_dir):
    artifacts = inference.load_nlp_model(artifacts_dir)

    assert artifacts["vocabulary"] == VOCABULARY
    assert artifacts["max_length"] == 12
    assert not artifacts["model"].training


def test_response_has_exact_contract_fields(artifacts_dir):
    result = inference.analyze_review("Meu pedido não chegou.", artifacts_dir)

    assert set(result) == CONTRACT_FIELDS
    assert result["sentiment"] in {"negative", "neutral", "positive"}
    assert 0 <= result["confidence"] <= 1
    assert 0 <= result["delay_complaint_prob"] <= 1
    assert type(result["is_delivery_complaint"]) is bool
    assert result["notice"] == inference.REVIEW_NOTICE
    assert result["model_version"].startswith("nlp-review-bilstm-attn-")


def test_top_tokens_are_real_tokens_ordered_by_attention(artifacts_dir):
    result = inference.analyze_review("Meu pedido não chegou palavranova", artifacts_dir)
    tokens = result["top_tokens"]
    weights = [item["attention"] for item in tokens]

    # padding never appears; an unknown word is shown as typed, not as <UNK>
    assert sorted(item["token"] for item in tokens) == sorted(["meu", "pedido", "não", "chegou", "palavranova"])
    assert weights == sorted(weights, reverse=True)
    assert math.isclose(sum(weights), 1.0, rel_tol=1e-5)


def test_top_tokens_are_capped_at_ten_and_text_is_truncated(artifacts_dir):
    result = inference.analyze_review(" ".join(f"p{i}" for i in range(40)), artifacts_dir)

    assert len(result["top_tokens"]) == 10
    assert {item["token"] for item in result["top_tokens"]} <= {f"p{i}" for i in range(12)}


def test_attention_ranking_and_threshold_with_fixed_outputs():
    class FixedModel:
        def __call__(self, input_ids, return_attention=False):
            attention = torch.zeros(input_ids.shape, dtype=torch.float32)
            attention[0, :3] = torch.tensor([0.2, 0.7, 0.1])
            return torch.tensor([[3.0, 0.0, 0.0]]), torch.tensor([0.0]), attention

    artifacts = {
        "model": FixedModel(), "vocabulary": VOCABULARY, "max_length": 5,
        "complaint_threshold": 0.5, "model_version": "fixed",
    }
    result = inference.predict_review("meu pedido chegou", artifacts)

    assert [item["token"] for item in result["top_tokens"]] == ["pedido", "meu", "chegou"]
    assert result["sentiment"] == "negative"
    assert result["is_delivery_complaint"] is True  # probability equal to the threshold


def test_personal_identifiers_are_masked_in_top_tokens(artifacts_dir):
    result = inference.analyze_review("fale com pessoa@exemplo.com", artifacts_dir)
    tokens = {item["token"] for item in result["top_tokens"]}

    assert "[EMAIL]" in tokens
    assert not any("@" in token for token in tokens)


@pytest.mark.parametrize("name", ["model.pt", "vocab.json", "metadata.json"])
def test_each_missing_artifact_is_unavailable(artifacts_dir, name):
    (artifacts_dir / name).unlink()

    with pytest.raises(inference.ModelUnavailableError):
        inference.load_nlp_model(artifacts_dir)


@pytest.mark.parametrize("name", ["model.pt", "vocab.json", "metadata.json"])
def test_each_corrupt_artifact_is_unavailable(artifacts_dir, name):
    (artifacts_dir / name).write_bytes(b"not valid")

    with pytest.raises(inference.ModelUnavailableError):
        inference.load_nlp_model(artifacts_dir)


@pytest.mark.parametrize("change", [
    lambda m: m.update(schema_version="0"),
    lambda m: m.update(model_version=""),
    lambda m: m.update(trained_at_utc="yesterday"),
    lambda m: m.pop("label_definitions"),
    lambda m: m["metrics"]["test"].pop("roc_auc"),
    lambda m: m["metrics"]["validation"].update(macro_f1=1.5),
    lambda m: m.update(complaint_threshold=True),
    lambda m: m["config"].update(max_sequence_length=0),
    lambda m: m["config"].update(hidden_dim=10**9),
    lambda m: m["config"].update(embedding_dim=16),
    lambda m: m.update(sentiment_labels={"negative": 2, "neutral": 1, "positive": 0}),
])
def test_invalid_metadata_is_unavailable(artifacts_dir, change):
    rewrite_metadata(artifacts_dir, change)

    with pytest.raises(inference.ModelUnavailableError):
        inference.load_nlp_model(artifacts_dir)


@pytest.mark.parametrize("vocabulary", [
    {**VOCABULARY, "chegou": 99},
    {**VOCABULARY, "chegou": 4},
    {**VOCABULARY, "<PAD>": 5, "chegou": 0},
    {"<PAD>": 0, "<UNK>": 1},
])
def test_invalid_vocabulary_is_unavailable(artifacts_dir, vocabulary):
    replace_artifact(artifacts_dir, "vocab.json", json.dumps(vocabulary).encode("utf-8"))

    with pytest.raises(inference.ModelUnavailableError):
        inference.load_nlp_model(artifacts_dir)


@pytest.mark.parametrize("payload", ["full_checkpoint", "non_finite"])
def test_invalid_weights_are_unavailable(artifacts_dir, tmp_path, payload):
    state_dict = torch.load(artifacts_dir / "model.pt", weights_only=True)
    if payload == "full_checkpoint":
        state_dict = {"model_state_dict": state_dict, "vocabulary": VOCABULARY}
    else:
        state_dict["complaint_head.bias"] = torch.tensor([float("nan")])
    path = tmp_path / "replacement.bin"
    torch.save(state_dict, path)
    replace_artifact(artifacts_dir, "model.pt", path.read_bytes())

    with pytest.raises(inference.ModelUnavailableError):
        inference.load_nlp_model(artifacts_dir)


def test_missing_torch_is_unavailable(artifacts_dir, monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", None)

    with pytest.raises(inference.ModelUnavailableError):
        inference.load_nlp_model(artifacts_dir)


@pytest.mark.parametrize("text", ["", "   ", "...", None])
def test_unusable_text_is_rejected_before_loading(tmp_path, text):
    with pytest.raises(inference.EmptyReviewError):
        inference.analyze_review(text, tmp_path / "absent")


def test_batch_scores_every_review(artifacts_dir):
    artifacts = inference.load_nlp_model(artifacts_dir)

    assert len(inference.predict_batch(["meu pedido", "não chegou"], artifacts)) == 2
    for invalid in ([], "meu pedido"):
        with pytest.raises(ValueError, match="nonempty list"):
            inference.predict_batch(invalid, artifacts)

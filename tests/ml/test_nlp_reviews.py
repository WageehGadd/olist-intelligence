"""V3-16 data pipeline tests: preprocessing, weak labels, splits and vocabulary.

Torch-free. Every review below is invented.
"""

import re
from pathlib import Path

import pandas as pd
import pytest

from src.ml import nlp_reviews
from src.ml.nlp_dataset import (
    UNK_ID,
    ReviewDataset,
    build_vocabulary,
    choose_max_length,
    pad_sequences,
    split_reviews,
    texts_to_sequences,
)

ROOT = Path(__file__).resolve().parents[2]


def test_dataset_and_artifact_paths():
    assert nlp_reviews.DATASET_PATH == ROOT / "data" / "raw" / "olist_order_reviews_dataset.csv"
    assert nlp_reviews.ARTIFACTS_DIR == ROOT / "models" / "local" / "nlp_reviews"


def test_cleaning_lowercases_keeps_accents_and_negation():
    assert nlp_reviews.clean_review_text("NÃO Gostei, péssimo!") == "não gostei péssimo !"


@pytest.mark.parametrize(("raw", "placeholder", "leaked"), [
    ("veja https://exemplo.com/pedido", "[URL]", "exemplo"),
    ("escreva para pessoa@exemplo.com", "[EMAIL]", "@"),
    ("meu cpf 123.456.789-09", "[ID]", "456"),
    ("ligue (11) 91234-5678", "[PHONE]", "91234"),
])
def test_cleaning_masks_urls_and_identifiers(raw, placeholder, leaked):
    cleaned = nlp_reviews.clean_review_text(raw)

    assert placeholder in cleaned
    assert leaked not in cleaned


@pytest.mark.parametrize("text", [
    "não recebi", "Não recebi o produto", "ainda não chegou", "o pedido não foi entregue", "nunca chegou",
    "ainda n chegou", "não me entregaram até hoje", "nada chegou aqui", "estou aguardando a entrega",
    "produto extraviado", "só recebi um", "recebi apenas 1", "a entrega está atrasada", "demorou muito",
    "chegou fora do prazo", "chegou após o prazo", "o prazo já venceu", "não chegou no prazo",
    "não chegou a tempo", "não, chegou atrasado", "demorou, mas não chegou no prazo",
])
def test_delay_and_non_receipt_are_complaints(text):
    assert nlp_reviews.detect_delay_complaint(text) == 1


@pytest.mark.parametrize("text", [
    "nunca atrasou", "sem atrasos", "sem nenhum atraso", "não chegou atrasado", "antes do prazo",
    "chegou antes do prazo", "não demorou", "não houve atraso", "sem demora", "chegou no prazo",
    "demorou um pouco, mas chegou antes do prazo", "não recebi a nota fiscal", "não recebi resposta",
    "nunca recebi cupons", "não chegou a funcionar", "não chegou como eu esperava",
    "ainda não venceu o prazo", "demora para fazer efeito", "demorou para dar retorno",
    "veio com defeito", "produto excelente",
])
def test_denied_delay_and_unrelated_text_are_not_complaints(text):
    assert nlp_reviews.detect_delay_complaint(text) == 0


def test_labels_use_raw_punctuation_and_score_bands():
    reviews = pd.DataFrame({
        "review_id": ["a", "b", "c", "c"],
        "order_id": ["o1", "o2", "o3", "o4"],
        "review_score": [1, 3, 5, 5],
        "review_comment_message": ["Não, chegou atrasado", "ok", "Chegou antes do prazo", "Chegou antes do prazo"],
    })
    labeled = nlp_reviews.build_labeled_reviews(reviews)

    assert labeled["review_id"].tolist() == ["a", "b", "c"]  # one row per review_id
    assert labeled["sentiment"].tolist() == ["negative", "neutral", "positive"]
    assert labeled["is_delivery_complaint"].tolist() == [1, 0, 0]
    assert "delivered" not in " ".join(labeled.columns)


def synthetic_labeled(rows=600):
    sentiments = ["negative", "neutral", "positive"]
    return pd.DataFrame({
        "review_id": [f"r{i}" for i in range(rows)],
        "order_id": [f"o{i // 2}" for i in range(rows)],  # two reviews per order
        "cleaned_text": [f"palavra comum unica{i}" for i in range(rows)],
        "sentiment": [sentiments[(i // 2) % 3] for i in range(rows)],
        "is_delivery_complaint": [(i // 2) % 2 for i in range(rows)],
    })


def test_split_isolates_reviews_and_orders():
    data = synthetic_labeled()
    splits = split_reviews(data)

    assert sum(len(split) for split in splits) == len(data)
    for column in ("review_id", "order_id"):
        train, validation, test = (set(split[column]) for split in splits)
        assert not (train & validation or train & test or validation & test)


def test_vocabulary_and_length_come_from_training_rows_only():
    train, validation, test = split_reviews(synthetic_labeled())
    vocabulary = build_vocabulary(train, min_freq=1)

    train_words = {word for text in train["cleaned_text"] for word in text.split()}
    assert set(vocabulary) - {"<PAD>", "<UNK>"} == train_words

    unseen = test["cleaned_text"].iloc[0].split()[-1]
    assert unseen not in vocabulary
    assert texts_to_sequences(pd.Series([unseen]), vocabulary) == [[UNK_ID]]

    sequences = texts_to_sequences(train["cleaned_text"], vocabulary)
    assert choose_max_length(sequences) == 3
    assert pad_sequences([[2], [2, 3, 4, 5]], 3) == [[2, 0, 0], [2, 3, 4]]


def test_review_dataset_tensors():
    torch = pytest.importorskip("torch")
    dataset = ReviewDataset([[2, 0]], [1], [0])

    assert len(dataset) == 1
    assert dataset[0]["input_ids"].dtype == torch.long
    assert dataset[0]["complaint_label"].dtype == torch.float32


def test_nlp_code_never_reads_delivery_dates_and_delivery_code_never_reads_reviews():
    for path in (ROOT / "src" / "ml").glob("*nlp*.py"):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"delivered_customer_date|delivered_date|ml\.features", text), path

    delivery = ["src/ml/features.py", "src/ml/inference.py", "src/ml/preprocessing.py",
                "src/app/routes/prediction.py"]
    for name in delivery:
        text = (ROOT / name).read_text(encoding="utf-8")
        assert not re.search(r"nlp_|analyze.review|delay_complaint|review_text", text), name

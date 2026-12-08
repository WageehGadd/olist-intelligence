
"""
Data loading, cleaning and weak labeling for Olist review NLP.

"""

# ============================================================
# 1. Imports & Configuration
# ============================================================

import argparse
import re
from pathlib import Path

import pandas as pd


# ------------------------------------------------------------
# Project Directories
# ------------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parents[2]

DATASET_PATH = (
    PROJECT_ROOT
    / "data"
    / "raw"
    / "olist_order_reviews_dataset.csv"
)

ARTIFACTS_DIR = (
    PROJECT_ROOT
    / "models"
    / "local"
    / "nlp_reviews"
)


# ------------------------------------------------------------
# Dataset Configuration
# ------------------------------------------------------------

REQUIRED_COLUMNS = [
    "review_id",
    "order_id",
    "review_score",
    "review_comment_message",
]


# ------------------------------------------------------------
# Sentiment Configuration
# ------------------------------------------------------------

SENTIMENT_MAPPING = {
    1: "negative",
    2: "negative",
    3: "neutral",
    4: "positive",
    5: "positive",
}


# ------------------------------------------------------------
# Delivery Complaint Rules
# ------------------------------------------------------------

# Label 1 means the text complains that delivery was late or slow, or
# that some or all ordered goods were not received. Slowness is not
# counted when the text itself says it still arrived within the
# promised date ("demorou, mas chegou antes do prazo"). The rules are applied to the lowercased raw message, so
# punctuation stops a negation from reaching into the next clause.
COMPLAINT_RULES_VERSION = "delivery-complaint-rules-v2"

_NEG = r"(?:n[ãa]o|naõ|ñ|nunca|nem|jamais|n(?=\s+(?:recebi|chegou|chegaram|foi|entreg)))"

# Spans that deny a problem. They are removed before the search.
NO_COMPLAINT_PATTERNS = [
    # "não demorou", "nunca atrasou", "não chegou atrasado", "não houve atraso"
    rf"\b{_NEG}\s+(?:(?:me|foi|foram|chegou|chegaram|houve|teve|tive|ocorreu|veio|vai|ia|entregue)\s+){{0,2}}"
    r"(?:com\s+)?(?:(?:nenhum|nenhuma|qualquer|um|uma|muito|muita)\s+)?(?:atra[sz]\w*|demor\w*)",

    # "sem atrasos", "sem nenhum atraso", "sem demora", "nenhum atraso"
    r"\b(?:sem|nenhum|nenhuma|zero)\s+(?:(?:nenhum|nenhuma|qualquer|tipo\s+de)\s+)?(?:atra[sz]\w*|demora\w*)",

    # "demorou um pouco, mas chegou antes do prazo": slow, yet inside the promise
    r"\bdemor\w*[\s,]+(?:(?:um|pouco|pouquinho|muito|bastante|para|pra|a|chegar|entregar|mas|porém|porem|"
    r"ainda|assim|chegou|veio|foi|entregue|bem)[\s,]+){0,7}(?:antes\s+do|dentro\s+do|no)\s+prazo\b",

    # the promised date has not been reached: "ainda não venceu o prazo"
    rf"\b{_NEG}\s+(?:chegou|venceu|passou|acabou|terminou)\s+(?:(?:o|a)\s+)?(?:prazo|data)\b",

    # "não chegou a funcionar", "não chegou como esperado": the goods did arrive
    rf"\b{_NEG}\s+(?:chegou|chegaram)\s+(?:a\s+(?!(?:minha|meu|mim|nossa|nosso|casa|tempo|data|ser\s+entregue)\b)\w+|"
    r"aos\s+pés|perto|como\b|conforme|com\b|igual|do\s+jeito|da\s+forma)",

    # slowness of the product itself: "demora para fazer efeito"
    r"\bdemor\w*\s+(?:(?:um|pouco|alguns|dias|muito|para|pra|a)\s+){0,5}"
    r"(?:fazer\s+efeito|secar|carregar|esquentar|ligar)\b",

    # slowness of customer service or tracking, not of the delivery
    r"\bdemor\w*\s+(?:(?:um|pouco|muito|alguns|\d+|dias|para|pra|a|em|me)\s+){0,6}"
    r"(?:(?:dar|responder|atualizar)\b(?:\s+(?:um\s+)?(?:retorno|resposta|o\s+rastreamento))?)",

    # a different item arrived: "não recebi o que comprei, recebi outro"
    rf"\b{_NEG}\s+recebi\s+(?:o\s+(?:produto\s+)?)?que\s+(?:eu\s+)?(?:comprei|pedi|escolhi|solicitei)\b"
    r"(?=[\s,]+(?:e\s+|mas\s+|sim\s+)?recebi\b)",
    rf"\b{_NEG}\s+recebi\s+(?:o\s+)?(?:produto\s+)?(?:correto|certo|conforme|como\b|igual)",

    # something other than the goods was not received
    rf"\b{_NEG}\s+(?:(?:me|ainda|foi)\s+)?(?:recebi|recebemos|recebido|chegou|veio|enviaram|mandaram|entregaram)\s+"
    r"(?:(?:a|o|as|os|um|uma|nenhum|nenhuma|minha|meu)\s+)?"
    r"(?:nota|nf\b|boleto|resposta|retorno|e-?mail|estorno|reembolso|dinheiro|valor|cup(?:om|ons)|contato|satisfa\w+|manual)",
]

DELAY_PATTERNS = [
    r"\batra[sz](?:o|os|ou|aram|ad[oa]s?|ando|ar|a|am)\b",
    r"\bdemor(?:a|as|ou|aram|ando|ad[oa]s?|ava|ar|aram)\b",
    r"\b(?:fora|depois|além|alem)\s+do\s+prazo\b",
    r"\b(?:após|apos)\s+o\s+prazo\b",
    r"\b(?:passou|passaram|passado|venceu|expirou|estourou|ultrapass\w+)\s+(?:(?:o|do|todo|muito)\s+){0,2}prazo\b",
    r"\bprazo\s+(?:de\s+entrega\s+)?(?:já\s+|ja\s+)?(?:venceu|expirou|passou|estourou|acabou|esgotou)\b",
    rf"\b{_NEG}\s+(?:\w+\s+)?(?:cumpr\w+|respeit\w+)\s+(?:com\s+)?(?:(?:o|os|a)\s+)?(?:prazos?|data)\b",
    r"\bprazo\s+(?:de\s+entrega\s+)?n[ãa]o\s+(?:foi\s+)?(?:cumprido|respeitado|obedecido)\b",
]

NON_RECEIPT_PATTERNS = [
    # "não recebi", "ainda não chegou", "não foi entregue", "nunca chegou"
    rf"\b{_NEG}\s+(?:(?:o|a|os|as|me|nos|foi|foram|fui|ainda|tinha|havia|até|ate|agora)\s+){{0,3}}"
    r"(?:recebi|recebemos|recebeu|recebido|recebida|chegou|chegaram|chegado|entregue|entregues|entregado|entregaram|entregou)\b",

    r"\b(?:aguardando|esperando|aguardo)\s+(?:(?:o|a|os|as|meu|minha|pelo|pela|até|agora)\s+){0,2}"
    r"(?:produtos?|pedido|entrega|mercadoria|encomenda|chegar|receber)\b",

    r"\bextravi(?:ou|ado|ada|aram)\b",

    r"\bnada\s+(?:de\s+)?(?:chegou|chegar|recebi)\b",
    r"\b(?:e|até\s+agora|ate\s+agora|até\s+hoje|ate\s+hoje)\s+nada\s+d[eo]\s+(?:produto|pedido|mercadoria|encomenda|entrega)\b",
    rf"\b{_NEG}\s+receber\s+(?:o|a|meu|minha)\s+(?:produto|pedido|mercadoria|encomenda)\b",
    r"\brecebi\s+(?:s[óo]\s+|apenas\s+|somente\s+)?parte\s+d[oa]\s+(?:pedido|compra|encomenda)\b",
    rf"\b{_NEG}\s+(?:foi\s+feita|houve)\s+(?:a\s+)?entrega\b",
    rf"\b{_NEG}\s+(?:me\s+)?(?:enviaram|enviou|mandaram|mandou)\s+(?:o|a|meu|minha)\s+"
    r"(?:produto|pedido|mercadoria|encomenda)\b",

    # part of the order is missing: "só recebi um", "recebi apenas 1", "somente um foi entregue"
    r"\b(?:s[óo]|apenas|somente)\s+(?:recebi|chegou|chegaram|veio|vieram|entregaram|foi\s+entregue)\s+"
    r"(?:um|uma|dois|duas|0?\d|metade|parte)\b(?!\s+(?:dias?|semanas?|pouco))",
    r"\b(?:recebi|recebemos|chegou|chegaram|veio|vieram|entregaram)\s+(?:s[óo]|apenas|somente)\s+"
    r"(?:um|uma|dois|duas|0?\d|metade|parte)\b(?!\s+(?:dias?|semanas?|pouco))",
    r"\b(?:s[óo]|apenas|somente)\s+(?:um|uma|0?1)\s+(?:\w+\s+)?(?:foi\s+entregue|chegou|veio)\b",
    r"\brecebi\s+(?:s[óo]\s+|apenas\s+|somente\s+)?metade\b",
]


# ============================================================
# 2. Loading and Data Validation
# ============================================================

def load_reviews() -> pd.DataFrame:
    """
    Load the Olist reviews dataset and validate its structure.

    Required fields:
    - review_id
    - order_id
    - review_score
    - review_comment_message
    """

    if not DATASET_PATH.exists():
        raise FileNotFoundError(
            f"Reviews dataset not found at: {DATASET_PATH}"
        )

    reviews_df = pd.read_csv(DATASET_PATH)

    # Validate required columns.
    missing_columns = [
        column
        for column in REQUIRED_COLUMNS
        if column not in reviews_df.columns
    ]

    if missing_columns:
        raise ValueError(
            f"Missing required columns: {missing_columns}"
        )

    # Validate essential identifiers and scores.
    essential_columns = [
        "review_id",
        "order_id",
        "review_score",
    ]

    for column in essential_columns:

        if reviews_df[column].isna().any():
            raise ValueError(
                f"The dataset contains missing {column} values."
            )

    return reviews_df


# ============================================================
# 3. Remove Duplicate Reviews
# ============================================================

def remove_duplicate_reviews(
    reviews_df: pd.DataFrame,
) -> pd.DataFrame:
    """
    Remove duplicate review records based on review_id.

    Keep the first occurrence of each review_id.

    In the source data a repeated review_id is not an exact duplicate
    row: the same review is attached to more than one order_id.
    Keeping one row per review_id prevents one review text from
    being counted twice or landing in two splits.
    """

    if "review_id" not in reviews_df.columns:
        raise ValueError(
            "The dataset must contain review_id."
        )

    cleaned_df = reviews_df.drop_duplicates(
        subset="review_id",
        keep="first",
    ).copy()

    return cleaned_df


# ============================================================
# 4. Missing Values Analysis
# ============================================================

def analyze_missing_values(
    reviews_df: pd.DataFrame,
) -> pd.DataFrame:
    """
    Report missing values and their percentages per column.

    This function only reports missing values.
    It does not modify the dataset or perform validation.
    """

    missing_report = pd.DataFrame({
        "missing_count": reviews_df.isna().sum(),

        "missing_percentage": (
            reviews_df.isna().mean() * 100
        ),
    })

    return missing_report


# ============================================================
# 5. Review Text Availability Analysis
# ============================================================

def analyze_review_text_availability(
    reviews_df: pd.DataFrame,
) -> dict:
    """
    Analyze the availability of review comment messages.
    """

    if "review_comment_message" not in reviews_df.columns:
        raise ValueError(
            "The dataset must contain review_comment_message."
        )

    total_reviews = len(reviews_df)

    available_reviews = int(
        reviews_df["review_comment_message"].notna().sum()
    )

    missing_reviews = total_reviews - available_reviews

    return {
        "total_reviews": total_reviews,

        "available_reviews": available_reviews,

        "missing_reviews": missing_reviews,

        "available_percentage": (
            available_reviews / total_reviews * 100
            if total_reviews > 0 else 0
        ),

        "missing_percentage": (
            missing_reviews / total_reviews * 100
            if total_reviews > 0 else 0
        ),
    }


# ============================================================
# 6. Empty Review Text Analysis
# ============================================================

def analyze_empty_review_text(
    reviews_df: pd.DataFrame,
) -> dict:
    """
    Identify missing, empty and whitespace-only review messages.
    """

    if "review_comment_message" not in reviews_df.columns:
        raise ValueError(
            "The dataset must contain review_comment_message."
        )

    review_text = reviews_df["review_comment_message"]

    missing_count = int(
        review_text.isna().sum()
    )

    empty_count = int(
        (
            review_text.notna()
            & review_text.str.strip().eq("")
        ).sum()
    )

    valid_count = (
        len(reviews_df)
        - missing_count
        - empty_count
    )

    return {
        "missing_texts": missing_count,

        "empty_or_whitespace_texts": empty_count,

        "valid_texts": valid_count,
    }


# ============================================================
# 7. Prepare NLP Dataset
# ============================================================

def prepare_reviews_dataset(
    reviews_df: pd.DataFrame,
) -> pd.DataFrame:
    """
    Prepare a dataset containing valid review comment messages.

    Only reviews with non-null and non-empty text are retained.
    """

    missing_columns = [
        column
        for column in REQUIRED_COLUMNS
        if column not in reviews_df.columns
    ]

    if missing_columns:
        raise ValueError(
            f"Missing required columns: {missing_columns}"
        )

    valid_mask = (
        reviews_df["review_comment_message"].notna()
        & reviews_df["review_comment_message"].str.strip().ne("")
    )

    nlp_df = reviews_df.loc[
        valid_mask,
        REQUIRED_COLUMNS,
    ].copy()

    nlp_df = nlp_df.reset_index(drop=True)

    return nlp_df


# ============================================================
# 8. Personal Information Masking
# ============================================================

def mask_personal_information(
    text: str,
) -> str:
    """
    Mask common personal identifiers in review text.

    Identifiers:
    - Email addresses
    - Brazilian CPF/CNPJ numbers
    - Brazilian phone numbers

    Note:
    Regex-based masking is not guaranteed to detect every
    possible format of personal information.
    """

    if not isinstance(text, str):
        return ""

    # Mask email addresses.
    text = re.sub(
        r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b",
        "[EMAIL]",
        text,
    )

    # Mask Brazilian CPF and CNPJ numbers.
    text = re.sub(
        r"\b\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}\b"
        r"|\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b",
        "[ID]",
        text,
    )

    # Mask Brazilian phone numbers.
    text = re.sub(
        r"(?<!\w)(?:\+?55[\s.-]?)?"
        r"(?:\(?\d{2}\)?[\s.-]?)?"
        r"\d{4,5}[\s.-]?\d{4}(?!\w)",
        "[PHONE]",
        text,
    )

    return text


# ============================================================
# 9. Text Cleaning and Preprocessing
# ============================================================

def clean_review_text(
    text: str,
) -> str:
    """
    Clean review text while preserving Portuguese accents
    and negation words.

    Processing steps:
    1. Convert text to lowercase.
    2. Replace URLs.
    3. Mask common personal information.
    4. Separate exclamation and question marks.
    5. Remove unnecessary punctuation.
    6. Normalize whitespace.

    Portuguese accents and negation words such as "não"
    are preserved.
    """

    if not isinstance(text, str):
        return ""

    # Convert text to lowercase.
    text = text.lower()

    # Replace URLs.
    text = re.sub(
        r"https?://\S+|www\.\S+",
        "[URL]",
        text,
    )

    # Mask personal information.
    text = mask_personal_information(text)

    # Keep ! and ? as separate tokens.
    text = re.sub(
        r"([!?])",
        r" \1 ",
        text,
    )

    # Remove unnecessary punctuation.
    text = re.sub(
        r"[.,;:()\"'…]+",
        " ",
        text,
    )

    # Normalize whitespace.
    text = re.sub(
        r"\s+",
        " ",
        text,
    )

    return text.strip()


def preprocess_reviews(
    nlp_df: pd.DataFrame,
) -> pd.DataFrame:
    """
    Apply text cleaning to all review messages.

    Rows that become empty after preprocessing are removed.
    """

    if "review_comment_message" not in nlp_df.columns:
        raise ValueError(
            "The dataset must contain review_comment_message."
        )

    processed_df = nlp_df.copy()

    processed_df["cleaned_text"] = (
        processed_df["review_comment_message"]
        .apply(clean_review_text)
    )

    # Remove rows that became empty after cleaning.
    processed_df = processed_df[
        processed_df["cleaned_text"].str.len() > 0
    ].copy()

    return processed_df.reset_index(drop=True)


# ============================================================
# 10. Sentiment Weak Labeling
# ============================================================

def create_sentiment_labels(
    processed_df: pd.DataFrame,
) -> pd.DataFrame:
    """
    Create weak sentiment labels from review_score.

    Scores 1-2: Negative
    Score 3: Neutral
    Scores 4-5: Positive

    These labels are derived from review scores and are not
    manually verified sentiment annotations.
    """

    if "review_score" not in processed_df.columns:
        raise ValueError(
            "The dataset must contain review_score."
        )

    labeled_df = processed_df.copy()

    invalid_scores = (
        ~labeled_df["review_score"].isin(SENTIMENT_MAPPING)
    )

    if invalid_scores.any():
        invalid_values = (
            labeled_df.loc[
                invalid_scores,
                "review_score",
            ]
            .unique()
            .tolist()
        )

        raise ValueError(
            f"Invalid review scores found: {invalid_values}"
        )

    labeled_df["sentiment"] = (
        labeled_df["review_score"]
        .map(SENTIMENT_MAPPING)
    )

    return labeled_df


# ============================================================
# 11. Delivery Complaint Detection
# ============================================================

def detect_delay_complaint(
    text: str,
) -> int:
    """
    Weak label for a delivery complaint (delay or non-receipt).

    Returns:
        1: A delay or non-receipt expression was found.
        0: No such expression was found.

    Accepts raw or cleaned text. Raw text is preferred because its
    punctuation separates clauses.

    Important:
    Returning 0 does not prove that the review contains no delivery
    complaint. The rules cover only known patterns.
    """

    if not isinstance(text, str) or not text.strip():
        return 0

    remaining_text = text.lower()

    # First remove expressions that deny a problem.
    for pattern in NO_COMPLAINT_PATTERNS:
        remaining_text = re.sub(pattern, " | ", remaining_text)

    # Then search for delay or non-receipt expressions.
    for pattern in DELAY_PATTERNS + NON_RECEIPT_PATTERNS:
        if re.search(pattern, remaining_text):
            return 1

    return 0


def create_delay_complaint_labels(
    processed_df: pd.DataFrame,
) -> pd.DataFrame:
    """
    Generate weak delivery complaint labels.

    The raw message is used when present, otherwise cleaned_text.
    """

    if "cleaned_text" not in processed_df.columns:
        raise ValueError(
            "The dataset must contain cleaned_text."
        )

    source_column = (
        "review_comment_message"
        if "review_comment_message" in processed_df.columns
        else "cleaned_text"
    )

    labeled_df = processed_df.copy()

    labeled_df["is_delivery_complaint"] = (
        labeled_df[source_column]
        .apply(detect_delay_complaint)
    )

    return labeled_df


# ============================================================
# 12. Build Complete Labeled Reviews Dataset
# ============================================================

def build_labeled_reviews(
    reviews_df: pd.DataFrame | None = None,
    deduplicate: bool = True,
) -> pd.DataFrame:
    """
    Run the complete review preprocessing and labeling pipeline.

    If reviews_df is not provided:
        Load the original dataset and remove duplicates.

    If reviews_df is provided:
        Use the supplied DataFrame.

    Args:
        reviews_df:
            Optional DataFrame containing the original reviews.

        deduplicate:
            Whether duplicate review IDs should be removed.

    Returns:
        A DataFrame containing cleaned reviews and both weak labels.
    """

    # Load the dataset only when no DataFrame is provided.
    if reviews_df is None:

        reviews_df = load_reviews()

    # Remove duplicate review IDs when requested.
    if deduplicate:

        reviews_df = remove_duplicate_reviews(
            reviews_df
        )

    # Prepare valid review messages.
    nlp_df = prepare_reviews_dataset(
        reviews_df
    )

    # Clean review text.
    processed_df = preprocess_reviews(
        nlp_df
    )

    # Generate sentiment weak labels.
    labeled_df = create_sentiment_labels(
        processed_df
    )

    # Generate delivery complaint weak labels.
    labeled_df = create_delay_complaint_labels(
        labeled_df
    )

    return labeled_df


# ============================================================
# 13. Create Manual Validation Sample
# ============================================================

def create_validation_sample(
    labeled_df: pd.DataFrame,
    sample_size: int = 100,
    random_state: int = 42,
) -> pd.DataFrame:
    """
    Select a reproducible sample from each complaint class.

    The sample contains up to:
    - sample_size positive examples.
    - sample_size negative examples.

    Note:
    This is a class-balanced validation sample.
    It does not represent the natural complaint prevalence.
    """

    required_columns = [
        "review_id",
        "cleaned_text",
        "is_delivery_complaint",
    ]

    missing_columns = [
        column
        for column in required_columns
        if column not in labeled_df.columns
    ]

    if missing_columns:
        raise ValueError(
            f"Missing required columns: {missing_columns}"
        )

    if sample_size <= 0:
        raise ValueError(
            "sample_size must be greater than zero."
        )

    if labeled_df["review_id"].isna().any():
        raise ValueError(
            "Missing review IDs found."
        )

    if not labeled_df["is_delivery_complaint"].isin([0, 1]).all():
        raise ValueError(
            "Complaint labels must contain only 0 or 1."
        )

    samples = []

    for label in (1, 0):

        group = labeled_df[
            labeled_df["is_delivery_complaint"] == label
        ]

        class_sample = group.sample(
            n=min(sample_size, len(group)),
            random_state=random_state,
        )

        samples.append(class_sample)

    validation_sample = pd.concat(
        samples,
        ignore_index=True,
    )

    # Shuffle the combined sample.
    validation_sample = validation_sample.sample(
        frac=1,
        random_state=random_state,
    ).reset_index(drop=True)

    return validation_sample[required_columns]


# ============================================================
# 14. Manual Validation GUI
# ============================================================

def run_manual_validation(
    validation_sample: pd.DataFrame,
    output_filename: str = "manual_validation_labels.csv",
) -> pd.DataFrame:
    """
    Review delivery complaint labels through a local GUI.

    Features:
    - Automatic saving after every decision.
    - Resume previous validation sessions.
    - Reviewed samples are not shown again.
    - Skipped samples remain available for later review.
    - Closing the window saves current progress.

    Human labels are stored separately from weak labels.
    """

    import tkinter as tk
    from tkinter import messagebox

    # --------------------------------------------------------
    # 1. Validate Input
    # --------------------------------------------------------

    required_columns = [
        "review_id",
        "cleaned_text",
    ]

    missing_columns = [
        column
        for column in required_columns
        if column not in validation_sample.columns
    ]

    if missing_columns:
        raise ValueError(
            f"Missing required columns: {missing_columns}"
        )

    if validation_sample["review_id"].isna().any():
        raise ValueError(
            "Missing review IDs found."
        )

    # --------------------------------------------------------
    # 2. Normalize Review IDs
    # --------------------------------------------------------

    sample = validation_sample.copy()

    # Normalize IDs to strings to avoid type mismatches
    # between the original sample and saved CSV results.
    sample["review_id"] = (
        sample["review_id"]
        .astype("string")
        .str.strip()
    )

    if sample["review_id"].eq("").any():
        raise ValueError(
            "Empty review IDs found."
        )

    if sample["review_id"].duplicated().any():
        raise ValueError(
            "Duplicate review IDs found."
        )

    # Randomize the review order.
    sample = sample.sample(
        frac=1,
        random_state=42,
    ).reset_index(drop=True)

    # --------------------------------------------------------
    # 3. Prepare Output Path
    # --------------------------------------------------------

    output_name = Path(output_filename)

    if output_name.name != output_filename:
        raise ValueError(
            "output_filename must be a filename, not a path."
        )

    ARTIFACTS_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    output_path = ARTIFACTS_DIR / output_filename

    # --------------------------------------------------------
    # 4. Load Previous Results
    # --------------------------------------------------------

    saved_results = {}

    if output_path.exists():

        previous_results = pd.read_csv(
            output_path,
            dtype={"review_id": "string"},
        )

        required_saved_columns = [
            "review_id",
            "human_label",
        ]

        missing_saved_columns = [
            column
            for column in required_saved_columns
            if column not in previous_results.columns
        ]

        if missing_saved_columns:
            raise ValueError(
                "Invalid saved validation file. "
                f"Missing columns: {missing_saved_columns}"
            )

        if previous_results["review_id"].isna().any():
            raise ValueError(
                "Missing review IDs in saved validation file."
            )

        previous_results["review_id"] = (
            previous_results["review_id"]
            .astype("string")
            .str.strip()
        )

        if previous_results["review_id"].duplicated().any():
            raise ValueError(
                "Duplicate review IDs in saved validation file."
            )

        # Check that saved results belong to the current sample.
        current_review_ids = set(
            sample["review_id"]
        )

        saved_review_ids = set(
            previous_results["review_id"]
        )

        unexpected_ids = (
            saved_review_ids - current_review_ids
        )

        if unexpected_ids:
            raise ValueError(
                "The saved validation file contains review IDs "
                "that do not belong to the current validation sample. "
                "Use the correct validation sample or a separate output file."
            )

        # Support older validation files without a status column.
        if "status" not in previous_results.columns:

            previous_results["status"] = "reviewed"

        # Restore previous decisions.
        for _, row in previous_results.iterrows():

            review_id = str(row["review_id"])

            status = row["status"]

            human_label = row["human_label"]

            if status not in ["reviewed", "skipped"]:
                raise ValueError(
                    f"Invalid validation status: {status}"
                )

            if status == "reviewed":

                if pd.isna(human_label):
                    raise ValueError(
                        "Reviewed samples must have labels 0 or 1."
                    )

                try:
                    human_label = int(human_label)

                except (TypeError, ValueError):
                    raise ValueError(
                        "Human labels must be 0 or 1."
                    )

                if human_label not in [0, 1]:
                    raise ValueError(
                        "Human labels must be 0 or 1."
                    )

            else:

                human_label = pd.NA

            saved_results[review_id] = {
                "human_label": human_label,
                "status": status,
            }

    # --------------------------------------------------------
    # 5. Prepare Pending Reviews
    # --------------------------------------------------------

    # Previously reviewed samples are excluded.
    # Skipped samples remain available for review.

    pending_sample = sample[
        ~sample["review_id"].map(
            lambda review_id: (
                saved_results.get(
                    str(review_id),
                    {},
                ).get("status") == "reviewed"
            )
        )
    ].reset_index(drop=True)

    current_index = 0

    # --------------------------------------------------------
    # 6. Results DataFrame
    # --------------------------------------------------------

    def results_frame():

        return pd.DataFrame(
            [
                {
                    "review_id": review_id,
                    "human_label": data["human_label"],
                    "status": data["status"],
                }
                for review_id, data in saved_results.items()
            ],
            columns=[
                "review_id",
                "human_label",
                "status",
            ],
        )

    # --------------------------------------------------------
    # 7. Save Results
    # --------------------------------------------------------

    def save_results():

        results_df = results_frame()

        # Save to a temporary file first.
        temporary_path = output_path.with_name(
            output_path.name + ".tmp"
        )

        results_df.to_csv(
            temporary_path,
            index=False,
        )

        # Replace the previous file after successful saving.
        temporary_path.replace(output_path)

    # --------------------------------------------------------
    # 8. Create GUI
    # --------------------------------------------------------

    root = tk.Tk()

    root.title(
        "Olist - Manual Validation"
    )

    root.geometry("750x450")

    progress_label = tk.Label(
        root,
        text="",
        font=("Arial", 12),
    )

    progress_label.pack(
        pady=15,
    )

    review_label = tk.Label(
        root,
        text="",
        font=("Arial", 14),
        wraplength=680,
        justify="center",
    )

    review_label.pack(
        pady=30,
    )

    # --------------------------------------------------------
    # 9. Display Current Review
    # --------------------------------------------------------

    def show_review():

        if current_index >= len(pending_sample):

            save_results()

            reviewed_count = sum(
                data["status"] == "reviewed"
                for data in saved_results.values()
            )

            skipped_count = sum(
                data["status"] == "skipped"
                for data in saved_results.values()
            )

            messagebox.showinfo(
                "Completed",
                f"Validation completed!\n"
                f"Reviewed: {reviewed_count}\n"
                f"Skipped: {skipped_count}",
            )

            root.destroy()

            return

        progress_label.config(
            text=(
                f"Review {current_index + 1} "
                f"of {len(pending_sample)} pending reviews"
            )
        )

        review_label.config(
            text=pending_sample.loc[
                current_index,
                "cleaned_text",
            ]
        )

    # --------------------------------------------------------
    # 10. Record Human Decision
    # --------------------------------------------------------

    def record_decision(
        label,
        status,
    ):

        nonlocal current_index

        review_id = str(
            pending_sample.loc[
                current_index,
                "review_id",
            ]
        )

        saved_results[review_id] = {
            "human_label": label,
            "status": status,
        }

        # Save immediately after each decision.
        save_results()

        current_index += 1

        show_review()

    # --------------------------------------------------------
    # 11. GUI Buttons
    # --------------------------------------------------------

    tk.Button(
        root,
        text="1 - Delivery Complaint",
        command=lambda: record_decision(
            1,
            "reviewed",
        ),
        width=25,
    ).pack(
        pady=10,
    )

    tk.Button(
        root,
        text="0 - No Delivery Complaint",
        command=lambda: record_decision(
            0,
            "reviewed",
        ),
        width=25,
    ).pack(
        pady=10,
    )

    tk.Button(
        root,
        text="Skip - Not Sure",
        command=lambda: record_decision(
            pd.NA,
            "skipped",
        ),
        width=25,
    ).pack(
        pady=10,
    )

    # --------------------------------------------------------
    # 12. Handle Window Closing
    # --------------------------------------------------------

    def close_window():

        save_results()

        root.destroy()

    root.protocol(
        "WM_DELETE_WINDOW",
        close_window,
    )

    # --------------------------------------------------------
    # 13. Start Validation
    # --------------------------------------------------------

    if len(pending_sample) == 0:

        messagebox.showinfo(
            "Completed",
            "All reviews in this sample have already been reviewed.",
        )

        root.destroy()

    else:

        show_review()

        root.mainloop()

    # --------------------------------------------------------
    # 14. Return Saved Results
    # --------------------------------------------------------

    return results_frame()


# ============================================================
# 15. Command Line Interface
# ============================================================

def main():
    """
    Execute the review preprocessing and labeling pipeline.

    Manual validation is optional and is activated using:
        python -m src.ml.nlp_reviews --manual-validation
    """

    parser = argparse.ArgumentParser(
        description="Olist Review NLP Data Preparation"
    )

    parser.add_argument(
        "--manual-validation",
        action="store_true",
        help="Open the manual validation GUI.",
    )

    args = parser.parse_args()

    # --------------------------------------------------------
    # 1. Load and Deduplicate Dataset
    # --------------------------------------------------------

    reviews_df = load_reviews()

    cleaned_df = remove_duplicate_reviews(
        reviews_df
    )

    print("\nDataset loaded successfully.")

    print(
        "Original rows:",
        len(reviews_df),
    )

    print(
        "Rows after deduplication:",
        len(cleaned_df),
    )

    print(
        "Unique review IDs:",
        cleaned_df["review_id"].nunique(),
    )

    print(
        "Remaining duplicate IDs:",
        cleaned_df["review_id"].duplicated().sum(),
    )

    # --------------------------------------------------------
    # 2. Missing Values Analysis
    # --------------------------------------------------------

    print("\nMissing Values Report:")

    print(
        analyze_missing_values(cleaned_df)
    )

    # --------------------------------------------------------
    # 3. Review Text Availability
    # --------------------------------------------------------

    print("\nReview Text Availability:")

    text_report = analyze_review_text_availability(
        cleaned_df
    )

    for key, value in text_report.items():

        print(f"{key}: {value}")

    # --------------------------------------------------------
    # 4. Empty Text Analysis
    # --------------------------------------------------------

    print("\nEmpty Review Text Analysis:")

    empty_report = analyze_empty_review_text(
        cleaned_df
    )

    for key, value in empty_report.items():

        print(f"{key}: {value}")

    # --------------------------------------------------------
    # 5. Build Labeled Dataset
    # --------------------------------------------------------

    # The dataset has already been loaded and deduplicated.
    # Therefore, no additional loading or deduplication is needed.

    labeled_df = build_labeled_reviews(
        reviews_df=cleaned_df,
        deduplicate=False,
    )

    print("\nLabeled Dataset Results:")

    print(
        "Labeled reviews:",
        len(labeled_df),
    )

    print(
        "Unique orders:",
        labeled_df["order_id"].nunique(),
    )

    print(
        "Reviews per order (max):",
        labeled_df.groupby("order_id").size().max()
        if not labeled_df.empty else 0,
    )

    print(
        "Orders with more than one review:",
        int(
            (
                labeled_df.groupby("order_id").size() > 1
            ).sum()
        ),
    )

    # --------------------------------------------------------
    # 6. Sentiment Distribution
    # --------------------------------------------------------

    print("\nSentiment Distribution:")

    print(
        labeled_df["sentiment"].value_counts()
    )

    print("\nSentiment Percentages:")

    print(
        labeled_df["sentiment"]
        .value_counts(normalize=True)
        .mul(100)
        .round(2)
    )

    # --------------------------------------------------------
    # 7. Complaint Distribution
    # --------------------------------------------------------

    print("\nDelivery Complaint Distribution:")

    print(
        labeled_df[
            "is_delivery_complaint"
        ].value_counts()
    )

    print("\nSentiment vs Delivery Complaint:")

    print(
        pd.crosstab(
            labeled_df["sentiment"],
            labeled_df["is_delivery_complaint"],
        )
    )

    # --------------------------------------------------------
    # 8. Create Manual Validation Sample
    # --------------------------------------------------------

    validation_sample = create_validation_sample(
        labeled_df,
        sample_size=100,
    )

    print(
        "\nManual Validation Sample Shape:",
        validation_sample.shape,
    )

    print("\nManual Validation Sample Distribution:")

    print(
        validation_sample[
            "is_delivery_complaint"
        ].value_counts()
    )

    # --------------------------------------------------------
    # 9. Optional Manual Validation
    # --------------------------------------------------------

    if args.manual_validation:

        print("\nStarting Manual Validation...")

        results = run_manual_validation(
            validation_sample
        )

        if not results.empty:

            print(
                "\nReviewed:",
                int(
                    (results["status"] == "reviewed").sum()
                ),
            )

            print(
                "Skipped:",
                int(
                    (results["status"] == "skipped").sum()
                ),
            )

        else:

            print("No manual validation results available.")


# ============================================================
# 16. Entry Point
# ============================================================

if __name__ == "__main__":
    main()

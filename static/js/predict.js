document.addEventListener("DOMContentLoaded", () => {
    const PREDICT_URL = "/api/v1/predict";
    const DATE_ORDER_MESSAGE = "Estimated delivery date cannot be earlier than the purchase date.";
    const NETWORK_ERROR = {
        type: "danger",
        message: "Unable to reach the prediction service. Check your connection and try again.",
    };
    const UNEXPECTED_ERROR = {
        type: "danger",
        message: "The prediction service returned an unexpected response. Please try again later.",
    };
    const STATUS_ERRORS = {
        422: {
            type: "warning",
            message: "The order details were not accepted. Please review every field and try again.",
        },
        503: {
            type: "warning",
            message: "The prediction model is currently unavailable. Please try again later.",
        },
    };

    const form = document.getElementById("prediction-form");
    const purchaseInput = document.getElementById("purchase-timestamp");
    const deliveryInput = document.getElementById("estimated-delivery-date");
    const stateInput = document.getElementById("customer-state");
    const itemsContainer = document.getElementById("items-container");
    const itemTemplate = document.getElementById("item-template");
    const addItemButton = document.getElementById("add-item-btn");
    const resultContainer = document.getElementById("prediction-result");
    const submitButton = document.getElementById("predict-btn");

    if (!form || !purchaseInput || !deliveryInput || !stateInput || !itemsContainer ||
        !itemTemplate || !addItemButton || !resultContainer || !submitButton) {
        return;
    }

    const submitLabel = submitButton.querySelector(".btn-label");
    const submitSpinner = submitButton.querySelector(".spinner-border");
    const defaultLabel = submitLabel.textContent;
    let isSubmitting = false;

    function createElement(tag, className, text) {
        const element = document.createElement(tag);
        if (className) {
            element.className = className;
        }
        if (text !== undefined) {
            element.textContent = text;
        }
        return element;
    }

    function updateFeedback() {
        const showErrors = form.classList.contains("show-errors");

        form.querySelectorAll(".form-field").forEach((field) => {
            const input = field.querySelector("input, select");
            const feedback = field.querySelector(".invalid-feedback");

            feedback.id = `${input.id}-error`;
            input.setAttribute("aria-describedby", feedback.id);
            input.setAttribute("aria-invalid", String(showErrors && !input.validity.valid));
            feedback.textContent = showErrors ? input.validationMessage : "";
        });
    }

    function validateForm() {
        const purchaseDate = purchaseInput.value.slice(0, 10);

        deliveryInput.min = purchaseDate;
        deliveryInput.setCustomValidity(
            purchaseDate && deliveryInput.value && deliveryInput.value < purchaseDate
                ? DATE_ORDER_MESSAGE
                : "",
        );
        updateFeedback();

        return form.checkValidity();
    }

    function refreshItems() {
        const rows = itemsContainer.querySelectorAll(".item-row");

        rows.forEach((row, index) => {
            const number = index + 1;
            const title = row.querySelector(".item-title");

            title.id = `item-${number}-title`;
            title.textContent = `Item ${number}`;
            row.setAttribute("aria-labelledby", title.id);

            const removeButton = row.querySelector(".remove-item-btn");
            removeButton.setAttribute("aria-label", `Remove item ${number}`);
            removeButton.disabled = rows.length === 1;

            row.querySelectorAll(".form-field").forEach((field) => {
                const input = field.querySelector("input");
                input.id = `item-${number}-${input.name}`;
                field.querySelector("label").htmlFor = input.id;
            });
        });

        updateFeedback();
    }

    function setSubmitting(state) {
        isSubmitting = state;
        submitButton.setAttribute("aria-disabled", String(state));
        submitButton.classList.toggle("disabled", state);
        submitSpinner.classList.toggle("d-none", !state);
        submitLabel.textContent = state ? "Predicting…" : defaultLabel;
        resultContainer.setAttribute("aria-busy", String(state));
    }

    function buildPayload() {
        const purchaseTimestamp = purchaseInput.value;

        return {
            purchase_timestamp: purchaseTimestamp.length === 16
                ? `${purchaseTimestamp}:00`
                : purchaseTimestamp,
            estimated_delivery_date: deliveryInput.value,
            customer_state: stateInput.value,
            items: Array.from(itemsContainer.querySelectorAll(".item-row"), (row) => ({
                price: Number(row.querySelector('[name="price"]').value),
                freight_value: Number(row.querySelector('[name="freight_value"]').value),
            })),
        };
    }

    const isPrediction = (data) => Boolean(data)
        && ["late", "on_time"].includes(data.prediction)
        && Number.isFinite(data.probability_late)
        && data.probability_late >= 0
        && data.probability_late <= 1
        && typeof data.model_version === "string"
        && typeof data.notice === "string";

    async function requestPrediction(payload) {
        let response;

        try {
            response = await fetch(PREDICT_URL, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload),
            });
        } catch {
            return { alert: NETWORK_ERROR };
        }

        if (!response.ok) {
            return { alert: STATUS_ERRORS[response.status] ?? UNEXPECTED_ERROR };
        }

        try {
            const data = await response.json();
            return isPrediction(data) ? { data } : { alert: UNEXPECTED_ERROR };
        } catch {
            return { alert: UNEXPECTED_ERROR };
        }
    }

    function showAlert({ type, message }) {
        const alert = createElement("div", `alert alert-${type} mb-0`, message);
        resultContainer.replaceChildren(alert);
    }

    function showPrediction(data) {
        const isLate = data.prediction === "late";
        const card = createElement("div", `result-card ${isLate ? "result-late" : "result-on-time"}`);

        const meter = createElement("div", "probability-meter");
        meter.setAttribute("aria-hidden", "true");
        const meterFill = createElement("div", "probability-meter-fill");
        meterFill.style.width = `${data.probability_late * 100}%`;
        meter.appendChild(meterFill);

        const meta = createElement("dl", "result-meta");
        meta.append(
            createElement("dt", "", "Model version"),
            createElement("dd", "", data.model_version),
        );

        card.append(
            createElement("h3", "result-status", isLate ? "Predicted late" : "Predicted on time"),
            createElement("p", "result-label", "Model-reported probability of lateness"),
            createElement("p", "result-probability", `${(data.probability_late * 100).toFixed(2)}%`),
            meter,
            meta,
            createElement("p", "result-notice", data.notice),
        );

        resultContainer.replaceChildren(card);
    }

    addItemButton.addEventListener("click", () => {
        const row = itemTemplate.content.firstElementChild.cloneNode(true);

        itemsContainer.appendChild(row);
        form.classList.remove("show-errors");
        refreshItems();
        row.querySelector("input").focus();
    });

    itemsContainer.addEventListener("click", (event) => {
        const button = event.target.closest(".remove-item-btn");

        if (!button || itemsContainer.querySelectorAll(".item-row").length === 1) {
            return;
        }

        button.closest(".item-row").remove();
        refreshItems();
        addItemButton.focus();
    });

    form.addEventListener("input", validateForm);

    form.addEventListener("submit", async (event) => {
        event.preventDefault();

        if (isSubmitting) {
            return;
        }

        form.classList.add("show-errors");

        if (!validateForm()) {
            form.querySelector(":invalid")?.focus();
            return;
        }

        setSubmitting(true);
        resultContainer.replaceChildren();

        try {
            const outcome = await requestPrediction(buildPayload());

            if (outcome.data) {
                showPrediction(outcome.data);
            } else {
                showAlert(outcome.alert);
            }

            resultContainer.scrollIntoView({ block: "nearest" });
        } finally {
            setSubmitting(false);
        }
    });

    refreshItems();
});

// Optional V3-16 review analyzer. Independent of the delivery prediction above.
document.addEventListener("DOMContentLoaded", () => {
    const ANALYZE_REVIEW_URL = "/api/v1/analyze-review";
    const SENTIMENTS = { negative: "Negative", neutral: "Neutral", positive: "Positive" };
    const EMPTY_MESSAGE = "Enter some review text first.";
    const NETWORK_ERROR = {
        type: "danger",
        message: "Unable to reach the review analyzer. Check your connection and try again.",
    };
    const UNEXPECTED_ERROR = {
        type: "danger",
        message: "The review analyzer returned an unexpected response. Please try again later.",
    };
    const STATUS_ERRORS = {
        422: {
            type: "warning",
            message: "This text was not accepted. Use 1 to 2000 characters that include some words.",
        },
        503: {
            type: "warning",
            message: "The review model is not available on this server.",
        },
    };

    const form = document.getElementById("review-form");
    const textInput = document.getElementById("review-text");
    const errorText = document.getElementById("review-error");
    const resultContainer = document.getElementById("review-result");
    const submitButton = document.getElementById("review-btn");

    if (!form || !textInput || !errorText || !resultContainer || !submitButton) {
        return;
    }

    const submitLabel = submitButton.querySelector(".btn-label");
    const submitSpinner = submitButton.querySelector(".spinner-border");
    const defaultLabel = submitLabel.textContent;
    let isSubmitting = false;

    function createElement(tag, className, text) {
        const element = document.createElement(tag);
        if (className) {
            element.className = className;
        }
        if (text !== undefined) {
            element.textContent = text;
        }
        return element;
    }

    const isShare = (value) => Number.isFinite(value) && value >= 0 && value <= 1;

    const isAnalysis = (data) => Boolean(data)
        && Object.hasOwn(SENTIMENTS, data.sentiment)
        && isShare(data.confidence)
        && typeof data.is_delivery_complaint === "boolean"
        && isShare(data.delay_complaint_prob)
        && Array.isArray(data.top_tokens)
        && data.top_tokens.every((item) => typeof item.token === "string" && isShare(item.attention))
        && typeof data.model_version === "string"
        && typeof data.notice === "string";

    const percent = (value) => `${(value * 100).toFixed(1)}%`;

    function setSubmitting(state) {
        isSubmitting = state;
        submitButton.setAttribute("aria-disabled", String(state));
        submitButton.classList.toggle("disabled", state);
        submitSpinner.classList.toggle("d-none", !state);
        submitLabel.textContent = state ? "Analyzing…" : defaultLabel;
        resultContainer.setAttribute("aria-busy", String(state));
    }

    function setInputError(message) {
        errorText.textContent = message;
        textInput.classList.toggle("is-invalid", Boolean(message));
        textInput.setAttribute("aria-invalid", String(Boolean(message)));
    }

    async function requestAnalysis(reviewText) {
        let response;

        try {
            response = await fetch(ANALYZE_REVIEW_URL, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ review_text: reviewText }),
            });
        } catch {
            return { alert: NETWORK_ERROR };
        }

        if (!response.ok) {
            return { alert: STATUS_ERRORS[response.status] ?? UNEXPECTED_ERROR };
        }

        try {
            const data = await response.json();
            return isAnalysis(data) ? { data } : { alert: UNEXPECTED_ERROR };
        } catch {
            return { alert: UNEXPECTED_ERROR };
        }
    }

    function showAlert({ type, message }) {
        resultContainer.replaceChildren(createElement("div", `alert alert-${type} mb-0`, message));
    }

    function showAnalysis(data) {
        const card = createElement("div", "result-card");

        const badge = createElement("span", `sentiment-badge sentiment-${data.sentiment}`, SENTIMENTS[data.sentiment]);

        const meta = createElement("dl", "result-meta");
        meta.append(
            createElement("dt", "", "Sentiment confidence"),
            createElement("dd", "", percent(data.confidence)),
            createElement("dt", "", "Delivery complaint"),
            createElement("dd", "", data.is_delivery_complaint ? "Detected" : "Not detected"),
            createElement("dt", "", "Complaint score"),
            createElement("dd", "", percent(data.delay_complaint_prob)),
            createElement("dt", "", "Model version"),
            createElement("dd", "", data.model_version),
        );

        // Shade each token relative to the strongest attention weight.
        const strongest = Math.max(...data.top_tokens.map((item) => item.attention), 0);
        const tokens = createElement("ul", "token-list");
        data.top_tokens.forEach((item) => {
            const chip = createElement("li", "token-chip", item.token);
            const share = strongest > 0 ? item.attention / strongest : 0;
            chip.style.setProperty("--token-weight", String(share));
            chip.title = `Attention weight ${item.attention.toFixed(3)}`;
            tokens.appendChild(chip);
        });

        card.append(
            badge,
            meta,
            createElement("p", "result-label", "Words the model weighted most (darker is higher)"),
            tokens,
            createElement("p", "result-label mt-3", "The complaint score is not a calibrated probability. "
                + "Detection uses a threshold chosen on validation data, and negated phrases are often misread."),
            createElement("p", "result-notice", data.notice),
        );

        resultContainer.replaceChildren(card);
    }

    textInput.addEventListener("input", () => setInputError(""));

    form.addEventListener("submit", async (event) => {
        event.preventDefault();

        if (isSubmitting) {
            return;
        }

        const reviewText = textInput.value.trim();

        if (!reviewText) {
            setInputError(EMPTY_MESSAGE);
            textInput.focus();
            return;
        }

        setSubmitting(true);
        resultContainer.replaceChildren();

        try {
            const outcome = await requestAnalysis(reviewText);

            if (outcome.data) {
                showAnalysis(outcome.data);
            } else {
                showAlert(outcome.alert);
            }

            resultContainer.scrollIntoView({ block: "nearest" });
        } finally {
            setSubmitting(false);
        }
    });
});

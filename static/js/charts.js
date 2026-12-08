(() => {
    const PLOTLY_SRC = "https://cdn.plot.ly/plotly-basic-2.35.2.min.js";
    const FONT = '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif';
    const COLORS = {
        sage: "#879B83",
        sageDark: "#657A62",
        orange: "#D97745",
        text: "#3F4940",
        grid: "#E2E4DA",
    };
    const TOP_CATEGORIES = 15;
    const CONFIG = { responsive: true, displayModeBar: false };

    const axis = (extra = {}) => ({
        automargin: true,
        gridcolor: COLORS.grid,
        linecolor: COLORS.grid,
        zerolinecolor: COLORS.grid,
        ...extra,
    });

    const layout = ({ xaxis, yaxis, ...rest } = {}) => ({
        autosize: true,
        margin: { l: 16, r: 16, t: 16, b: 16 },
        paper_bgcolor: "rgba(0,0,0,0)",
        plot_bgcolor: "rgba(0,0,0,0)",
        font: { family: FONT, size: 12, color: COLORS.text },
        showlegend: false,
        xaxis: axis(xaxis),
        yaxis: axis(yaxis),
        ...rest,
    });

    const formatName = (name) => name.replace(/_/g, " ");

    function horizontalBars(entries, { color, axisTitle, hover }) {
        if (!entries.length) {
            return null;
        }

        const top = entries.sort((a, b) => b[1] - a[1]).slice(0, TOP_CATEGORIES);

        return {
            data: [{
                type: "bar",
                orientation: "h",
                x: top.map(([, value]) => value),
                y: top.map(([name]) => formatName(name)),
                marker: { color },
                hovertemplate: hover,
            }],
            layout: layout({
                xaxis: { title: { text: axisTitle }, tickformat: "~s" },
                yaxis: { type: "category", autorange: "reversed" },
            }),
        };
    }

    // Series arrive as the backend's chart envelope `series`; KPI charts receive the `kpis` mapping.
    const renderers = {
        // The backend returns one period per request. Values are never summed across periods here.
        "category-value": (rows) => {
            if (new Set(rows.map((row) => row.period)).size !== 1) {
                return null;
            }

            return horizontalBars(
                rows.map((row) => [row.category_name, row.item_value_brl]),
                {
                    color: COLORS.sage,
                    axisTitle: "Item value (BRL)",
                    hover: "<b>%{y}</b><br>BRL %{x:,.2f}<extra></extra>",
                },
            );
        },

        "category-count": (rows) => horizontalBars(
            rows.map((row) => [row.category_name, row.item_count]),
            {
                color: COLORS.sageDark,
                axisTitle: "Number of items",
                hover: "<b>%{y}</b><br>%{x:,} items<extra></extra>",
            },
        ),

        "price-distribution": (rows) => ({
            data: [{
                type: "bar",
                x: rows.map((row) => row.bin_label),
                y: rows.map((row) => row.item_count),
                marker: { color: COLORS.sage },
                texttemplate: "%{y:,}",
                textposition: "outside",
                cliponaxis: false,
                hovertemplate: "BRL %{x}<br>%{y:,} items<extra></extra>",
            }],
            layout: layout({
                margin: { l: 16, r: 16, t: 28, b: 16 },
                xaxis: { type: "category", title: { text: "Price range (BRL)" } },
                yaxis: { title: { text: "Number of items" }, tickformat: "~s" },
            }),
        }),

        "delivery-monthly": (rows) => {
            if (!rows.some((row) => row.value !== null)) {
                return null;
            }

            return {
                data: [{
                    type: "scatter",
                    mode: "lines+markers",
                    x: rows.map((row) => row.period),
                    y: rows.map((row) => row.value),
                    customdata: rows.map((row) => [row.numerator_count, row.denominator_count]),
                    connectgaps: false,
                    line: { color: COLORS.orange, width: 2.5 },
                    marker: { size: 6 },
                    hovertemplate: "%{x}<br>Delay rate: %{y:.1%}<br>%{customdata[0]:,} late of %{customdata[1]:,} eligible orders<extra></extra>",
                }],
                layout: layout({
                    xaxis: { type: "category" },
                    yaxis: { title: { text: "Delay rate" }, tickformat: ".0%", rangemode: "tozero" },
                }),
            };
        },

        "overview-sales": (kpis) => {
            const parts = [
                ["Item value", kpis.item_value_delivered],
                ["Freight charged", kpis.freight_charged_delivered],
            ].filter(([, kpi]) => kpi?.value != null);

            if (!parts.length) {
                return null;
            }

            const unit = parts[0][1].unit;

            return {
                data: [{
                    type: "bar",
                    x: parts.map(([label]) => label),
                    y: parts.map(([, kpi]) => kpi.value),
                    marker: { color: [COLORS.sage, COLORS.sageDark] },
                    hovertemplate: `%{x}<br>%{y:,.2f} ${unit}<extra></extra>`,
                }],
                layout: layout({
                    xaxis: { type: "category" },
                    yaxis: { title: { text: unit }, tickformat: "~s" },
                }),
            };
        },

        "overview-delivery": (kpis) => {
            const { numerator_count: late, denominator_count: eligible } = kpis.delay_rate_calendar ?? {};

            if (!eligible) {
                return null;
            }

            return {
                data: [{
                    type: "pie",
                    hole: 0.6,
                    sort: false,
                    labels: ["Late", "Not late"],
                    values: [late, eligible - late],
                    marker: { colors: [COLORS.orange, COLORS.sage] },
                    textinfo: "percent",
                    textposition: "outside",
                    hovertemplate: "%{label}: %{value:,} orders<extra></extra>",
                }],
                layout: layout({
                    margin: { l: 16, r: 16, t: 24, b: 48 },
                    showlegend: true,
                    legend: { orientation: "h", x: 0.5, xanchor: "center", y: -0.05 },
                }),
            };
        },
    };

    function showMessage(element, text) {
        const message = document.createElement("div");
        message.className = "chart-message";
        message.textContent = text;

        element.removeAttribute("role");
        element.removeAttribute("aria-label");
        element.replaceChildren(message);
    }

    // Puts a chart container back into its chart state (role and label) before drawing.
    function resetChart(element) {
        element.replaceChildren();
        element.setAttribute("role", "img");
        if (element.dataset.label) {
            element.setAttribute("aria-label", element.dataset.label);
        }
    }

    const isEmptySeries = (payload) => Array.isArray(payload) && payload.length === 0;

    async function draw(element, Plotly, payload) {
        try {
            const figure = renderers[element.dataset.chart]?.(payload);

            if (!figure) {
                showMessage(element, "No plottable data is available for this chart.");
                return;
            }

            resetChart(element);
            await Plotly.newPlot(element, figure.data, figure.layout, CONFIG);
        } catch {
            showMessage(element, "This chart could not be displayed.");
        }
    }

    // Period selectors fetch one contract endpoint each. The response replaces the chart; nothing is recalculated here.
    function wirePeriodSelectors(Plotly) {
        document.querySelectorAll("select[data-period-endpoint]").forEach((select) => {
            const chart = document.getElementById(select.dataset.periodTarget);

            if (!chart) {
                return;
            }

            select.addEventListener("change", async () => {
                const url = `${select.dataset.periodEndpoint}?period=${encodeURIComponent(select.value)}`;

                select.disabled = true;
                chart.setAttribute("aria-busy", "true");

                try {
                    const response = await fetch(url, { headers: { Accept: "application/json" } });

                    if (!response.ok) {
                        throw new Error(`HTTP ${response.status}`);
                    }

                    const body = await response.json();

                    if (!Array.isArray(body?.series)) {
                        throw new Error("Unexpected response shape");
                    }

                    // category-item-value?period=all returns every period (Shared Contracts §6),
                    // so keep only the rows of the selected one. Delivery rows are one per month.
                    const series = chart.dataset.chart === "category-value"
                        ? body.series.filter((row) => row.period === select.value)
                        : body.series;

                    if (series.length === 0) {
                        showMessage(chart, "No data is available for the selected period.");
                    } else {
                        await draw(chart, Plotly, series);
                    }
                } catch {
                    showMessage(chart, "This period could not be loaded. Try again later.");
                } finally {
                    chart.removeAttribute("aria-busy");
                    select.disabled = false;
                }
            });
        });
    }

    function loadPlotly() {
        if (window.Plotly) {
            return Promise.resolve(window.Plotly);
        }

        return new Promise((resolve, reject) => {
            const script = document.createElement("script");
            script.src = PLOTLY_SRC;
            script.onload = () => resolve(window.Plotly);
            script.onerror = reject;
            document.head.appendChild(script);
        });
    }

    const chartElements = document.querySelectorAll("[data-chart]");

    chartElements.forEach((element) => {
        const label = element.getAttribute("aria-label");
        if (label) {
            element.dataset.label = label;
        }
    });

    if (chartElements.length) {
        loadPlotly()
            .then((Plotly) => {
                chartElements.forEach((element) => {
                    let payload;

                    try {
                        payload = JSON.parse(element.dataset.payload);
                    } catch {
                        showMessage(element, "This chart could not be displayed.");
                        return;
                    }

                    // An empty series keeps the server-rendered empty state.
                    if (!isEmptySeries(payload)) {
                        draw(element, Plotly, payload);
                    }
                });

                wirePeriodSelectors(Plotly);
            })
            .catch(() => chartElements.forEach((element) => showMessage(
                element,
                "Charts could not be loaded. Check your connection and reload the page.",
            )));
    }
})();

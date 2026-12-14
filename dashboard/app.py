"""
Consumer Credit Risk Dashboard (Streamlit)

Reads the dbt mart exports in dashboard/data/ and shows portfolio size,
30/60/90-day delinquency, vintage performance and borrower risk tiers.

Run locally:
    streamlit run dashboard/app.py
"""

from __future__ import annotations

from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

DATA_DIR = Path(__file__).resolve().parent / "data"

BAND_ORDER = ["740+ super-prime", "670-739 prime", "580-669 near-prime", "<580 subprime"]
BUCKET_ORDER = ["current", "1-29 dpd", "30-59 dpd", "60-89 dpd", "90+ dpd"]
TIER_ORDER = ["low", "medium", "high"]
PRODUCTS = ["auto", "personal", "student"]


# ---------- data loading ----------

@st.cache_data
def load_data() -> dict[str, pd.DataFrame]:
    dq = pd.read_csv(DATA_DIR / "mart_delinquency_rates.csv")
    vintage = pd.read_csv(DATA_DIR / "mart_vintage_performance.csv", parse_dates=["vintage_quarter"])
    risk = pd.read_csv(DATA_DIR / "dim_borrower_risk.csv")
    loans = pd.read_csv(DATA_DIR / "fct_loan_performance.csv")
    return {"dq": dq, "vintage": vintage, "risk": risk, "loans": loans}


# ---------- pure calculations (easy to test) ----------

def portfolio_kpis(loans: pd.DataFrame) -> dict[str, float]:
    """Headline numbers for the open book of the selected loans."""
    open_book = loans[loans["loan_status"] == "open"]
    n = len(open_book)
    return {
        "open_loans": n,
        "outstanding": float(open_book["outstanding_principal"].sum()),
        "dq30": float((open_book["days_past_due"] >= 30).mean()) if n else 0.0,
        "dq90": float((open_book["days_past_due"] >= 90).mean()) if n else 0.0,
        "charge_off_rate": float((loans["loan_status"] == "charged_off").mean()) if len(loans) else 0.0,
    }


def dq_by_band(dq: pd.DataFrame, products: list[str]) -> pd.DataFrame:
    """Band-level rows only (drop ROLLUP subtotals), long format for charting."""
    df = dq[(dq["product_type"].isin(products)) & (dq["credit_band"] != "ALL")]
    return df.melt(
        id_vars=["product_type", "credit_band", "open_loans"],
        value_vars=["dq30_rate", "dq60_rate", "dq90_rate"],
        var_name="metric",
        value_name="rate",
    ).replace({"metric": {"dq30_rate": "30+ DPD", "dq60_rate": "60+ DPD", "dq90_rate": "90+ DPD"}})


def bucket_mix(loans: pd.DataFrame) -> pd.DataFrame:
    """Open loans and balance by delinquency bucket."""
    open_book = loans[loans["loan_status"] == "open"]
    out = (
        open_book.groupby("delinquency_bucket", as_index=False)
        .agg(loans=("loan_id", "count"), balance=("outstanding_principal", "sum"))
    )
    out["share"] = out["loans"] / out["loans"].sum() if len(out) else 0
    return out


def tier_mix(risk: pd.DataFrame) -> pd.DataFrame:
    return (
        risk.groupby("risk_tier", as_index=False)
        .agg(borrowers=("borrower_id", "count"), open_balance=("open_balance", "sum"))
    )


# ---------- page ----------

def main() -> None:
    st.set_page_config(page_title="Consumer Credit Risk Dashboard", page_icon="📊", layout="wide")

    data = load_data()
    dq, vintage, risk, loans = data["dq"], data["vintage"], data["risk"], data["loans"]
    as_of = dq["as_of_date"].iloc[0] if "as_of_date" in dq.columns and len(dq) else "n/a"

    # sidebar filters
    st.sidebar.header("Filters")
    products = st.sidebar.multiselect("Product", PRODUCTS, default=PRODUCTS)
    if not products:
        st.warning("Select at least one product in the sidebar.")
        st.stop()
    st.sidebar.markdown("---")
    st.sidebar.caption(
        "Data is synthetic, generated to behave like a real consumer loan book. "
        "Built with Python, AWS S3, dbt Core and DuckDB."
    )

    sel_loans = loans[loans["product_type"].isin(products)]
    sel_borrowers = sel_loans["borrower_id"].unique()
    sel_risk = risk[risk["borrower_id"].isin(sel_borrowers)]

    st.title("Consumer Credit Risk Dashboard")
    st.caption(f"Loan portfolio as of {as_of} · products: {', '.join(products)}")

    # KPI row
    k = portfolio_kpis(sel_loans)
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Open loans", f"{k['open_loans']:,}")
    c2.metric("Outstanding balance", f"${k['outstanding'] / 1e6:,.1f}M")
    c3.metric("30+ DPD rate", f"{k['dq30']:.1%}")
    c4.metric("90+ DPD rate", f"{k['dq90']:.1%}")
    c5.metric("Charge-off rate (lifetime)", f"{k['charge_off_rate']:.1%}")

    st.divider()

    # row 1: delinquency by credit band + bucket mix
    left, right = st.columns([3, 2])

    with left:
        st.subheader("Delinquency rate by credit band")
        metric = st.radio("Severity", ["30+ DPD", "60+ DPD", "90+ DPD"], horizontal=True)
        band = dq_by_band(dq, products)
        band = band[band["metric"] == metric]
        chart = (
            alt.Chart(band)
            .mark_bar()
            .encode(
                x=alt.X("credit_band:N", sort=BAND_ORDER, title=None, axis=alt.Axis(labelAngle=0)),
                xOffset=alt.XOffset("product_type:N", sort=PRODUCTS),
                y=alt.Y("rate:Q", title=f"{metric} rate", axis=alt.Axis(format="%")),
                color=alt.Color("product_type:N", sort=PRODUCTS, title="Product"),
                tooltip=[
                    alt.Tooltip("product_type:N", title="Product"),
                    alt.Tooltip("credit_band:N", title="Credit band"),
                    alt.Tooltip("rate:Q", title=metric, format=".1%"),
                    alt.Tooltip("open_loans:Q", title="Open loans", format=","),
                ],
            )
            .properties(height=340)
        )
        st.altair_chart(chart, use_container_width=True)
        st.caption("Subprime borrowers are delinquent at many times the rate of prime borrowers in every product.")

    with right:
        st.subheader("Open book by delinquency bucket")
        mix = bucket_mix(sel_loans)
        mix_chart = (
            alt.Chart(mix)
            .mark_bar()
            .encode(
                y=alt.Y("delinquency_bucket:N", sort=BUCKET_ORDER, title=None),
                x=alt.X("loans:Q", title="Open loans"),
                color=alt.Color(
                    "delinquency_bucket:N",
                    sort=BUCKET_ORDER,
                    scale=alt.Scale(scheme="orangered"),
                    legend=None,
                ),
                tooltip=[
                    alt.Tooltip("delinquency_bucket:N", title="Bucket"),
                    alt.Tooltip("loans:Q", title="Loans", format=","),
                    alt.Tooltip("share:Q", title="Share", format=".1%"),
                    alt.Tooltip("balance:Q", title="Balance", format="$,.0f"),
                ],
            )
            .properties(height=340)
        )
        st.altair_chart(mix_chart, use_container_width=True)

    st.divider()

    # row 2: vintage performance + risk tiers
    left, right = st.columns([3, 2])

    with left:
        st.subheader("Vintage performance")
        v_metric = st.radio(
            "Metric",
            ["ever_30plus_rate", "charge_off_rate"],
            format_func=lambda m: {"ever_30plus_rate": "Ever 30+ DPD", "charge_off_rate": "Charge-off rate"}[m],
            horizontal=True,
        )
        v = vintage[vintage["product_type"].isin(products)]
        v_chart = (
            alt.Chart(v)
            .mark_line(point=True)
            .encode(
                x=alt.X("yearquarter(vintage_quarter):O", title="Origination quarter"),
                y=alt.Y(f"{v_metric}:Q", title=None, axis=alt.Axis(format="%")),
                color=alt.Color("product_type:N", sort=PRODUCTS, title="Product"),
                tooltip=[
                    alt.Tooltip("yearquarter(vintage_quarter):O", title="Vintage"),
                    alt.Tooltip("product_type:N", title="Product"),
                    alt.Tooltip(f"{v_metric}:Q", format=".1%"),
                    alt.Tooltip("loans_originated:Q", title="Loans", format=","),
                ],
            )
            .properties(height=320)
        )
        st.altair_chart(v_chart, use_container_width=True)
        st.caption("Older vintages have had more time to go bad, so their rates are naturally higher.")

    with right:
        st.subheader("Borrower risk tiers")
        tiers = tier_mix(sel_risk)
        tier_chart = (
            alt.Chart(tiers)
            .mark_bar()
            .encode(
                x=alt.X("risk_tier:N", sort=TIER_ORDER, title=None, axis=alt.Axis(labelAngle=0)),
                y=alt.Y("borrowers:Q", title="Borrowers"),
                color=alt.Color(
                    "risk_tier:N",
                    sort=TIER_ORDER,
                    scale=alt.Scale(domain=TIER_ORDER, range=["#4c9f70", "#e3a53c", "#c8553d"]),
                    legend=None,
                ),
                tooltip=[
                    alt.Tooltip("risk_tier:N", title="Tier"),
                    alt.Tooltip("borrowers:Q", format=","),
                    alt.Tooltip("open_balance:Q", title="Open balance", format="$,.0f"),
                ],
            )
            .properties(height=320)
        )
        st.altair_chart(tier_chart, use_container_width=True)
        st.caption("Tiers use credit score, debt-to-income and current delinquency.")

    st.divider()

    # high-risk borrower table
    st.subheader("Largest high-risk exposures")
    top = (
        sel_risk[sel_risk["risk_tier"] == "high"]
        .sort_values("open_balance", ascending=False)
        .head(15)[["borrower_id", "state", "credit_score", "credit_band", "dti", "worst_current_dpd", "open_balance"]]
    )
    st.dataframe(
        top,
        hide_index=True,
        use_container_width=True,
        column_config={
            "dti": st.column_config.NumberColumn("DTI", format="%.2f"),
            "open_balance": st.column_config.NumberColumn("Open balance", format="$%.0f"),
            "worst_current_dpd": st.column_config.NumberColumn("Worst DPD"),
        },
    )

    with st.expander("View delinquency mart data"):
        st.dataframe(dq, hide_index=True, use_container_width=True)


if __name__ == "__main__":
    main()

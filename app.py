import csv
import hashlib
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

from market import download
from portfolio import annualized, evaluate, ledger, parse

st.set_page_config(page_title="Portfolio Analyzer", page_icon="📈", layout="wide")
st.markdown(
    """<style>
.block-container{max-width:1500px;padding-top:3rem}
[data-testid="stMetric"]{background:#1a2030;border:1px solid #28364c;border-radius:14px;padding:16px}
[data-testid="stMetricValue"]{font-size:clamp(1rem,1.6vw,1.8rem);font-weight:600}
[data-baseweb="tab-list"]{gap:2rem}
</style>""",
    unsafe_allow_html=True,
)
blue, green, red = "#60a5fa", "#22c55e", "#ef4444"
palette = [
    blue,
    "#2dd4bf",
    "#a78bfa",
    "#fbbf24",
    "#f472b6",
    "#818cf8",
    "#34d399",
    "#fb923c",
    "#94a3b8",
]
today = pd.Timestamp.today().normalize()
st.caption("INVESTMENTS   /   USD   •   FIFO")
st.title("Portfolio Analyzer")
imp, overview, perf = st.tabs(
    ["Import transactions", "Portfolio overview", "Historical performance"]
)


def money(n):
    return "—" if pd.isna(n) else f"${n:,.2f}"


def cards(entries):
    for col, (label, value) in zip(st.columns(len(entries)), entries):
        col.metric(label, value if isinstance(value, str) else money(value))


def chart(fig, height=335):
    fig.update_layout(
        height=height,
        margin={"t": 12, "b": 12, "l": 10, "r": 10},
        legend={"orientation": "h", "y": -0.16},
    )
    st.plotly_chart(fig, width="stretch", theme=None)


def export(table, name):
    st.download_button(
        "Download " + name.replace("_", " "),
        table.to_csv(index=False).encode("utf-8-sig"),
        name + ".csv",
        "text/csv",
    )


@st.cache_data(ttl=900, show_spinner=False)
def fetch(symbols, start, end):
    return download(symbols, start, end), pd.Timestamp.now()


@st.cache_data(max_entries=3, show_spinner=False, scope="session")
def analyze(df, opening, quotes, cash, end):
    positions, gains, issues = ledger(df, opening)
    h, trend = evaluate(df, positions, quotes, cash, end)
    return h, trend, gains, issues


with imp:
    st.subheader("Fidelity activity")
    st.caption(
        "Choose one USD account export covering up to one year. Uploads stay in this session."
    )
    upload = st.file_uploader(
        "Transaction history", type=["csv"], label_visibility="collapsed"
    )
    samples = list(Path(__file__).parent.glob("History_for_Account_*.csv"))
    if samples and st.button("Load sample data", disabled=upload is not None):
        st.session_state.sample = True
    if upload:
        raw = upload.getvalue()
        st.session_state.sample = False
    elif st.session_state.get("sample") and samples:
        raw = samples[0].read_bytes()
    else:
        raw = None
if not raw:
    for tab in (overview, perf):
        tab.info("Load a Fidelity CSV in Import transactions to see your dashboard.")
    st.stop()

with imp:
    try:
        all_rows = parse(raw)
    except (ValueError, csv.Error) as exc:
        st.error(str(exc))
        st.stop()
    df = all_rows[(~all_rows.Pending) & (all_rows.Date <= today)].copy()
    if df.empty:
        st.error("No completed activity through today.")
        st.stop()
    start = df.Date.min()
    limit = start + pd.DateOffset(years=1) - pd.Timedelta(days=1)
    if df.Date.max() > limit:
        st.error("Please select an export covering at most one year.")
        st.stop()
    end = min(today, limit) if (today - df.Date.max()).days <= 7 else df.Date.max()
    cards(
        [
            ("CSV rows", f"{len(all_rows):,}"),
            ("Purchases", str((df.Kind == "Buy").sum())),
            ("Sales", str((df.Kind == "Sell").sum())),
            ("Option events", str(df.Symbol.str.startswith("-").sum())),
        ]
    )
    st.caption(
        f"{start:%d %b %Y} – {end:%d %b %Y}  ·  {len(all_rows) - len(df)} pending or future rows excluded from calculations. Identical fills are retained."
    )

    key = hashlib.sha256(raw).hexdigest()[:16]
    with st.expander("Opening balances and FIFO lots"):
        st.caption(
            f"Enter balances at the close of {start - pd.Timedelta(days=1):%d %b %Y}. Use negative quantities for shorts. For options enter contract quantity and cost per underlying share. Enter lots oldest first."
        )
        a, b = st.columns(2)
        cash = a.number_input(
            "Opening cash including margin", value=None, key=key + "cash"
        )
        initial = b.number_input(
            "Total opening equity including cash",
            value=None,
            key=key + "initial",
            help="Overrides the first chart value for XIRR and benchmark calculations.",
        )
        lots = st.data_editor(
            pd.DataFrame(
                {
                    "Symbol": pd.Series(dtype=str),
                    "Quantity": pd.Series(dtype=float),
                    "Unit cost": pd.Series(dtype=float),
                }
            ),
            num_rows="dynamic",
            key=key + "lots",
            width="stretch",
        )
        opening = [
            (
                str(s).strip().upper(),
                float(q),
                float(c) * (100 if str(s).strip().startswith("-") else 1)
                if pd.notna(c)
                else np.nan,
            )
            for s, q, c in lots.itertuples(index=False, name=None)
            if pd.notna(s) and str(s).strip() and pd.notna(q) and q
        ]
        confirmed = st.checkbox(
            "I have verified opening balances, external transfers and ending holdings",
            key=key + "verified",
        )
    warnings = st.container()
    st.subheader("Transaction history")
    a, b, c = st.columns([1, 1, 1.3])
    symbol = a.text_input("Find ticker", placeholder="e.g. MSFT").strip().upper()
    kinds = b.multiselect(
        "Activity", sorted(all_rows.Kind.unique()), placeholder="All activity"
    )
    dates = c.date_input(
        "Run dates", (start.date(), all_rows.Date.max().date()), key=key + "dates"
    )
    show = all_rows[all_rows.Symbol.str.contains(symbol, regex=False)]
    if kinds:
        show = show[show.Kind.isin(kinds)]
    if len(dates) == 2:
        show = show[show.Date.between(*map(pd.Timestamp, dates))]
    show = show.iloc[::-1]
    st.dataframe(
        show,
        hide_index=True,
        width="stretch",
        column_config={"Date": st.column_config.DateColumn(format="MMM D, YYYY")},
    )
    export(show, "transactions")

with overview:
    left, right = st.columns([3, 1])
    left.subheader("Holdings")
    state = key + "prices"
    if right.button("Refresh prices", type="primary", width="stretch"):
        fetch.clear()
        # Expired options generally have no historical Yahoo data.
        symbols = set(
            df.loc[df.Quantity.ne(0) & ~df.Symbol.str.startswith("-"), "Symbol"]
        ) | {"SPY"}
        symbols.update(s for s, q, c in opening)
        positions, _, _ = ledger(df, opening)
        symbols.update(
            s for (s, short), (series, _) in positions.items() if series.iloc[-1]
        )
        with st.spinner("Getting daily closes from Yahoo Finance…"):
            try:
                data, stamp = fetch(tuple(sorted(symbols)), start, end)
                if data.empty:
                    st.error("No prices returned. Check connectivity and retry.")
                else:
                    st.session_state[state] = (data, stamp)
            except Exception as exc:  # noqa: BLE001 - keep offline analysis available on provider errors
                st.error(f"Price refresh failed. {exc}")
    quotes, stamp = st.session_state.get(state, (pd.DataFrame(), None))
    st.caption(
        f"Through {end:%d %b %Y}  ·  "
        + (
            f"Yahoo Finance refreshed {stamp:%d %b, %H:%M} local time"
            if stamp
            else "Select Refresh prices for Yahoo Finance closes and SPY. Until then, prices are last recorded trades."
        )
    )
    h, t, gains, issues = analyze(
        df, opening, quotes, np.nan if cash is None else cash, end
    )
    if initial is not None:
        t.iloc[0, t.columns.get_loc("Equity")] = initial
    t["Net funding"] = t.Flow.cumsum() + t.Equity.iloc[0]
    review = df.Kind.isin(["Corporate", "Review", "Exercise"])
    if issues or review.any():
        with warnings.expander(
            f"Review {len(issues)} inferred opening positions and {review.sum()} special events"
        ):
            st.write(
                "Inferred quantities are the minimum needed to match closes. Unknown costs are excluded from known gains. Corporate actions and exercises may require basis adjustments."
            )
            st.text("\n".join(issues))
            st.dataframe(
                df.loc[review, ["Date", "Action", "Symbol", "Quantity"]],
                hide_index=True,
            )
    if issues:
        st.warning(
            f"Estimated holdings · {len(issues)} positions needed inferred opening lots. Review them under Import transactions."
        )
    incomplete = h.Price.isna().any()
    if (h.Quote != "Market").any():
        st.warning(
            "Some quotes are missing, stale or based on trades. Allocation uses priced long positions only. Check the Quote and As of columns."
        )
    known = h["P&L"].sum(min_count=1) if len(h) else 0.0
    cards(
        [
            ("Estimated equity", t.Equity.iloc[-1]),
            ("Cash / margin", t.Cash.iloc[-1]),
            ("Known gross basis", h.Basis.sum(min_count=1) if len(h) else 0.0),
            ("Known unrealized P&L", known),
        ]
    )
    if len(h):
        longs = h[h.Value > 0].sort_values("Value", ascending=False)
        matched = h.loc[h["P&L"].notna(), "Basis"].sum()
        cards(
            [
                ("Open positions", str(len(h))),
                ("Net securities value", np.nan if incomplete else h.Value.sum()),
                (
                    "Known unrealized return",
                    f"{known / matched:.2%}" if matched else "—",
                ),
            ]
        )
        h["Weight %"] = longs.Value / longs.Value.sum() * 100
        a, b = st.columns(2)
        with a:
            st.markdown("#### Long allocation")
            if len(longs):
                chunks = longs.head(8).set_index("Symbol").Value.copy()
                if len(longs) > 8:
                    chunks.loc["Other"] = longs.Value.iloc[8:].sum()
                fig = px.pie(
                    names=chunks.index,
                    values=chunks.values,
                    hole=0.68,
                    color_discrete_sequence=palette,
                )
                fig.add_annotation(text=money(chunks.sum()), showarrow=False)
                chart(fig)
            else:
                st.info("No priced long positions.")
        with b:
            view = st.radio(
                "Breakdown",
                ["Top holdings", "Winners & losers"],
                horizontal=True,
                label_visibility="collapsed",
            )
            metric = "Value" if view == "Top holdings" else "P&L"
            plot = (
                longs.head(8)
                if metric == "Value"
                else h.dropna(subset=[metric]).sort_values(metric)
            )
            if len(plot) > 8:
                plot = pd.concat([plot.head(4), plot.tail(4)])
            if len(plot):
                plot = plot.sort_values(metric)
                fig = px.bar(plot, x=metric, y="Symbol", orientation="h")
                fig.update_traces(
                    marker_color=[
                        blue if metric == "Value" else green if v >= 0 else red
                        for v in plot[metric]
                    ]
                )
                fig.update_xaxes(tickprefix="$")
                chart(fig)
            else:
                st.info("No comparable positions.")
        st.markdown("#### Open positions")
        st.caption(
            "Basis includes trading fees. Short basis is opening proceeds. Options use 100 shares per contract. A blank means unavailable."
        )
        st.dataframe(
            h.style.map(
                lambda v: "color:" + (green if v >= 0 else red) if pd.notna(v) else "",
                subset=["P&L", "Return %", "Day %"],
            ).format(precision=2, na_rep="—"),
            hide_index=True,
            width="stretch",
        )
        export(h, "holdings")
    else:
        st.info("No open positions.")

with perf:
    st.subheader("Account performance")
    st.caption(f"Available history  ·  {start:%d %b %Y} – {end:%d %b %Y}  ·  USD")
    totals = df.groupby("Kind").Amount.sum()
    sales = totals.get("Sell", 0.0)
    income = totals.get("Dividend", 0.0) + totals.get("Income", 0.0)
    realized = gains.Gain.sum(min_count=1) if len(gains) else 0.0
    valid = (
        not incomplete
        and not t.Estimated.iloc[-1]
        and pd.notna(t.Equity.iloc[0])
        and (confirmed or (not issues and not review.any() and not t.Estimated.iloc[0]))
    )
    rate = annualized(t) if valid else None
    account_gain = t.Equity.iloc[-1] - t.Equity.iloc[0] - t.Flow.sum()
    cards(
        [
            ("Purchases (net cost)", -totals.get("Buy", 0.0)),
            ("Sales after fees", sales),
            ("Proceeds incl. income", sales + income),
            ("Annualized XIRR", "—" if rate is None else f"{rate:.2%}"),
        ]
    )
    cards(
        [
            ("Known realized P&L", realized),
            ("Net dividends", totals.get("Dividend", 0.0)),
            ("Interest & borrowing", totals.get("Interest", 0.0)),
            ("Net transfers", t.Flow.sum()),
            ("Account P&L", account_gain if valid else np.nan),
        ]
    )
    if rate is None:
        st.info(
            "XIRR needs opening equity, verified positions and transfers, a priced ending portfolio and cash flows of both signs. Review opening balances under Import transactions and refresh prices in Portfolio overview."
        )
    if issues or gains.Gain.isna().any() or review.any():
        st.warning(
            "Partial results · Known gains exclude unknown costs. Exercise premiums are recorded on the option close. Verify corporate actions and inferred positions."
        )
    st.markdown("#### Portfolio value")
    period = st.radio(
        "Chart window",
        ["1M", "3M", "6M", "YTD", "All", "Custom"],
        index=4,
        horizontal=True,
        label_visibility="collapsed",
    )
    window = t.copy()
    if period == "Custom":
        bounds = st.date_input(
            "Chart dates",
            (start.date(), end.date()),
            min_value=t.index[0].date(),
            max_value=end.date(),
        )
        if len(bounds) == 2:
            window = t.loc[str(bounds[0]) : str(bounds[1])]
    elif period == "YTD":
        window = t.loc[str(end.year) :]
    elif period != "All":
        window = t.loc[end - pd.DateOffset(months=int(period[0])) :]
    lines = window[["Equity", "Net funding"]].copy()
    if "Benchmark" in quotes:
        spy = quotes.Benchmark.dropna().reindex(window.index, method="ffill")
        first = window.Equity.first_valid_index()
        if first is not None and pd.notna(spy.loc[first]):
            shares = window.Flow.loc[first:].copy()
            shares.iloc[0] = window.Equity.loc[first]
            lines["SPY with same flows"] = (shares / spy.loc[first:]).cumsum() * spy
    if lines.Equity.notna().any():
        chart(
            px.line(
                lines.dropna(axis=1, how="all"),
                labels={"value": "USD", "index": "", "variable": ""},
                color_discrete_sequence=palette,
            ).update_layout(hovermode="x unified"),
            380,
        )
    else:
        st.info(
            "No complete daily values. Refresh prices and check for missing quotes."
        )
    st.caption(
        f"{window.Estimated.sum()} days with trade-based, stale or missing prices. Gaps indicate incomplete valuations. Cash uses reported balances carried forward. SPY reinvests dividends and matches transfers from the first valued day."
    )
    monthly = (
        (t.Equity.diff() - t.Flow).resample("ME").agg(lambda x: x.sum(skipna=False))
    )
    dividends = df[df.Kind == "Dividend"].set_index("Date").Amount.resample("ME").sum()
    for col, title, series in zip(
        st.columns(2),
        ["Monthly P&L after transfers", "Monthly dividends"],
        [monthly, dividends],
    ):
        with col:
            st.markdown("#### " + title)
            series = series.dropna()
            if len(series):
                fig = px.bar(
                    x=series.index.strftime("%b %Y"),
                    y=series.values,
                    labels={"x": "", "y": "USD"},
                )
                fig.update_traces(
                    marker_color=[green if x >= 0 else red for x in series]
                )
                chart(fig, 250)
            else:
                st.caption("No complete observations.")
    with st.expander("Realized gains by ticker · including closed positions"):
        st.dataframe(
            gains.groupby("Symbol").Gain.sum(min_count=1).reset_index(), hide_index=True
        )
    export(t.rename_axis("Date").reset_index(), "daily_values")

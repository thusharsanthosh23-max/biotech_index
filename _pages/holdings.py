"""
pages/holdings.py
Holdings — live price table from data.xlsx, price history chart, thesis summary.
All numbers read from data automatically — no hardcoding.
"""

import streamlit as st
import pandas as pd
import plotly.graph_objects as go
from utils.helpers import (
    load_excel_data, load_theses, WATCHLIST, TICKER_COLORS, chart_layout,
    TEXT_DIM, TEXT_MAIN, BORDER_CLR, PANEL_BG
)


def render():
    st.title("Holdings")
    st.markdown(
        "<p style='color:#8b949e;margin-top:-12px'>9-stock equal-weight watchlist · Prices updated via update_data.py</p>",
        unsafe_allow_html=True
    )

    _, _, _, factor, prices = load_excel_data()
    theses = load_theses()

    if factor is None:
        st.error("Could not load factor data.")
        return

    # ── Holdings table — all from Factor_Data sheet ───────────────────────
    holdings = factor[factor["Ticker"].isin(WATCHLIST)].copy()

    def fmt_mktcap(x):
        try:
            x = float(x)
            if x >= 1e9:
                return f"${x/1e9:.1f}B"
            elif x >= 1e6:
                return f"${x/1e6:.0f}M"
            return "—"
        except Exception:
            return "—"

    def fmt_price(x):
        try:
            return f"${float(x):.2f}"
        except Exception:
            return "—"

    def fmt_pe(x):
        try:
            return f"{float(x):.1f}x"
        except Exception:
            return "—"

    def fmt_range(row):
        try:
            lo = float(row["52W Low"])
            hi = float(row["52W High"])
            return f"${lo:.2f} – ${hi:.2f}"
        except Exception:
            return "—"

    holdings["Current Price"] = holdings["Current Price"].apply(fmt_price)
    holdings["Market Cap"]    = holdings["Market Cap"].apply(fmt_mktcap)
    holdings["P/E"]           = holdings["P/E"].apply(fmt_pe)
    holdings["52W Range"]     = holdings.apply(fmt_range, axis=1)
    holdings["Theme"]         = holdings["Ticker"].map(
        {t: d.get("theme", "") for t, d in theses.items()}
    )

    # Add % from 52W low and high for context
    def pct_from_low(row):
        try:
            price = float(factor[factor["Ticker"] == row["Ticker"]]["Current Price"].values[0])
            low   = float(factor[factor["Ticker"] == row["Ticker"]]["52W Low"].values[0])
            return f"+{((price - low) / low * 100):.0f}% from low"
        except Exception:
            return "—"

    st.dataframe(
        holdings[["Ticker", "Company / ETF", "Theme", "Current Price", "Market Cap", "P/E", "52W Range"]].reset_index(drop=True),
        use_container_width=True,
        hide_index=True
    )

    # ── Last updated timestamp ────────────────────────────────────────────
    try:
        import os
        data_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "data.xlsx")
        mtime = os.path.getmtime(data_path)
        import datetime
        updated = datetime.datetime.fromtimestamp(mtime).strftime("%B %d, %Y %H:%M")
        st.markdown(f"<p style='color:{TEXT_DIM};font-size:12px'>Data last refreshed: {updated} · Run update_data.py to refresh</p>", unsafe_allow_html=True)
    except Exception:
        pass

    st.markdown("---")

    # ── Individual price chart + thesis ───────────────────────────────────
    st.subheader("Individual Stock Price History")

    ticker = st.selectbox(
        "Select ticker",
        WATCHLIST,
        format_func=lambda t: f"{t} — {theses.get(t, {}).get('name', t)}"
    )

    color = TICKER_COLORS.get(ticker, "#58a6ff")
    hex_c = color.lstrip("#")
    r, g, b = int(hex_c[0:2], 16), int(hex_c[2:4], 16), int(hex_c[4:6], 16)

    if prices is not None and ticker in prices.columns:
        price_data = prices[["Month", ticker]].dropna()
        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=price_data["Month"],
            y=price_data[ticker],
            fill="tozeroy",
            fillcolor=f"rgba({r},{g},{b},0.08)",
            line=dict(color=color, width=2),
            hovertemplate=f"<b>{ticker}</b><br>%{{x|%b %Y}}<br>${{y:.2f}}<extra></extra>"
        ))
        layout = chart_layout(height=260, legend=False)
        layout["yaxis"]["tickprefix"] = "$"
        fig.update_layout(**layout)
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info(f"No price history found for {ticker}.")

    # ── Current price callout ─────────────────────────────────────────────
    ticker_row = factor[factor["Ticker"] == ticker]
    if not ticker_row.empty:
        try:
            cur_price = float(ticker_row["Current Price"].values[0])
            mktcap    = float(ticker_row["Market Cap"].values[0])
            low52     = float(ticker_row["52W Low"].values[0])
            high52    = float(ticker_row["52W High"].values[0])
            pct_low   = (cur_price - low52) / low52 * 100
            pct_high  = (cur_price - high52) / high52 * 100

            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Current Price", f"${cur_price:.2f}")
            c2.metric("Market Cap", f"${mktcap/1e9:.1f}B" if mktcap >= 1e9 else f"${mktcap/1e6:.0f}M")
            c3.metric("vs 52W Low",  f"${low52:.2f}",  f"+{pct_low:.0f}%")
            c4.metric("vs 52W High", f"${high52:.2f}", f"{pct_high:.0f}%")
        except Exception:
            pass

    # ── Thesis card ───────────────────────────────────────────────────────
    t = theses.get(ticker, {})
    if t:
        st.markdown(f"""
        <div style='display:flex;align-items:center;gap:10px;margin-bottom:8px;margin-top:12px'>
            <span class='ticker-badge' style='border-color:{color};color:{color}'>{ticker}</span>
            <span style='color:{TEXT_DIM};font-size:13px'>{t.get('theme','')}</span>
        </div>
        <div class='thesis-card' style='border-left-color:{color}'>{t.get('thesis','')}</div>
        """, unsafe_allow_html=True)
    else:
        st.info("No thesis data. Add this ticker to data/theses.json.")

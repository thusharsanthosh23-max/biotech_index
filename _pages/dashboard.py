"""
pages/dashboard.py
Dashboard — KPI metrics and performance charts, all pulled live from data.
No hardcoded numbers — everything reads from data/data.xlsx automatically.
"""

import streamlit as st
import plotly.graph_objects as go
from utils.helpers import (
    load_excel_data, chart_layout,
    TEXT_DIM, TEXT_MAIN, BORDER_CLR, PANEL_BG
)


def _fmt_pct(val, multiply=True):
    try:
        v = float(val) * (100 if multiply else 1)
        return f"{v:.1f}%"
    except Exception:
        return "—"


def _fmt_pp(a, b, multiply=True):
    """Format percentage point difference between two values."""
    try:
        va = float(a) * (100 if multiply else 1)
        vb = float(b) * (100 if multiply else 1)
        diff = va - vb
        sign = "+" if diff >= 0 else ""
        return f"{sign}{diff:.0f}pp"
    except Exception:
        return "—"


def render():
    stats_df, idx_df, dd_df, factor, prices = load_excel_data()

    if stats_df is None:
        st.error("Could not load data. Ensure data/data.xlsx exists.")
        return

    # ── Pull stats dynamically ────────────────────────────────────────────
    def get_stat(label, col):
        row = stats_df[stats_df["Portfolio / Benchmark"].str.contains(label, na=False)]
        if row.empty:
            return None
        try:
            return float(row.iloc[0][col])
        except Exception:
            return None

    wl_ret    = get_stat("Watchlist", "Total Return")
    wl_cagr   = get_stat("Watchlist", "CAGR")
    wl_vol    = get_stat("Watchlist", "Volatility")
    wl_mdd    = get_stat("Watchlist", "Max Drawdown")
    wl_sharpe = get_stat("Watchlist", "Sharpe (4% rf)")
    xbi_ret   = get_stat("XBI", "Total Return")
    xbi_cagr  = get_stat("XBI", "CAGR")
    xbi_mdd   = get_stat("XBI", "Max Drawdown")
    spy_sharpe= get_stat("SPY", "Sharpe (4% rf)")
    ibb_ret   = get_stat("IBB", "Total Return")
    spy_ret   = get_stat("SPY", "Total Return")

    # Format for display
    wl_ret_str    = _fmt_pct(wl_ret)
    xbi_ret_str   = _fmt_pct(xbi_ret)
    ibb_ret_str   = _fmt_pct(ibb_ret)
    spy_ret_str   = _fmt_pct(spy_ret)
    ret_vs_xbi    = _fmt_pp(wl_ret, xbi_ret)
    cagr_vs_xbi   = _fmt_pp(wl_cagr, xbi_cagr)
    mdd_vs_xbi    = _fmt_pp(wl_mdd, xbi_mdd)
    sharpe_vs_spy = f"vs SPY {_fmt_pct(spy_sharpe, multiply=False)}" if spy_sharpe else "—"

    st.title("Biotech Watchlist Index")
    st.markdown(
        "<p style='color:#8b949e;margin-top:-12px'>Equal-weight 9-stock watchlist · Backtested June 2024 – present</p>",
        unsafe_allow_html=True
    )

    st.markdown(
        f"<div class='perf-callout'>📈 Watchlist returned {wl_ret_str} vs. XBI {xbi_ret_str} · IBB {ibb_ret_str} · SPY {spy_ret_str}</div>",
        unsafe_allow_html=True
    )
    st.markdown("<br>", unsafe_allow_html=True)

    # ── KPI metrics ───────────────────────────────────────────────────────
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Total Return",   wl_ret_str,              f"{ret_vs_xbi} vs XBI")
    col2.metric("CAGR",           _fmt_pct(wl_cagr),       f"{cagr_vs_xbi} vs XBI")
    col3.metric("Sharpe Ratio",   f"{wl_sharpe:.2f}" if wl_sharpe else "—", sharpe_vs_spy)
    col4.metric("Max Drawdown",   _fmt_pct(wl_mdd),        f"{mdd_vs_xbi} vs XBI")

    st.markdown("---")

    # ── Cumulative performance chart ───────────────────────────────────────
    st.subheader("Cumulative Performance (Base 100)")

    colors = {
        "Watchlist Index": "#58a6ff",
        "XBI Index":       "#f78166",
        "IBB Index":       "#d2a8ff",
        "SPY Index":       "#7ee787",
    }
    labels = {
        "Watchlist Index": "Watchlist",
        "XBI Index":       "XBI",
        "IBB Index":       "IBB",
        "SPY Index":       "SPY",
    }

    fig = go.Figure()
    for col, color in colors.items():
        if col not in idx_df.columns:
            continue
        fig.add_trace(go.Scatter(
            x=idx_df["Month"],
            y=idx_df[col],
            name=labels[col],
            line=dict(color=color, width=2.5 if col == "Watchlist Index" else 1.5),
            hovertemplate=f"<b>{labels[col]}</b><br>%{{x|%b %Y}}<br>Index: %{{y:.1f}}<extra></extra>"
        ))

    fig.update_layout(**chart_layout(height=380))
    st.plotly_chart(fig, use_container_width=True)

    # ── Drawdown chart ────────────────────────────────────────────────────
    st.subheader("Drawdown from Peak")

    dd_colors = {
        "Watchlist DD": "#58a6ff",
        "XBI DD":       "#f78166",
        "IBB DD":       "#d2a8ff",
        "SPY DD":       "#7ee787",
    }
    dd_labels = {"Watchlist DD": "Watchlist", "XBI DD": "XBI", "IBB DD": "IBB", "SPY DD": "SPY"}
    fill_colors = {
        "Watchlist DD": "rgba(88,166,255,0.08)",
        "XBI DD":       "rgba(247,129,102,0.08)",
        "IBB DD":       "rgba(210,168,255,0.08)",
        "SPY DD":       "rgba(126,231,135,0.08)",
    }

    fig2 = go.Figure()
    for col, color in dd_colors.items():
        if col not in dd_df.columns:
            continue
        fig2.add_trace(go.Scatter(
            x=dd_df["Month"],
            y=dd_df[col] * 100,
            name=dd_labels[col],
            fill="tozeroy",
            fillcolor=fill_colors[col],
            line=dict(color=color, width=1.5),
            hovertemplate=f"<b>{dd_labels[col]}</b><br>%{{x|%b %Y}}<br>DD: %{{y:.1f}}%<extra></extra>"
        ))

    layout2 = chart_layout(height=260)
    layout2["yaxis"]["ticksuffix"] = "%"
    fig2.update_layout(**layout2)
    st.plotly_chart(fig2, use_container_width=True)

    # ── Stats table ───────────────────────────────────────────────────────
    st.subheader("Summary Statistics")

    display_stats = stats_df.copy()
    try:
        display_stats["Total Return"]   = (display_stats["Total Return"].astype(float) * 100).map("{:.1f}%".format)
        display_stats["CAGR"]           = (display_stats["CAGR"].astype(float) * 100).map("{:.1f}%".format)
        display_stats["Volatility"]     = (display_stats["Volatility"].astype(float) * 100).map("{:.1f}%".format)
        display_stats["Sharpe (4% rf)"] = display_stats["Sharpe (4% rf)"].astype(float).map("{:.2f}".format)
        display_stats["Max Drawdown"]   = (display_stats["Max Drawdown"].astype(float) * 100).map("{:.1f}%".format)
    except Exception as e:
        st.warning(f"Stats formatting issue: {e}")

    st.dataframe(display_stats, use_container_width=True, hide_index=True)

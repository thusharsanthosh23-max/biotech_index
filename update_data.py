"""
update_data.py
=============
Run this script locally to refresh all price and financial data automatically.

Usage:
    pip install yfinance openpyxl pandas
    python update_data.py

What it does:
    1. Pulls current prices, market caps, 52W high/low, P/E from yfinance
    2. Pulls full monthly price history for all 9 tickers + 3 benchmarks
    3. Rewrites data/data.xlsx (Factor_Data and Monthly_Prices sheets)
    4. Prints a summary so you can verify before pushing to GitHub

After running:
    git add data/data.xlsx
    git commit -m "data refresh YYYY-MM-DD"
    git push
"""

import yfinance as yf
import pandas as pd
import numpy as np
from datetime import datetime, date
from dateutil.relativedelta import relativedelta
import os
import warnings
warnings.filterwarnings("ignore")

# ── Config ────────────────────────────────────────────────────────────────────

WATCHLIST   = ["NBTX", "IONS", "CYTK", "GRAL", "CDNA", "CTMX", "GPCR", "IDYA", "NRIX"]
BENCHMARKS  = ["XBI", "IBB", "SPY"]
ALL_TICKERS = WATCHLIST + BENCHMARKS

COMPANY_NAMES = {
    "NBTX": "Nanobiotix",
    "IONS": "Ionis Pharmaceuticals",
    "CYTK": "Cytokinetics",
    "GRAL": "GRAIL",
    "CDNA": "CareDx",
    "CTMX": "CytomX Therapeutics",
    "GPCR": "Structure Therapeutics",
    "IDYA": "IDEAYA Biosciences",
    "NRIX": "Nurix Therapeutics",
    "XBI":  "SPDR S&P Biotech ETF",
    "IBB":  "iShares Biotechnology ETF",
    "SPY":  "SPDR S&P 500 ETF",
}

DATA_PATH = os.path.join(os.path.dirname(__file__), "data", "data.xlsx")

# Backtest start date — keep consistent
BACKTEST_START = "2024-06-01"

# ── Helper: safe float ────────────────────────────────────────────────────────

def safe_float(val, default=None):
    try:
        v = float(val)
        return None if np.isnan(v) or np.isinf(v) else v
    except Exception:
        return default

# ── Step 1: Pull factor data ──────────────────────────────────────────────────

def pull_factor_data():
    print("\n[1/3] Pulling current factor data from yfinance...")
    rows = []
    for ticker in ALL_TICKERS:
        try:
            t = yf.Ticker(ticker)
            info = t.info
            price       = safe_float(info.get("currentPrice") or info.get("regularMarketPrice"))
            mktcap      = safe_float(info.get("marketCap"))
            pe          = safe_float(info.get("trailingPE") or info.get("forwardPE"))
            low52       = safe_float(info.get("fiftyTwoWeekLow"))
            high52      = safe_float(info.get("fiftyTwoWeekHigh"))
            prev_close  = safe_float(info.get("previousClose"))
            volume      = safe_float(info.get("volume"))
            avg_volume  = safe_float(info.get("averageVolume"))
            cash        = safe_float(info.get("totalCash"))
            debt        = safe_float(info.get("totalDebt"))
            revenue     = safe_float(info.get("totalRevenue"))
            gross_margin= safe_float(info.get("grossMargins"))
            shares      = safe_float(info.get("sharesOutstanding"))

            rows.append({
                "Ticker":           ticker,
                "Company / ETF":    COMPANY_NAMES.get(ticker, ticker),
                "Current Price":    price,
                "Market Cap":       mktcap,
                "P/E":              pe,
                "52W Low":          low52,
                "52W High":         high52,
                "Prev Close":       prev_close,
                "Volume":           volume,
                "Avg Volume":       avg_volume,
                "Total Cash ($M)":  round(cash / 1e6, 1) if cash else None,
                "Total Debt ($M)":  round(debt / 1e6, 1) if debt else None,
                "Revenue ($M)":     round(revenue / 1e6, 1) if revenue else None,
                "Gross Margin":     round(gross_margin * 100, 1) if gross_margin else None,
                "Shares Out (M)":   round(shares / 1e6, 1) if shares else None,
            })
            print(f"  ✓ {ticker:6s}  ${price or '—'}")
        except Exception as e:
            print(f"  ✗ {ticker:6s}  Error: {e}")
            rows.append({"Ticker": ticker, "Company / ETF": COMPANY_NAMES.get(ticker, ticker)})

    return pd.DataFrame(rows)


# ── Step 2: Pull monthly price history ───────────────────────────────────────

def pull_monthly_prices():
    print("\n[2/3] Pulling monthly price history from yfinance...")
    all_prices = {}

    for ticker in ALL_TICKERS:
        try:
            t = yf.Ticker(ticker)
            hist = t.history(start=BACKTEST_START, interval="1mo")
            if hist.empty:
                print(f"  ✗ {ticker:6s}  No data")
                continue
            # Use month-end adjusted close
            monthly = hist["Close"].copy()
            monthly.index = monthly.index.to_period("M").to_timestamp("M")
            all_prices[ticker] = monthly
            print(f"  ✓ {ticker:6s}  {len(monthly)} months")
        except Exception as e:
            print(f"  ✗ {ticker:6s}  Error: {e}")

    prices_df = pd.DataFrame(all_prices)
    prices_df.index.name = "Month"
    prices_df = prices_df.reset_index()
    prices_df["Month"] = prices_df["Month"].dt.strftime("%Y-%m")
    return prices_df


# ── Step 3: Compute backtest stats ───────────────────────────────────────────

def compute_backtest(prices_df):
    print("\n[3/3] Computing backtest statistics...")

    index_cols = {
        "Watchlist Index": WATCHLIST,
        "XBI Index":       ["XBI"],
        "IBB Index":       ["IBB"],
        "SPY Index":       ["SPY"],
    }

    # Build equal-weight watchlist index
    price_data = prices_df.set_index("Month").copy()
    for col in WATCHLIST + BENCHMARKS:
        price_data[col] = pd.to_numeric(price_data.get(col, pd.Series(dtype=float)), errors="coerce")

    # Monthly returns for each
    returns = price_data.pct_change()

    # Watchlist = equal-weight average of available returns
    watchlist_returns = returns[WATCHLIST].mean(axis=1)
    xbi_returns = returns["XBI"]
    ibb_returns = returns["IBB"]
    spy_returns = returns["SPY"]

    def cum_index(ret_series, start=100):
        return (1 + ret_series.fillna(0)).cumprod() * start

    def stats(ret_series, label):
        total = (1 + ret_series.fillna(0)).prod() - 1
        n_months = ret_series.count()
        cagr = (1 + total) ** (12 / max(n_months, 1)) - 1
        vol = ret_series.std() * np.sqrt(12)
        rf = 0.04
        sharpe = (cagr - rf) / vol if vol > 0 else 0
        # Max drawdown
        cum = cum_index(ret_series)
        roll_max = cum.cummax()
        dd = (cum - roll_max) / roll_max
        mdd = dd.min()
        return {
            "Portfolio / Benchmark": label,
            "Total Return": round(total, 6),
            "CAGR": round(cagr, 6),
            "Volatility": round(vol, 6),
            "Sharpe (4% rf)": round(sharpe, 6),
            "Max Drawdown": round(mdd, 6),
        }

    stats_rows = [
        stats(watchlist_returns, "Equal-Weight Watchlist"),
        stats(xbi_returns, "XBI"),
        stats(ibb_returns, "IBB"),
        stats(spy_returns, "SPY"),
    ]
    stats_df = pd.DataFrame(stats_rows)

    # Build cumulative index table
    idx_df = pd.DataFrame({
        "Month":          price_data.index,
        "Watchlist Index": cum_index(watchlist_returns).values,
        "XBI Index":      cum_index(xbi_returns).values,
        "IBB Index":      cum_index(ibb_returns).values,
        "SPY Index":      cum_index(spy_returns).values,
    })

    # Drawdown table
    def dd_series(ret_series):
        cum = cum_index(ret_series)
        roll_max = cum.cummax()
        return ((cum - roll_max) / roll_max)

    dd_df = pd.DataFrame({
        "Month":       price_data.index,
        "Watchlist DD": dd_series(watchlist_returns).values,
        "XBI DD":      dd_series(xbi_returns).values,
        "IBB DD":      dd_series(ibb_returns).values,
        "SPY DD":      dd_series(spy_returns).values,
    })

    return stats_df, idx_df, dd_df


# ── Step 4: Write to Excel ────────────────────────────────────────────────────

def write_excel(factor_df, prices_df, stats_df, idx_df, dd_df):
    print(f"\nWriting to {DATA_PATH}...")

    # Load existing workbook to preserve other sheets (Methodology, Sources, etc.)
    try:
        existing = pd.read_excel(DATA_PATH, sheet_name=None, header=None)
        preserve_sheets = {k: v for k, v in existing.items()
                          if k not in ["Factor_Data", "Monthly_Prices", "Backtest", "Monthly_Returns"]}
    except Exception:
        preserve_sheets = {}

    with pd.ExcelWriter(DATA_PATH, engine="openpyxl") as writer:
        # Factor data
        factor_df.to_excel(writer, sheet_name="Factor_Data", index=False)

        # Monthly prices
        prices_df.to_excel(writer, sheet_name="Monthly_Prices", index=False)

        # Backtest sheet — write stats table, then index series, then drawdown side by side
        ws_name = "Backtest"
        # Title row
        title_df = pd.DataFrame([["Equal-Weight Watchlist vs Benchmarks"]])
        title_df.to_excel(writer, sheet_name=ws_name, startrow=0, index=False, header=False)
        # Stats
        stats_df.to_excel(writer, sheet_name=ws_name, startrow=2, index=False)
        # Index series (col 7 = H)
        idx_df.to_excel(writer, sheet_name=ws_name, startrow=2, startcol=7, index=False)
        # Drawdown (col 13 = N)
        dd_df.to_excel(writer, sheet_name=ws_name, startrow=2, startcol=13, index=False)

        # Monthly returns
        price_data = prices_df.set_index("Month")
        returns_df = price_data.pct_change().reset_index()
        returns_df.to_excel(writer, sheet_name="Monthly_Returns", index=False)

        # Preserve other sheets
        for sheet_name, df in preserve_sheets.items():
            df.to_excel(writer, sheet_name=sheet_name, index=False, header=False)

    print(f"  ✓ Saved successfully")


# ── Main ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("=" * 60)
    print(f"Biotech Index Data Refresh — {date.today()}")
    print("=" * 60)

    factor_df           = pull_factor_data()
    prices_df           = pull_monthly_prices()
    stats_df, idx_df, dd_df = compute_backtest(prices_df)
    write_excel(factor_df, prices_df, stats_df, idx_df, dd_df)

    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    print(factor_df[["Ticker", "Current Price", "Market Cap"]].to_string(index=False))
    print("\nBacktest stats:")
    print(stats_df[["Portfolio / Benchmark", "Total Return", "CAGR", "Sharpe (4% rf)"]].to_string(index=False))
    print(f"\n✓ Done. Push data/data.xlsx to GitHub to update the site.")
    print("  git add data/data.xlsx && git commit -m 'data refresh' && git push")

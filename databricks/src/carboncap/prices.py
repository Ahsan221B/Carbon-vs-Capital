"""Price providers behind one small interface (ADR 0004)."""

from __future__ import annotations

import time
from datetime import date, timedelta
from typing import Callable, Protocol

import pandas as pd

COLUMNS = ["ticker", "trade_date", "open", "high", "low", "close", "adj_close", "volume", "provider"]


class PriceSource(Protocol):
    name: str

    def fetch(self, ticker: str, start: date, end: date) -> pd.DataFrame: ...


class YFinanceSource:
    """Daily prices from Yahoo Finance. Both the raw and the adjusted close are kept."""

    name = "yfinance"

    def fetch(self, ticker: str, start: date, end: date) -> pd.DataFrame:
        import yfinance as yf

        # Yahoo writes share classes with a hyphen, SEC does too, so BRK-B needs no change
        raw = yf.Ticker(ticker).history(
            start=start.isoformat(), end=(end + timedelta(days=1)).isoformat(),
            auto_adjust=False, actions=False, raise_errors=True,
        )
        return self.normalise(raw, ticker)

    def normalise(self, raw: pd.DataFrame, ticker: str) -> pd.DataFrame:
        if raw.empty:
            return pd.DataFrame(columns=COLUMNS)
        out = raw.reset_index().rename(columns={
            "Date": "trade_date", "Open": "open", "High": "high", "Low": "low",
            "Close": "close", "Adj Close": "adj_close", "Volume": "volume",
        })
        out["trade_date"] = pd.to_datetime(out["trade_date"]).dt.date.astype(str)
        out["ticker"] = ticker
        out["provider"] = self.name
        return out[COLUMNS]


def start_date(watermark: str | None, default_start: date, overlap_days: int = 10) -> date:
    """Go back a few days from the watermark, because late corrections do happen."""
    if not watermark:
        return default_start
    return date.fromisoformat(watermark) - timedelta(days=overlap_days)


def fetch_all(
    source: PriceSource, tickers: list[str], start: date, end: date,
    pause: float = 0.3, retries: int = 3, sleep: Callable[[float], None] = time.sleep,
) -> tuple[pd.DataFrame, dict[str, str]]:
    """Fetch one ticker at a time with retries. Returns the prices and the tickers that failed."""
    frames, failed = [], {}
    for ticker in tickers:
        for attempt in range(1, retries + 1):
            try:
                frame = source.fetch(ticker, start, end)
                if frame.empty:
                    raise ValueError("no rows returned")
                frames.append(frame)
                break
            except Exception as error:  # a provider can fail in many ways, I record all of them
                if attempt == retries:
                    failed[ticker] = f"{type(error).__name__}: {error}"[:300]
                else:
                    sleep(2 ** attempt)
        sleep(pause)
    prices = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=COLUMNS)
    return prices, failed


def adjusted_history_changed(prices: pd.DataFrame, stored: pd.DataFrame, tolerance: float = 0.0005) -> list[str]:
    """Tickers whose adjusted close for a stored day no longer matches.

    A dividend or a split rewrites the whole adjusted history, so an overlap of a few days
    is not enough for these tickers. The job fetches them again from the beginning.
    """
    if prices.empty or stored.empty:
        return []
    both = prices.merge(stored, on=["ticker", "trade_date"], suffixes=("", "_stored"))
    moved = (both["adj_close"] / both["adj_close_stored"] - 1).abs() > tolerance
    return sorted(both.loc[moved, "ticker"].unique())

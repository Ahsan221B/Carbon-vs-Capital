from datetime import date

import pandas as pd

from carboncap.prices import COLUMNS, YFinanceSource, adjusted_history_changed, fetch_all, start_date

DAY = date(2024, 1, 2)


class Fake:
    name = "fake"

    def __init__(self, fail_times=None):
        self.fail_times, self.calls = dict(fail_times or {}), []

    def fetch(self, ticker, start, end):
        self.calls.append(ticker)
        if self.fail_times.get(ticker, 0) > 0:
            self.fail_times[ticker] -= 1
            raise ConnectionError("rate limited")
        return pd.DataFrame([[ticker, "2024-01-02", 1, 1, 1, 1, 1, 5, "fake"]], columns=COLUMNS)


def test_a_temporary_error_is_retried():
    source = Fake({"A": 2})
    prices, failed = fetch_all(source, ["A", "B"], DAY, DAY, sleep=lambda s: None)
    assert list(prices.ticker) == ["A", "B"] and failed == {} and source.calls == ["A", "A", "A", "B"]


def test_a_permanent_error_is_reported_and_does_not_stop_the_rest():
    prices, failed = fetch_all(Fake({"A": 9}), ["A", "B"], DAY, DAY, sleep=lambda s: None)
    assert list(prices.ticker) == ["B"] and "rate limited" in failed["A"]


def test_start_goes_back_a_few_days_from_the_watermark():
    assert start_date("2024-03-15", DAY) == date(2024, 3, 5)
    assert start_date("", DAY) == DAY


def test_a_rewritten_adjusted_close_is_noticed():
    stored = pd.DataFrame({"ticker": ["A", "B"], "trade_date": ["2024-01-02"] * 2, "adj_close": [10.0, 20.0]})
    assert adjusted_history_changed(stored.assign(adj_close=[9.9, 20.0]), stored) == ["A"]


def test_yahoo_columns_are_renamed():
    raw = pd.DataFrame({"Open": [1.0], "High": [2.0], "Low": [0.5], "Close": [1.5], "Adj Close": [1.4], "Volume": [10]},
                       index=pd.DatetimeIndex(["2024-01-02"], name="Date", tz="America/New_York"))
    out = YFinanceSource().normalise(raw, "DUK")
    assert list(out.columns) == COLUMNS and out.trade_date[0] == "2024-01-02" and out.provider[0] == "yfinance"

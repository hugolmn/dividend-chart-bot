import pandas as pd

from dividend_chart.data import process_dividend_history


def history(years=16, quarterly=0.5):
    idx = pd.date_range("2010-01-04", periods=years * 252, freq="B",
                        tz="America/New_York")
    h = pd.DataFrame({"Close": 100.0, "Dividends": 0.0}, index=idx)
    h.index.name = "Date"
    h.loc[h.index[::63], "Dividends"] = quarterly
    return h


def test_yearly_dividends():
    d = process_dividend_history(history())
    assert (d.YearlyDividends > 0).all()
    assert abs(d.YearlyDividends.iloc[-1] - 2.0) < 0.6


def test_not_enough_history():
    try:
        process_dividend_history(history(years=1))
    except (ValueError, IndexError):
        return
    raise AssertionError("expected an error for short history")


def test_special_dividend_capped():
    h = history()
    h.loc[h.index[-63], "Dividends"] = 30.0  # special, then reverts
    d = process_dividend_history(h)
    assert abs(d.YearlyDividends.iloc[-1] - 2.0) < 0.6


def test_level_shift_kept():
    h = history()
    h.loc[h.index[::63][-8:-4], "Dividends"] = 2.0  # stays high afterwards
    d = process_dividend_history(h)
    assert d.YearlyDividends.max() > 6.0

"""Shared dividend data logic for the X bot and the Streamlit app.

One definition of the dividend math, so the chart posted on X and the
interactive chart can never disagree on bounds, median or percentile.
"""
import datetime

import numpy as np
import pandas as pd
import yfinance as yf

from dividend_chart.theme import PALETTE  # noqa: F401  (re-export)

def load_ticker_data(ticker: str, period: str) -> pd.DataFrame:
    """
    Returns stock history from a ticker and a period.

    Parameters:
    ----------
    - ticker: str
        Ticker from yahoo finance
    - period: str
        Period to collect data from (ytd, 1wk, 1m, 6m, 1y, 10y, ..., max)

    Returns:
    -------
    - pd.DataFrame containing stock historical data
    """
    return yf.Ticker(ticker).history(
        period=period,
        auto_adjust=False
    )

def cap_special_dividends(paid: pd.Series) -> pd.Series:
    """
    Cap special dividends at the regular distribution level.

    A special dividend is not regular yield: Costco paid $30 in
    Nov 2026 against a $1.47 quarterly regular dividend, which
    annualised to a fake 11% yield. Any distribution above three
    times the median of the previous eight is capped at that
    median, but only when the following distributions revert to
    the regular level (or it is the latest one): a level shift
    such as an initiation jump or a resumption after a cut stays
    high afterwards and is left alone.
    """
    paid = paid.copy()
    for i in range(4, len(paid)):
        regular = paid.iloc[max(0, i - 8):i].median()
        if paid.iloc[i] <= 3 * regular:
            continue
        following = paid.iloc[i + 1:i + 3]
        if len(following) and following.median() > 1.5 * regular:
            continue
        paid.iloc[i] = regular
    return paid

def process_dividend_history(history: pd.DataFrame) -> pd.DataFrame:
    # Get df with dividend distributions, specials capped so they
    # do not annualise into a fake regular yield
    dividends = cap_special_dividends(
        history.loc[history.Dividends > 0, 'Dividends']).to_frame()

    # Keep one distribution per month
    dividends['Month'] = dividends.index.tz_localize(None).to_period('M')
    dividends = (dividends
        .reset_index()
        .groupby('Month', as_index=False)
        .first()
        .set_index('Date')
        .drop(columns=['Month'])
    )

    if len(dividends) < 4:
        raise ValueError('Not enough dividend history')

    # Count distributions per year
    yearly_distributions = dividends.groupby(dividends.index.year).Dividends.count()
    # First and current year do not have all distributions, use next and previous year's numbers
    yearly_distributions.iloc[0] = yearly_distributions.iloc[1]
    yearly_distributions.iloc[-1] = yearly_distributions.iloc[-2]
    # Map values
    dividends['AnnualDividendCount'] = dividends.index.year.map(yearly_distributions)
    dividends['AnnualDividendCount'] = pd.cut(
        dividends.AnnualDividendCount,
        bins=[-np.inf, 0, 1, 2, 3, 4, 8, 12],
        labels=[0, 1, 2, 4, 4, 4, 12],
        ordered=False,
    ).astype(int)

    dividends['SmoothedDividends'] = (dividends
        .Dividends
        .rolling(5, center=True)
        .median()
    )
    dividends['SmoothedDividends'] = dividends.SmoothedDividends.combine_first(dividends.Dividends)

    dividends['YearlyDividends'] = np.where(
        dividends.AnnualDividendCount <= 3,
        dividends.index.year.map(dividends.groupby(dividends.index.year).Dividends.sum()),
        dividends.SmoothedDividends * dividends.AnnualDividendCount
    )

    # Get at least one full year
    dividends = dividends.loc[dividends.index > dividends.index[0] + datetime.timedelta(days=365)]
    if len(dividends) == 0:
        raise ValueError('Not enough dividend history')

    # Growth in dividends since beginning of timeframe
    dividends['DivGrowth'] = dividends['YearlyDividends'] / dividends['YearlyDividends'].iloc[0] - 1
    dividends = dividends.reset_index()

    return dividends

def yield_history(history: pd.DataFrame) -> pd.DataFrame:
    """
    Daily price and dividend yield frame behind every chart.

    One preparation for the X chart, the newsletter, the screening
    scan and the Streamlit app, so bounds, median and percentile
    can never disagree between surfaces. The window is truncated
    to the current uninterrupted dividend-paying era: after a
    suspension long enough for the yearly dividend to fall to
    zero (Comcast paid nothing for years before resuming), the
    earlier era describes a different company. Token-dividend
    initiation years are dropped the same way everywhere: the
    leading stretch paying under 5% of today's yearly dividend,
    at most 5 years of it, always keeping at least 10.
    """
    dividends = process_dividend_history(history)
    df = pd.merge(
        left=history.reset_index(),
        right=dividends.drop(columns=['Dividends']),
        on='Date',
        how='left'
    ).ffill(limit=300).fillna(0)

    # Keep data from first dividend
    df = df.loc[df[df.YearlyDividends > 0].index[0]:]
    df = df[df.YearlyDividends.notna()].copy()
    df['Date'] = pd.to_datetime(df['Date']).dt.tz_localize(None)

    # Current dividend era only: start after the last stretch with
    # no yearly dividend at all, when what remains is long enough
    # to describe the stock (at least 5 years)
    no_dividend = df.YearlyDividends <= 0
    if no_dividend.any() and not no_dividend.iloc[-1]:
        era_start = df.index[no_dividend][-1]
        remaining = df.loc[df.index > era_start]
        if (remaining.Date.max() - remaining.Date.min()).days / 365 >= 5:
            df = remaining.copy()

    # Token-dividend guard, see docstring
    below_token_yield = df.YearlyDividends < .05 * df.YearlyDividends.iloc[-1]
    if below_token_yield.iloc[0] and not below_token_yield.all():
        first_real_dividend = below_token_yield.values.argmin()
        trimmed_years = (df.Date.iloc[first_real_dividend] - df.Date.min()).days / 365
        if trimmed_years > 5:
            first_real_dividend = (df.Date >= df.Date.min() + pd.Timedelta(days=5 * 365)).values.argmax()
        remaining_years = (df.Date.max() - df.Date.iloc[first_real_dividend]).days / 365
        if remaining_years >= 10:
            df = df.iloc[first_real_dividend:]

    df['DividendYield'] = df.YearlyDividends / df.Close
    return df.reset_index(drop=True)

def adjusted_eps(ticker: str):
    """Trailing adjusted EPS: last four reported quarters summed.

    Yahoo's trailingEps is GAAP, which one-off charges distort. The
    reported EPS in earnings_dates is the adjusted figure companies
    guide on. Returns None when missing, stale or non-positive.
    """
    try:
        earnings = yf.Ticker(ticker).earnings_dates
        reported = earnings['Reported EPS'].dropna().head(4)
    except Exception:
        return None
    if len(reported) < 4:
        return None
    span_days = (reported.index.max() - reported.index.min()).days
    eps = float(reported.sum())
    if span_days > 400 or eps <= 0:
        return None
    return eps

def adjusted_payout(ticker: str, yearly_dividend: float):
    """Payout ratio on adjusted EPS, not GAAP. See adjusted_eps."""
    eps = adjusted_eps(ticker)
    if eps is None:
        return None
    payout = yearly_dividend / eps
    return payout if 0 < payout <= 1 else None

def last_at_this_yield(ticker: str, current_yield: float):
    """Last date the yield was at least as extreme as today.

    On the cheap side (yield above its median) that is the last day
    the yield was this high or higher, before the current stretch;
    on the expensive side, the last day it was this low or lower.
    Returns (label, date) or None when it never happened in 25 years.
    """
    history = yf.Ticker(ticker).history(period='26y', auto_adjust=False)
    df = yield_history(history)
    yields = df.DividendYield
    cheap = current_yield >= yields.median()
    extreme = yields >= current_yield if cheap else yields <= current_yield
    # Previous episode: before the last crossing of the median,
    # find the most recent day at least as extreme as today
    crossed = (yields >= yields.median()) if cheap else (yields <= yields.median())
    days = crossed.values
    i = len(days) - 1
    while i >= 0 and days[i]:
        i -= 1
    past = extreme.iloc[:i + 1]
    if not past.any():
        return None
    i = int(past.values.nonzero()[0][-1])
    if i < 0:
        return None
    return ('cheap' if cheap else 'expensive'), df.Date.iloc[i]

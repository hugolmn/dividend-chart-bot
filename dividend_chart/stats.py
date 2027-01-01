"""One snapshot of a stock, computed once, rendered everywhere.

stock_snapshot() fetches and computes everything a card or a tweet
needs: price, yield, percentile, median, deciles, dividend growth,
payout, forward-return conditionals. Renderers never fetch and
never recompute, so the bot template, the scatterplot, the
newsletter and the app cannot disagree on a number.
"""
import numpy as np
import pandas as pd
import yfinance as yf

from dividend_chart.data import (adjusted_payout, cap_special_dividends,
                                 load_ticker_data, yield_history)

FORWARD_HORIZONS = (1, 3, 5, 10)
NEAR_BAND_TARGET = 30  # months with a complete 5y forward return


def ordinal(number: int) -> str:
    """1st, 2nd, 3rd, 4th... for percentiles."""
    suffix = ('st' if number % 10 == 1 and number % 100 != 11
              else 'nd' if number % 10 == 2 and number % 100 != 12
              else 'rd' if number % 10 == 3 and number % 100 != 13
              else 'th')
    return f"{number}{suffix}"


def clean_name(info: dict, ticker: str) -> str:
    name = info.get('displayName') or info.get('shortName') or ticker
    for suffix in [', Inc.', ' Inc.', ' Corporation', ' Corp.', ' Company', ' Co.']:
        name = name.removesuffix(suffix)
    return name


def div_cagr_5y(history: pd.DataFrame):
    """Last complete calendar year against five years earlier.

    Special dividends are capped first, so a one-off payment does
    not read as growth. Returns nan when history is too short.
    """
    paid = cap_special_dividends(history.loc[history.Dividends > 0, 'Dividends'])
    annual = paid.groupby(paid.index.year).sum()
    annual = annual[annual.index < pd.Timestamp.today().year]
    if len(annual) >= 6 and annual.iloc[-6] > 0:
        return float((annual.iloc[-1] / annual.iloc[-6]) ** (1 / 5) - 1)
    return np.nan


def monthly_forward_returns(df: pd.DataFrame) -> pd.DataFrame:
    """Month-end yield against subsequent total-return CAGR.

    Forward returns come from Adj Close, dividends reinvested,
    splits adjusted. A horizon is nan until its window completes.
    """
    monthly = df.set_index('Date').resample('ME').last().dropna(subset=['Close'])
    out = pd.DataFrame({
        'yield': monthly.DividendYield,
        'close': monthly.Close,
    })
    for horizon in FORWARD_HORIZONS:
        out[f'fwd{horizon}'] = (monthly['Adj Close'].shift(-12 * horizon)
                                / monthly['Adj Close']) ** (1 / horizon) - 1
    return out.dropna(subset=['yield'])


def near_band(monthly: pd.DataFrame, current: float,
              target: int = NEAR_BAND_TARGET) -> tuple[float, float]:
    """Yield band around today holding enough usable months.

    The band expands proportionally, [current/(1+r), current*(1+r)],
    until it contains `target` months with a complete 5y forward
    return. Thirty monthly starts is the smallest sample whose
    median is not hostage to a single episode.
    """
    usable = monthly.dropna(subset=['fwd5'])
    dist = np.abs(np.log(usable['yield'] / current)).sort_values()
    if len(dist) <= target:
        return float(usable['yield'].min()), float(usable['yield'].max())
    radius = float(dist.iloc[target - 1])
    return current * np.exp(-radius), current * np.exp(radius)


def forward_medians(monthly: pd.DataFrame, band: tuple[float, float]) -> dict:
    """Median forward CAGR near today's yield and at any yield."""
    near = monthly[monthly['yield'].between(*band)]
    return {
        horizon: {
            'near': float(near[f'fwd{horizon}'].median()),
            'historical': float(monthly[f'fwd{horizon}'].median()),
            'n_near': int(near[f'fwd{horizon}'].notna().sum()),
        }
        for horizon in FORWARD_HORIZONS
    }


def stock_snapshot(ticker: str, period: str = '25y', name: str = '') -> dict:
    """Everything known about one stock, for cards and text alike."""
    # Fetch one extra year, the first year of dividends is dropped
    # in process_dividend_history. yield_history truncates to the
    # current dividend era and drops token-dividend initiation years
    history = load_ticker_data(ticker=ticker, period=f"{int(period.split('y')[0]) + 1}y")
    df = yield_history(history)

    info = yf.Ticker(ticker).info
    price = float(df.Close.iloc[-1])
    current_yield = float(df.DividendYield.iloc[-1])
    yearly_dividend = float(df.YearlyDividends.iloc[-1])
    median_yield = float(df.DividendYield.median())
    # Percentile: share of the window where yield was higher than
    # now, so cheap is a low percentile. Clamped 1st to 99th
    percentile = min(99, max(1, round((df.DividendYield > current_yield).mean() * 100)))
    quantiles = df.DividendYield.quantile(q=np.arange(0, 1.1, .1))
    # Price corresponding to each yield decile, for every date
    bands = pd.DataFrame(df.YearlyDividends.to_numpy()[:, None] / quantiles.to_numpy(),
                         index=df.Date)
    payout = adjusted_payout(ticker, yearly_dividend)

    monthly = monthly_forward_returns(df)
    band = near_band(monthly, current_yield)

    return {
        'ticker': ticker,
        'name': name or clean_name(info, ticker),
        'info': info,
        'history': history,
        'df': df,
        'price': price,
        'yield': current_yield,
        'median_yield': median_yield,
        'median_price': yearly_dividend / median_yield,
        'percentile': percentile,
        'yearly_dividend': yearly_dividend,
        'quantiles': quantiles,
        'bands': bands,
        'div_cagr_5y': div_cagr_5y(history),
        'payout': payout,
        'monthly': monthly,
        'near_band': band,
        'forward': forward_medians(monthly, band),
    }


def dividend_stats(ticker: str, period: str = '25y') -> dict:
    """Numbers behind the chart, for the tweet text.

    Same snapshot as the cards, plus the fields only text needs:
    a sanity-checked P/E, market cap and the 5y cut flag.
    """
    snap = stock_snapshot(ticker, period)
    info = snap['info']

    pe = info.get('trailingPE')
    if not pe or pe <= 0 or pe > 60 or info.get('sector') == 'Real Estate':
        pe = info.get('forwardPE')
        if not pe or pe <= 0 or pe > 60:
            pe = None

    paid = cap_special_dividends(snap['history'].loc[snap['history'].Dividends > 0, 'Dividends'])
    annual = paid.groupby(paid.index.year).sum()
    annual = annual[annual.index < pd.Timestamp.today().year]
    cagr = snap['div_cagr_5y']
    if cagr is not None and not np.isnan(cagr) and abs(cagr) > .35:
        cagr = None  # special dividend, not growth
    cut_5y = bool((annual.tail(6).pct_change().tail(5) < -.10).any())

    return {
        'ticker': ticker, 'name': snap['name'], 'info': info,
        'price': snap['price'], 'yield': snap['yield'],
        'median_yield': snap['median_yield'],
        'median_price': snap['median_price'],
        'percentile': snap['percentile'],
        'yearly_dividend': snap['yearly_dividend'],
        'payout': snap['payout'], 'pe': pe,
        'market_cap': info.get('marketCap'),
        'div_cagr_5y': cagr, 'cut_5y': cut_5y,
    }

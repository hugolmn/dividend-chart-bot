"""Shared dividend data logic for the X bot and the Streamlit app.

One definition of the dividend math, so the chart posted on X and the
interactive chart can never disagree on bounds, median or percentile.
"""
import datetime

import numpy as np
import pandas as pd
import yfinance as yf

# Yield percentile bands, expensive (red) to cheap (blue).
# This is the seaborn "vlag_r" palette, inlined to drop the dependency.
PALETTE = [
    "#b95b5a", "#c87e7b", "#d7a09d", "#e6c5c3", "#f7eae8",
    "#efeef1", "#cad0dd", "#a3b4cd", "#7e9ac2", "#5782bc",
]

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

def process_dividend_history(history: pd.DataFrame) -> pd.DataFrame:
    # Get df with dividend distributions
    dividends = history.loc[history.Dividends > 0, 'Dividends'].to_frame()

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

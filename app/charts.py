import datetime
import os
import sys

import altair as alt
import numpy as np
import pandas as pd
import streamlit as st
import yfinance as yf

# The shared core lives at the repo root, one level above the app
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dividend_chart.data import PALETTE, load_ticker_data, process_dividend_history

BLUE = "#3B97F3"
ORANGE = "#F27716"

def load_css():
    return st.markdown(
        """
        <style>
        /* Companion app: no sidebar, no Streamlit chrome */
        section[data-testid="stSidebar"] {display: none;}
        header[data-testid="stHeader"] {display: none;}
        footer {display: none;}
        .block-container {
            padding-top: 1.2rem;
            padding-left: 1rem;
            padding-right: 1rem;
            max-width: 1100px;
        }
        /* Metric cards: 2x2 on mobile, 4 across on desktop */
        .metric-grid {
            display: grid;
            grid-template-columns: repeat(2, 1fr);
            gap: 0.5rem;
            margin: 0.5rem 0;
        }
        @media (min-width: 760px) {
            .metric-grid {grid-template-columns: repeat(4, 1fr);}
        }
        .metric-card {
            background-color: rgba(59, 151, 243, 0.05);
            border: 1px solid rgba(59, 151, 243, 0.25);
            border-radius: 8px;
            padding: 0.55rem 0.8rem;
        }
        .metric-label {
            font-size: 0.78rem;
            color: #9aa0a6;
            text-transform: uppercase;
            letter-spacing: 0.04em;
        }
        .metric-value {
            font-size: 1.45rem;
            font-weight: 700;
            line-height: 1.25;
            white-space: nowrap;
        }
        .zone-dot {
            display: inline-block;
            width: 0.65rem;
            height: 0.65rem;
            border-radius: 50%;
            margin-right: 0.35rem;
        }
        /* Band legend gradient */
        .band-legend {
            display: flex;
            align-items: center;
            gap: 0.5rem;
            font-size: 0.8rem;
            color: #9aa0a6;
            margin: 0.2rem 0 0.6rem 0;
        }
        .band-gradient {
            flex: 1;
            height: 0.55rem;
            border-radius: 3px;
            background: linear-gradient(to right,
                #b95b5a, #c87e7b, #d7a09d, #e6c5c3, #f7eae8,
                #efeef1, #cad0dd, #a3b4cd, #7e9ac2, #5782bc);
        }
        </style>
        """,
        unsafe_allow_html=True
    )

def metric_grid(metrics):
    """
    Render metrics as cards, 2x2 on mobile and 4 across on desktop.

    Parameters:
    ----------
    - metrics: list of (label, value) or (label, value, dot_color) tuples
    """
    cards = []
    for metric in metrics:
        label, value = metric[0], metric[1]
        dot = f'<span class="zone-dot" style="background:{metric[2]}"></span>' if len(metric) > 2 else ''
        cards.append(
            f'<div class="metric-card"><div class="metric-label">{label}</div>'
            f'<div class="metric-value">{dot}{value}</div></div>'
        )
    st.markdown(f'<div class="metric-grid">{"".join(cards)}</div>', unsafe_allow_html=True)

def band_legend():
    st.markdown(
        '<div class="band-legend"><span>Expensive</span>'
        '<div class="band-gradient"></div><span>Cheap</span></div>'
        '<div style="font-size:0.82rem;color:#9aa0a6;margin-bottom:0.4rem">'
        'Bands are yield percentiles over the period: in the blue, the yield '
        'is among the highest of the period; in the red, among the lowest.</div>',
        unsafe_allow_html=True
    )

def streamlit_theme():
    font = "Lato"
    font_color = "#FAFAFA"
    grey_color = "#49494a"
    label_color = "#9aa0a6"
    base_size = 15
    lg_font = base_size * 1.15
    sm_font = base_size * 0.85

    config = {
        "config": {
            "padding": 10,
            "background": "#0e1117",
            "title": {
                "font": font,
                "fontSize": lg_font,
                "color": font_color,
            },
            "axis": {
                "titleFont": font,
                "titleColor": font_color,
                "titleFontSize": lg_font,
                "labelFont": font,
                "labelColor": label_color,
                "labelFontSize": sm_font,
                "gridColor": grey_color,
                "domainColor": grey_color,
                "tickColor": grey_color,
            },
            "axisX": {
                "labelAngle": 0,
            },
            "axisY": {
                "orient": "left",
                "titleY": -5,
                "titleX": -35,
                "titleAngle": 0,
                "titleAlign": "left",
                "labelPadding": 5
            },
            "header": {
                "labelFont": font,
                "titleFont": font,
                "labelFontSize": base_size,
                "titleFontSize": base_size,
            },
            "legend": {
                "padding": 10,
                "titleFont": font,
                "titleColor": label_color,
                "titleFontSize": base_size,
                "titleOrient": "left",
                "labelFont": font,
                "labelColor": label_color,
                "labelFontSize": base_size,
            },
            "view": {
                "strokeWidth": 0
            },
            "text": {
                "color": font_color,
                "align": "left",
                "baseline": "middle",
                "fontWeight": "bold",
                "fontSize": lg_font,
                "dx": 3
            }
        }
    }
    return config

def year_axis(title=''):
    return alt.Axis(
        title=title,
        format='%Y',
        tickCount={'interval': 'year', 'step': 5},
        labelAngle=0,
    )

def load_ticker_info(ticker: str) -> dict:
    # Company facts for the dividend strip, empty when Yahoo refuses
    try:
        return yf.Ticker(ticker).info or {}
    except Exception:
        return {}

def generate_dividend_chart(ticker, period, currency_symbol='$'):
    # Fetch one extra year, the first year of dividends is dropped
    # in process_dividend_history, so the chart covers the full period
    if period.endswith('y'):
        fetch_period = f"{int(period[:-1]) + 1}y"
    else:
        fetch_period = period
    history = load_ticker_data(ticker=ticker, period=fetch_period)
    if history.empty:
        raise ValueError(f'No data for ticker {ticker}')

    dividends = process_dividend_history(history)

    # Merge dividends with price history
    df = pd.merge(
        left=history.reset_index(),
        right=dividends.drop(columns=['Dividends']),
        on='Date',
        how='left'
    ).ffill(limit=300).fillna(0)

    df['Drawdown'] = df.Close / df.Close.cummax() - 1

    # Keep data from first dividend
    index_first_dividend = df[df.YearlyDividends > 0].index[0]
    df = df.loc[index_first_dividend:]

    # Drop where dividends is null
    df = df[df.YearlyDividends.notna()].copy()
    # Calculate dividend yield based on TTM distributions
    df['DividendYield'] = df.YearlyDividends / df.Close
    # Yield percentile of each day within the period, for tooltips
    df['YieldPercentile'] = df.DividendYield.rank(pct=True) * 100

    # Ignore token-dividend initiation years: a near-zero yield at the
    # start (UnitedHealth paid 3 cents a year until 2010) makes the
    # lowest-yield bound explode and squeezes every band. Drop the
    # leading stretch paying under 5% of today's yearly dividend, at
    # most 5 years of it, and always keep at least 10.
    below_token_yield = df.YearlyDividends < .05 * df.YearlyDividends.iloc[-1]
    if below_token_yield.iloc[0] and not below_token_yield.all():
        first_real_dividend = below_token_yield.values.argmin()
        trimmed_years = (df.Date.iloc[first_real_dividend] - df.Date.min()).days / 365
        if trimmed_years > 5:
            first_real_dividend = (df.Date >= df.Date.min() + pd.Timedelta(days=5 * 365)).values.argmax()
        remaining_years = (df.Date.max() - df.Date.iloc[first_real_dividend]).days / 365
        if remaining_years >= 10:
            df = df.iloc[first_real_dividend:]

    # Calculate quantiles of dividend yield
    quantiles = df.DividendYield.quantile(q=np.arange(0, 1.1, .1))
    yield_df = pd.DataFrame(df.YearlyDividends.to_numpy()[:, None] / quantiles.to_numpy(), index=df.Date)
    yield_df.columns = [f"{decile * 10:.0f}%" for decile in yield_df.columns[::-1]]
    yield_df = yield_df.reset_index()

    # Create color scale for the bands, expensive to cheap
    scale = alt.Scale(domain=yield_df.columns[1:-1].tolist(), range=PALETTE)

    upside_downside = df.DividendYield.iloc[-1] / df.DividendYield.quantile(q=0.5)

    # Create layers for chart, one per yield decile band
    def make_layer(yield_df, col1, col2):
        return alt.Chart(yield_df.assign(color=col1)).mark_area().encode(
            x=alt.X('Date:T', axis=year_axis()),
            y=alt.Y(
                f"{col1}:Q",
                title='Price',
                axis=alt.Axis(format='$.0f', tickCount=5),
                scale=alt.Scale(zero=False, domain=[df.Close.min()*0.9, df.Close.max()*1.15], clamp=True),
            ),
            y2=alt.Y2(f"{col2}:Q"),
            color=alt.Color(
                "color:N",
                title='Yield percentile',
                scale=scale,
                legend=None,
            ),
            opacity=alt.value(0.75),
            tooltip=alt.value(None)
        )

    layers = []
    for col1, col2 in zip(yield_df.columns[1:], yield_df.columns[2:]):
        layers.append(make_layer(yield_df, col1, col2))

    price = alt.Chart(df).mark_line(color="white").encode(
        x=alt.X('Date:T', axis=year_axis()),
        y=alt.Y('Close:Q', scale=alt.Scale(zero=False)),
        tooltip=alt.value(None)
    )
    layers.append(price)

    # Tap/hover layer: nearest day, with its price, yield and percentile.
    # No pan/zoom selection, so the chart never traps page scrolling.
    nearest = alt.selection_point(nearest=True, on='mouseover', fields=['Date'], empty=False)
    selectors = alt.Chart(df).mark_point().encode(
        x=alt.X('Date:T', axis=None),
        opacity=alt.value(0),
        tooltip=[
            alt.Tooltip('Date:T', title='Date', format='%d %b %Y'),
            alt.Tooltip('Close:Q', title='Price', format='$.2f'),
            alt.Tooltip('DividendYield:Q', title='Yield', format='.2%'),
            alt.Tooltip('YieldPercentile:Q', title='Yield percentile', format='.0f'),
        ],
    ).add_params(nearest)
    rules = alt.Chart(df).mark_rule(color='gray').encode(
        x=alt.X('Date:T', axis=None)
    ).transform_filter(nearest)
    layers.append(selectors)
    layers.append(rules)

    price_text = alt.Chart(df.tail(1)).mark_text().encode(
        # axis=None, not labels=False: in a layered chart the last
        # layer's axis wins and would hide the year labels
        x=alt.X('Date:T', axis=None),
        y=alt.Y('Close:Q', scale=alt.Scale(zero=False)),
        text=alt.Text('Close:Q', format='$.0f')
    )
    layers.append(price_text)

    yield_chart = price.encode(
        y=alt.Y(
            'DividendYield:Q',
            axis=alt.Axis(format='.1%', tickCount=5),
            scale=alt.Scale(zero=False),
            title='Dividend yield',
        ),
        tooltip=alt.value(None)
    )
    median_yield = price.mark_rule(
        color='white',
        strokeDash=[16, 16],
        strokeWidth=.5
    ).encode(
        x=alt.X(),
        y='median(DividendYield):Q'
    )
    yield_text = price_text.encode(
        y=alt.Y('DividendYield:Q', scale=alt.Scale(zero=False)),
        text=alt.Text('DividendYield:Q', format='.1%')
    )

    drawdown_chart = price.encode(
        x=alt.X('Date:T', axis=year_axis()),
        y=alt.Y(
            'Drawdown:Q',
            axis=alt.Axis(format='.0%', tickCount=5),
            scale=alt.Scale(zero=False),
            title='Drawdown',
        ),
        tooltip=alt.value(None)
    )
    drawdown_text = price_text.encode(
        y=alt.Y('Drawdown:Q', scale=alt.Scale(zero=False)),
        text=alt.Text('Drawdown:Q', format='.0%')
    )

    price_chart = alt.layer(*layers).properties(width=1200, height=380)
    yield_chart = (yield_chart + yield_text + median_yield).properties(width=1200, height=260)
    drawdown_chart = (drawdown_chart + drawdown_text).properties(width=1200, height=260)

    # Dividend growth over the last 5 years, when the history allows it
    five_years_ago = df[df.Date <= df.Date.max() - pd.Timedelta(days=5 * 365)]
    if len(five_years_ago) > 0 and five_years_ago.YearlyDividends.iloc[-1] > 0:
        div_growth_5y = (df.YearlyDividends.iloc[-1] / five_years_ago.YearlyDividends.iloc[-1]) ** (1 / 5) - 1
    else:
        div_growth_5y = None

    # Headline numbers for the page, same definitions as the charts
    percentile = min(99, max(1, round((df.DividendYield < df.DividendYield.iloc[-1]).mean() * 100)))
    stats = {
        'price': df.Close.iloc[-1],
        'yield': df.DividendYield.iloc[-1],
        'percentile': percentile,
        'percentile_color': PALETTE[min(9, percentile // 10)],
        'to_median': upside_downside - 1,
        'median_price': upside_downside * df.Close.iloc[-1],
        'median_yield': df.DividendYield.quantile(q=0.5),
        'yearly_dividend': df.YearlyDividends.iloc[-1],
        'div_growth_5y': div_growth_5y,
        'years': round((df.Date.max() - df.Date.min()).days / 365),
    }

    return price_chart, yield_chart, drawdown_chart, stats

def load_ticker_return(ticker, period):
    history = load_ticker_data(ticker, period)
    if history.empty:
        raise ValueError(f'No data for ticker {ticker}')
    history = history.copy()
    history['CumulativeShares'] = ((history.Dividends / history.Close) + 1).cumprod()
    history['Price'] = history['Close'] / history['Close'].iloc[0] - 1
    history['Total'] = history['Adj Close'] / history['Adj Close'].iloc[0] - 1
    history['Price drawdown'] = history['Close'] / history['Close'].cummax() - 1
    history['Total drawdown'] = history['Adj Close'] / history['Adj Close'].cummax() - 1
    return history.reset_index()

def generate_return_charts(ticker, period, index=None):
    """
    Total vs price return and drawdown, optionally against an index
    (SPY and QQQ as proxies for the S&P 500 and Nasdaq-100).
    """
    history = load_ticker_return(ticker, period)
    if index:
        history_index = load_ticker_return(index, period)
        # Align on dates, the two histories may not cover the same days
        history_index = history_index[['Date', 'Total', 'Total drawdown']]
        history_index.columns = ['Date', index, f'{index} drawdown']
        history = pd.merge(history, history_index, on='Date', how='left')

    n_years = (history.iloc[-1].Date - history.iloc[0].Date) / datetime.timedelta(365.2425)
    if n_years > 0:
        annualized_return = (1 + history.iloc[-1]['Total']) ** (1 / n_years) - 1
    else:
        annualized_return = history.iloc[-1]['Total']

    stats = {
        'price_return': history.iloc[-1]['Price'],
        'total_return': history.iloc[-1]['Total'],
        'annualized': annualized_return,
        'reinvested': history.CumulativeShares.iloc[-1] - 1,
        'max_drawdown': history['Total drawdown'].min(),
        'current_drawdown': history.iloc[-1]['Total drawdown'],
    }
    if index:
        stats['index_return'] = history[index].dropna().iloc[-1]

    def melt_chart(value_vars, value_name, title):
        melted = pd.melt(
            history,
            id_vars=['Date'],
            value_vars=value_vars,
            var_name='series',
            value_name=value_name
        )
        # Short legend labels, "Total drawdown" overflows a phone
        melted['series'] = melted['series'].replace({
            'Total drawdown': 'Total',
            'Price drawdown': 'Price',
            f'{index} drawdown': index,
        })
        selection = alt.selection_point(fields=['series'], bind='legend')
        chart = alt.Chart(melted).mark_line().encode(
            x=alt.X('Date:T', axis=year_axis()),
            y=alt.Y(
                f'{value_name}:Q',
                title=title,
                axis=alt.Axis(format='%', tickCount=5),
            ),
            color=alt.Color(
                'series:N',
                title='',
                scale=alt.Scale(
                    domain=['Total', 'Price', index],
                    range=[BLUE, ORANGE, 'white']
                ),
                legend=alt.Legend(orient='top', direction='horizontal')
            ),
            tooltip=[
                alt.Tooltip('Date:T', title='Date', format='%d %b %Y'),
                alt.Tooltip('series:N', title='Series'),
                alt.Tooltip(f'{value_name}:Q', title=title, format='.1%'),
            ],
            opacity=alt.condition(selection, alt.value(1), alt.value(0.15))
        ).add_params(selection)
        return chart.properties(width=1200, height=340)

    return_vars = ['Total', 'Price'] + ([index] if index else [])
    drawdown_vars = ['Total drawdown', 'Price drawdown'] + ([f'{index} drawdown'] if index else [])
    return_chart = melt_chart(return_vars, 'return_percentage', 'Return')
    drawdown_chart = melt_chart(drawdown_vars, 'drawdown_percentage', 'Drawdown')

    return return_chart, drawdown_chart, stats

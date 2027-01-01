import urllib.parse

import streamlit as st
from yfinance.exceptions import YFRateLimitError

from charts import (
    load_css, metric_grid, band_legend, load_ticker_info,
    generate_dividend_chart, generate_return_charts,
)

# Companion app to the @DividendChart X account: the dividend chart is
# the home page, total return lives in a tab of the same overview.
st.set_page_config(
    page_title="Dividend Chart",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="collapsed",
)
load_css()

PERIODS = ['5y', '10y', '15y', '20y', '25y', 'max']

def initial_value(name, default, options=None):
    # Deep links from X and the newsletter: ?ticker=KO&period=25y
    value = st.query_params.get(name, default)
    if options and value not in options:
        return default
    return value

# Compact header, follow buttons in one row
st.markdown(
    '<h1 style="margin:0;font-size:1.9rem">Dividend Chart</h1>'
    '<div style="color:#9aa0a6;margin-bottom:0.6rem">'
    'Where a dividend yield sits in its own history, interactive version '
    'of the charts posted on X.</div>',
    unsafe_allow_html=True
)
col1, col2, col3 = st.columns([1, 1, 2])
col1.link_button("Follow @DividendChart", "https://x.com/DividendChart", width="stretch")
col2.link_button("Newsletter", "https://dividendchart.substack.com/", width="stretch")

@st.fragment
def chart_section():
    # Controls and charts in a fragment, so changing ticker or period
    # refreshes this section in place instead of blanking the page
    col1, col2 = st.columns([1, 2])
    ticker = col1.text_input(
        "Ticker",
        value=initial_value('ticker', 'MSFT'),
        label_visibility="collapsed",
        placeholder="Ticker, e.g. KO",
    ).strip().upper()
    period = col2.segmented_control(
        "Period",
        options=PERIODS,
        default=initial_value('period', '25y', PERIODS),
        label_visibility="collapsed",
    ) or '25y'

    if not ticker:
        st.info("Enter a ticker to see its dividend chart.")
        return

    # Keep the URL shareable
    st.query_params['ticker'] = ticker
    st.query_params['period'] = period

    try:
        with st.spinner(f'Loading {ticker}...'):
            price_chart, yield_chart, drawdown_chart, stats = generate_dividend_chart(ticker, period)
    except YFRateLimitError:
        st.error('Yahoo Finance is rate limiting requests right now. Please try again in a few minutes.')
        return
    except (ValueError, IndexError, KeyError):
        st.error(f'Could not build a dividend chart for {ticker}: unknown ticker, or not enough dividend history over {period}.')
        return

    tab_overview, tab_yield, tab_returns = st.tabs(["Overview", "Yield & drawdown", "Returns"])

    with tab_overview:
        metric_grid([
            ("Price", f"${stats['price']:,.0f}"),
            ("Yield", f"{stats['yield']:.1%}"),
            ("Yield percentile", f"{stats['percentile']}", stats['percentile_color']),
            ("To median yield", f"{stats['to_median']:+.0%}"),
        ])
        band_legend()
        st.altair_chart(price_chart, width="stretch", theme=None)

        # Dividend facts strip
        info = load_ticker_info(ticker)
        facts = [
            ("Yearly dividend", f"${stats['yearly_dividend']:,.2f}"),
            ("Median yield", f"{stats['median_yield']:.2%}"),
            ("Median-yield price", f"${stats['median_price']:,.0f}"),
        ]
        if stats['div_growth_5y'] is not None:
            facts.append(("Div growth 5y", f"{stats['div_growth_5y']:+.1%}/yr"))
        payout = info.get('payoutRatio')
        if payout and 0 < payout < 1.5:
            facts.append(("Payout ratio", f"{payout:.0%}"))
        metric_grid(facts[:4])

        # Share back to X, with the deep link to this exact chart
        summary = (
            f"${ticker} yields {stats['yield']:.1%}, {stats['percentile']}th percentile "
            f"of the last {stats['years']} years, {stats['to_median']:+.0%} to its median yield. "
            f"Interactive chart: https://finance.streamlit.app/?ticker={ticker}&period={period}"
        )
        share_url = "https://x.com/intent/post?text=" + urllib.parse.quote(summary)
        col1, col2 = st.columns(2)
        col1.link_button("Share on X", share_url, width="stretch")
        col2.link_button(
            "Copy link",
            f"https://finance.streamlit.app/?ticker={ticker}&period={period}",
            width="stretch",
        )

    with tab_yield:
        st.altair_chart(yield_chart, width="stretch", theme=None)
        st.altair_chart(drawdown_chart, width="stretch", theme=None)

    with tab_returns:
        index = st.segmented_control(
            "Compare with index",
            options=['None', 'SPY', 'QQQ'],
            default='SPY',
        )
        index = None if index in (None, 'None') else index
        try:
            with st.spinner(f'Loading returns for {ticker}...'):
                return_chart, return_drawdown, returns = generate_return_charts(ticker, period, index)
        except YFRateLimitError:
            st.error('Yahoo Finance is rate limiting requests right now. Please try again in a few minutes.')
            return
        except (ValueError, IndexError, KeyError):
            st.error(f'Could not load returns for {ticker} over {period}.')
            return

        metrics = [
            (f"{period} total return", f"{returns['total_return']:+,.0%}"),
            (f"{period} price return", f"{returns['price_return']:+,.0%}"),
            ("Annualized total", f"{returns['annualized']:.1%}"),
            ("Max drawdown", f"{returns['max_drawdown']:+,.0%}"),
        ]
        if index:
            metrics[1] = (f"{index} total return", f"{returns['index_return']:+,.0%}")
        metric_grid(metrics)
        st.altair_chart(return_chart, width="stretch", theme=None)
        st.altair_chart(return_drawdown, width="stretch", theme=None)
        st.caption(
            "Total return reinvests dividends. SPY and QQQ are used as proxies "
            "for the S&P 500 and Nasdaq-100 indexes."
        )

chart_section()

st.caption("Data: Yahoo Finance. Not financial advice.")

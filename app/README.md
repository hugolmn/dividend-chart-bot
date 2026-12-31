# Dividend Chart app

Interactive companion to the [@DividendChart](https://x.com/DividendChart)
X account, live at [dividend-chart.streamlit.app](https://dividend-chart.streamlit.app/).

The dividend chart is the home page: price with dividend yield percentile
bands, yield and drawdown charts for a ticker over 5 to 20 years (or max),
plus a Returns tab comparing total vs price return against SPY or QQQ.
Deep links work, e.g. `?ticker=KO&period=20y`, so X and newsletter posts
can link straight to a chart.

The dividend math is shared with the bot through `dividend_chart/data.py`
at the repo root, so the posted chart and this app always agree.
Data comes from Yahoo Finance through yfinance.

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r app/requirements.txt
streamlit run app/app.py
```

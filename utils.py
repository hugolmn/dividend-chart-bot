"""Compatibility shim. The code moved into the dividend_chart package:

- dividend_chart.data: fetching, dividend guards, yield history
- dividend_chart.stats: one snapshot per stock, forward returns
- dividend_chart.theme: palette, margins, card geometry
- dividend_chart.components: header, metrics, percentile bar
- dividend_chart.cards: mobile template and scatterplot cards
- dividend_chart.text: tweet details and variants
- dividend_chart.universe: dividend ETF holdings

Scheduled jobs and older scripts import from here; new code should
import from the package directly.
"""
from dividend_chart.cards import mobile_card as generate_mobile_chart
from dividend_chart.cards import scatter_card as generate_scatter_chart
from dividend_chart.stats import dividend_stats, stock_snapshot
from dividend_chart.text import (generate_tweet_ticker_details,
                                 generate_tweet_variant, tweet_length)

__all__ = [
    'generate_mobile_chart', 'generate_scatter_chart', 'dividend_stats',
    'stock_snapshot', 'generate_tweet_ticker_details',
    'generate_tweet_variant', 'tweet_length',
]

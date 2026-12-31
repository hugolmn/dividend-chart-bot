"""Dividend Chart: shared core for the bot and the app."""
from dividend_chart.data import PALETTE, load_ticker_data, process_dividend_history

__all__ = ["PALETTE", "load_ticker_data", "process_dividend_history"]

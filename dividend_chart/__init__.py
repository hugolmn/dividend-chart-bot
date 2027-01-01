"""Dividend Chart: shared core for the bot and the app."""
from dividend_chart.data import PALETTE, cap_special_dividends, load_ticker_data, process_dividend_history

__all__ = ["PALETTE", "cap_special_dividends", "load_ticker_data", "process_dividend_history"]

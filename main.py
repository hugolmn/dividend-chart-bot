"""Bot entrypoint: pick a ticker, render, post. Nothing else.

Universe in dividend_chart.universe, numbers in
dividend_chart.stats, cards in dividend_chart.cards, text in
dividend_chart.text.
"""
import os
import subprocess

import yfinance as yf

from dividend_chart.cards import mobile_card as generate_mobile_chart
from dividend_chart.text import generate_tweet_ticker_details
from dividend_chart.universe import get_tickers


def random_dividend_chart(period: str, dry_run: bool = False):
    """
    Select a random ticker and publish dividend chart on twitter.

    Yahoo finance data regularly breaks for some tickers, so a few tickers
    are tried before giving up.

    Parameters:
    ----------
    period: str
        Time period for generated charts
    dry_run: bool
        Generate the chart and tweet text without publishing anything
    """
    last_error = None
    for ticker in get_tickers()[:5]:
        try:
            currency_symbol = '$'
            name = ''
            # Get stock info
            try:
                info = yf.Ticker(ticker).info

                if currency := info.get('currency'):
                    if currency == 'EUR':
                        currency_symbol = '€'
                    elif currency == 'GBP':
                        currency_symbol = '£'
                    elif currency == 'CHF':
                        currency_symbol = 'CHF'
                details = generate_tweet_ticker_details(info, currency_symbol)
                # displayName is the short clean name, e.g. QUALCOMM
                name = info.get('displayName') or info.get('shortName', '')
                for suffix in [' Company (The)', ', Inc.', ' Inc.', ' Corporation', ' SE']:
                    name = name.replace(suffix, '')
            except Exception as e:
                print(e)
                details = [
                    '$' + ticker
                    if ticker[0] != '$'
                    else ticker
                ]

            # Generate chart
            chart = generate_mobile_chart(ticker, period, name, currency_symbol)
            # Save it
            chart.savefig('chart.png', facecolor=chart.get_facecolor())
            break
        except Exception as e:
            print(f'Failed for {ticker}: {e}')
            last_error = e
    else:
        raise last_error

    if dry_run:
        print('\n'.join(details))
        print('Chart saved to chart.png, not published (dry run)')
        return

    # Publish with the X API helper, the credential is in the secure vault
    helper = os.path.expanduser('~/workspace/custom-connectors/custom.x/bin/x_api.py')
    subprocess.run(
        ['python3', helper, 'post', '--text', '\n'.join(details),
         '--image', 'chart.png'],
        check=True,
    )

if __name__ == '__main__':
    # python main.py --dry-run generates a chart without publishing it
    import sys
    random_dividend_chart('25y', dry_run='--dry-run' in sys.argv)

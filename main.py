import datetime
import random
import yfinance as yf
import subprocess
import os
import pandas as pd
from utils import generate_mobile_chart, generate_tweet_ticker_details

# Holdings change slowly, keep them locally and refresh once a week
HOLDINGS_CACHE = os.path.join(os.path.dirname(__file__), 'holdings.csv')
HOLDINGS_CACHE_DAYS = 7

def load_cached_holdings() -> list:
    # Cached holdings as (etf, ticker) pairs, empty when there is no cache
    try:
        holdings = pd.read_csv(HOLDINGS_CACHE)
        return [(row.ETF, row.Ticker) for row in holdings.itertuples()
                if isinstance(row.Ticker, str) and row.Ticker.strip().isalpha()]
    except Exception:
        return []

def get_tickers() -> list:
    """
    Get the list of tickers to pick from.

    Tickers are the holdings of popular dividend ETFs, downloaded from the
    issuers and kept in holdings.csv for a week. ticker_list.csv is the
    backup when the downloads fail and there is no cache.

    Returns:
    -------
    list of tickers, shuffled
    """
    # Use the local copy when it is fresh enough
    cached = load_cached_holdings()
    if cached:
        cache_age = datetime.datetime.now() - datetime.datetime.fromtimestamp(
            os.path.getmtime(HOLDINGS_CACHE))
        if cache_age < datetime.timedelta(days=HOLDINGS_CACHE_DAYS):
            tickers = list(dict.fromkeys(ticker for etf, ticker in cached))
            print(f'{len(tickers)} tickers from cached dividend ETF holdings')
            random.shuffle(tickers)
            return tickers

    # curl_cffi is needed, the issuer websites block plain requests
    from curl_cffi import requests
    import io

    holdings = []
    downloaded = []

    # SCHD, Schwab publishes a dated csv of the holdings
    for days_ago in range(8):
        date = datetime.date.today() - datetime.timedelta(days=days_ago)
        url = f'https://www.schwabassetmanagement.com/sites/g/files/eyrktu361/files/product_files/SCHD/SCHD_FundHoldings_{date}.CSV'
        try:
            response = requests.get(url, impersonate='chrome', timeout=30)
            if response.status_code == 200:
                symbols = pd.read_csv(io.StringIO(response.text))['Symbol'].tolist()
                holdings += [('SCHD', symbol) for symbol in symbols]
                downloaded.append('SCHD')
                break
        except Exception as e:
            print(f'SCHD holdings: {e}')
            break

    # SDY and SPYD, State Street publishes daily holdings as xlsx
    for etf in ['sdy', 'spyd']:
        url = f'https://www.ssga.com/us/en/intermediary/library-content/products/fund-data/etfs/us/holdings-daily-us-en-{etf}.xlsx'
        try:
            response = requests.get(url, impersonate='chrome', timeout=30)
            if response.status_code == 200:
                symbols = pd.read_excel(io.BytesIO(response.content), skiprows=4)['Ticker'].tolist()
                holdings += [(etf.upper(), symbol) for symbol in symbols]
                downloaded.append(etf.upper())
        except Exception as e:
            print(f'{etf.upper()} holdings: {e}')

    # Clean up, some holdings are cash or futures with no usable ticker
    holdings = [(etf, ticker.strip()) for etf, ticker in holdings
                if isinstance(ticker, str) and ticker.strip().isalpha()]
    holdings = list(dict.fromkeys(holdings))

    if len(downloaded) == 3 and holdings:
        # Keep the holdings locally, write then replace so a failed
        # download cannot leave a half-written cache behind
        pd.DataFrame(holdings, columns=['ETF', 'Ticker']).to_csv(
            HOLDINGS_CACHE + '.tmp', index=False)
        os.replace(HOLDINGS_CACHE + '.tmp', HOLDINGS_CACHE)
    elif cached:
        # Incomplete download, the stale cache is better than a partial list
        print('Using cached dividend ETF holdings')
        holdings = cached

    tickers = list(dict.fromkeys(ticker for etf, ticker in holdings))

    if len(tickers) == 0:
        print('Using ticker list')
        tickers = pd.read_csv('ticker_list.csv')['Ticker'].str.strip().tolist()

    print(f'{len(tickers)} tickers from dividend ETF holdings')
    random.shuffle(tickers)
    return tickers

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
    random_dividend_chart('20y', dry_run='--dry-run' in sys.argv)

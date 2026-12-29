import datetime
import random
import yfinance as yf
import tweepy
import os
import pandas as pd
from utils import generate_mobile_chart, generate_tweet_ticker_details

def get_tickers() -> list:
    """
    Get the list of tickers to pick from.

    Tickers are the holdings of popular dividend ETFs, downloaded from the
    issuers. ticker_list.csv is the backup when the downloads fail.

    Returns:
    -------
    list of tickers, shuffled
    """
    # curl_cffi is needed, the issuer websites block plain requests
    from curl_cffi import requests
    import io

    tickers = []

    # SCHD, Schwab publishes a dated csv of the holdings
    for days_ago in range(8):
        date = datetime.date.today() - datetime.timedelta(days=days_ago)
        url = f'https://www.schwabassetmanagement.com/sites/g/files/eyrktu361/files/product_files/SCHD/SCHD_FundHoldings_{date}.CSV'
        try:
            response = requests.get(url, impersonate='chrome', timeout=30)
            if response.status_code == 200:
                tickers += pd.read_csv(io.StringIO(response.text))['Symbol'].tolist()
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
                holdings = pd.read_excel(io.BytesIO(response.content), skiprows=4)
                tickers += holdings['Ticker'].tolist()
        except Exception as e:
            print(f'{etf.upper()} holdings: {e}')

    # Clean up, some holdings are cash or futures with no usable ticker
    tickers = [ticker.strip() for ticker in tickers
               if isinstance(ticker, str) and ticker.strip().isalpha()]
    tickers = list(dict.fromkeys(tickers))

    if len(tickers) == 0:
        print('Using ticker list')
        tickers = pd.read_csv('ticker_list.csv')['Ticker'].str.strip().tolist()

    print(f'{len(tickers)} tickers from dividend ETF holdings')
    random.shuffle(tickers)
    return tickers

def random_dividend_chart(api_v1: tweepy.API, api_v2: tweepy.Client, period: str, dry_run: bool = False):
    """
    Select a random ticker and publish dividend chart on twitter.

    Yahoo finance data regularly breaks for some tickers, so a few tickers
    are tried before giving up.

    Parameters:
    ----------
    api_v1: tweepy.API
        API object to upload media
    api_v2: tweepy.Client
        API client to publish tweets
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
                # Shorten the name for the chart title
                name = info.get('shortName', '')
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

    # Upload chart
    media = api_v1.media_upload('chart.png')

    # Tweet it
    api_v2.create_tweet(
        text='\n'.join(details),
        media_ids=[media.media_id],
    )

if __name__ == '__main__':
    # python main.py --dry-run generates a chart without publishing it
    import sys
    if '--dry-run' in sys.argv:
        random_dividend_chart(None, None, '20y', dry_run=True)
        sys.exit()

    auth = tweepy.OAuth1UserHandler(
        consumer_key=os.environ['api_key'],
        consumer_secret=os.environ['api_secret'],
        access_token=os.environ['access_token'],
        access_token_secret=os.environ['access_token_secret']
    )
    api_v1 = tweepy.API(auth, wait_on_rate_limit=True)

    api_v2 = tweepy.Client(
        consumer_key=os.environ['api_key'],
        consumer_secret=os.environ['api_secret'],
        access_token=os.environ['access_token'],
        access_token_secret=os.environ['access_token_secret']
    )

    
    # Post dividend chart for a random dividend achiever every 2 hours
    # if (datetime.datetime.now().hour in range(6, 23, 1)):
    random_dividend_chart(api_v1, api_v2, '20y')



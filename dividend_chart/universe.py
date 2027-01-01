"""The ticker universe: dividend ETF holdings.

SCHD, SDY, SPYD, VIG and DGRO holdings from SEC N-PORT filings,
cached locally for a week. The bot picks from this list, the
newsletter scan screens it.
"""
import datetime
import os
import random

import pandas as pd

HOLDINGS_CACHE = os.path.join(os.path.dirname(__file__), 'holdings.csv')
HOLDINGS_CACHE_DAYS = 7

def load_cached_holdings() -> list:
    # Cached holdings as (etf, ticker) pairs, empty when there is no cache
    # Share classes keep a dash, e.g. BRK-B, as Yahoo writes them
    try:
        holdings = pd.read_csv(HOLDINGS_CACHE)
        return [(row.ETF, row.Ticker.strip()) for row in holdings.itertuples()
                if isinstance(row.Ticker, str)
                and row.Ticker.strip().replace('-', '').isalpha()]
    except Exception:
        return []

def nport_holdings(requests, cik: int, series_id: str) -> list:
    """
    Holdings of an ETF from its latest public SEC N-PORT filing.

    Vanguard and iShares block direct holdings downloads, but every fund
    files its positions with the SEC each quarter (NPORT-P), published
    with a lag of about two months. Positions come with a ticker for
    iShares, Vanguard only gives CUSIPs, mapped back to tickers with
    OpenFIGI, 10 at a time as their free API allows.

    Returns:
    -------
    list of tickers, empty when the filing cannot be read
    """
    import re
    import time
    import xml.etree.ElementTree as ElementTree

    # The SEC asks for a user agent saying who is calling
    headers = {'User-Agent': 'DividendChart research contact@example.com'}
    feed = requests.get(
        'https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany'
        f'&CIK={series_id}&type=NPORT-P&owner=include&count=10&output=atom',
        headers=headers, timeout=30)
    accession = re.search(r'<accession-number>([^<]+)</accession-number>',
                          feed.text).group(1).replace('-', '')
    filing = requests.get(
        f'https://www.sec.gov/Archives/edgar/data/{cik}/{accession}/primary_doc.xml',
        headers=headers, timeout=60)
    root = ElementTree.fromstring(filing.content)

    # Tag names carry the filing namespace, compare the local part only
    def local(element):
        return element.tag.rsplit('}', 1)[-1]

    symbols = []
    cusips = []
    for position in root.iter():
        if local(position) != 'invstOrSec':
            continue
        fields = {}
        for element in position.iter():
            if local(element) in ('assetCat', 'cusip'):
                fields.setdefault(local(element), element.text)
            elif local(element) == 'ticker':
                fields['ticker'] = element.get('value')
        # EC is common equity, the rest is cash, debt and the like
        if fields.get('assetCat') != 'EC':
            continue
        if fields.get('ticker'):
            symbols.append(fields['ticker'])
        elif fields.get('cusip'):
            cusips.append(fields['cusip'])

    for start in range(0, len(cusips), 10):
        jobs = [{'idType': 'ID_CUSIP', 'idValue': cusip, 'exchCode': 'US'}
                for cusip in cusips[start:start + 10]]
        response = requests.post('https://api.openfigi.com/v3/mapping',
                                 json=jobs, impersonate='chrome', timeout=60)
        for result in response.json():
            if result.get('data'):
                symbols.append(result['data'][0]['ticker'])
        # Free OpenFIGI allows 25 calls a minute
        time.sleep(2.5)

    return symbols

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

    # VIG and DGRO, Vanguard and iShares block their holdings files,
    # so these two come from their SEC N-PORT filings instead
    for etf, cik, series_id in [('VIG', 734383, 'S000011322'),
                                ('DGRO', 1100663, 'S000045648')]:
        try:
            symbols = nport_holdings(requests, cik, series_id)
            if symbols:
                holdings += [(etf, symbol) for symbol in symbols]
                downloaded.append(etf)
        except Exception as e:
            print(f'{etf} holdings: {e}')

    # Clean up, some holdings are cash or futures with no usable ticker
    # Share classes arrive as BRK/B, Yahoo writes them BRK-B
    holdings = [(etf, ticker.strip().replace('/', '-'))
                for etf, ticker in holdings
                if isinstance(ticker, str)
                and ticker.strip().replace('/', '').replace('-', '').isalpha()]
    holdings = list(dict.fromkeys(holdings))

    if len(downloaded) == 5 and holdings:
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

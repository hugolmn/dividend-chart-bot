"""Tweet text: ticker details and the seven experiment variants.

Numbers come from stats.dividend_stats, the same snapshot the
cards render, so text and image can never disagree.
"""
from dividend_chart.data import adjusted_eps, last_at_this_yield
from dividend_chart.stats import dividend_stats


def generate_tweet_ticker_details(info: dict, currency_symbol: str='$') -> list[str]:
    """
    Generate tweet text based on a ticker and currency symbol.

    Parameters:
    ----------
    info: dict
        Information about ticker from yf.Ticker
    currency_symbol: str
        Symbol for ticker currency

    Returns:
    -------
    list of text parts of the tweet
    """
    # Equity
    if info['quoteType'] == "EQUITY":
        # displayName is the short clean name, e.g. Merck
        name = info.get('displayName') or info['shortName']
        details = [f"{name} ${info['symbol']}"]
        
        if sector := info.get('sector'):
            details += [f"• Sector: {sector}"]
        
        if industry := info.get('industry'):
            details += [f"• Industry: {industry}"]
        
        if market_cap := info.get('marketCap'):
            details += [f"• Market Cap: {currency_symbol}{market_cap/1e9:.1f}B"]
        
        # Adjusted EPS both ways: trailing from reported quarters,
        # forward is already adjusted consensus. Yahoo trailingPE is
        # GAAP and one-off charges distort it
        price = info.get('currentPrice') or info.get('regularMarketPrice')
        eps = adjusted_eps(info['symbol']) if info.get('sector') != 'Real Estate' else None
        trailing_pe = price / eps if price and eps else None
        if trailing_pe and trailing_pe > 0:
            if (forward_pe := info.get('forwardPE')) and forward_pe > 0:
                details += [f"• P/E (TTM adj.) {trailing_pe:.1f}, P/E (FWD) {forward_pe:.1f}"]
            else:
                details += [f"• P/E (TTM adj.): {trailing_pe:.1f}"]

        if ev_ebitda := info.get('enterpriseToEbitda'):
            if (pb_ratio := info.get('priceToBook')) and pb_ratio > 0:
                details += [f"• EV/EBITDA: {ev_ebitda:.1f}, Price/Book: {pb_ratio:.1f}"]
            else:
                details += [f"• EV/EBITDA: {ev_ebitda:.1f}"]

        if (dividend_rate := info.get('dividendRate')) and (dividend_yield := info.get('dividendYield')):
            # dividendYield is in percent since yfinance 0.2.58, not a fraction anymore
            details += [f"• Forward Dividend & Yield: {dividend_rate:.2f} ({dividend_yield:.1f}%)"]
            last = last_at_this_yield(info['symbol'], dividend_yield / 100)
            if last:
                label, date = last
                details += [f"• Last this {label}: {date:%b %Y}"]

    # ETF
    elif info['quoteType'] == "ETF":
        # displayName is the short clean name, e.g. Merck
        name = info.get('displayName') or info['shortName']
        details = [f"{name} ${info['symbol']}"]

        if 'holdings' in info:
            holdings = ['$' + holding['symbol'] for holding in info['holdings'][:5] if holding['symbol'] != '']
            details += [f"• Top holdings: {' '.join(holdings)}"]

        if 'totalAssets' in info and info['totalAssets']:
            details += [f"• AUM: {currency_symbol}{info['totalAssets']/1e9:.2f}B"]

        if 'equityHoldings' in info:
            equity_holdings = info['equityHoldings']
            if 'priceToEarnings' in equity_holdings and equity_holdings['priceToEarnings']:
                details += [f"• P/E: {info['equityHoldings']['priceToEarnings']:.1f}"]
    # Unknown
    else:
        details = [
            f"Chart for ${info['symbol']}!"
        ]

    return details

def tweet_length(text: str) -> int:
    """Weighted length on X: most characters count 1, emoji and
    bullets count 2, a cashtag counts like plain text."""
    return sum(2 if ord(char) > 0x2000 else 1 for char in text)


def generate_tweet_variant(ticker: str, version: str, currency_symbol: str = '$') -> str:
    """
    One of the 7 text versions of the January 2027 experiment.

    Each version is a different angle, long enough to use the feed
    but under 280 weighted characters so nothing hides behind a tap: verdict, price
    position, dividend safety, multiples, quality, analyst view,
    sector identity. The original bullet format is the baseline
    from the first posts and stays out of the rotation. Fields
    that are distorted or meaningless for the sector are dropped,
    never printed. Percentages are recomputed from the rounded
    figures shown.
    """
    stats = dividend_stats(ticker)
    info = stats['info']
    name = f"{stats['name']} ${ticker}"
    sector = info.get('sector')

    def price_fmt(value):
        return f"{currency_symbol}{value:.1f}" if stats['price'] < 20 else f"{currency_symbol}{value:.0f}"

    def shown(value):
        return float(price_fmt(value)[1:])

    price = price_fmt(stats['price'])
    yield_now = f"{stats['yield'] * 100:.2f}%"
    percentile = stats['percentile']
    suffix = ('st' if percentile % 10 == 1 and percentile % 100 != 11
              else 'nd' if percentile % 10 == 2 and percentile % 100 != 12
              else 'rd' if percentile % 10 == 3 and percentile % 100 != 13 else 'th')

    def sane(value, low, high):
        return value if value is not None and low < value < high else None

    if version == 'V1':
        # Verdict only
        to_median = shown(stats['median_price']) / shown(stats['price']) - 1
        if round(to_median * 100) == 0:
            verdict = 'Near its median yield'
        else:
            verdict = f"{to_median * 100:+.0f}% to median yield"
        lines = [name, verdict,
                 f"Yield {yield_now} at {price} vs 25y median {stats['median_yield'] * 100:.2f}%",
                 f"Median yield means {price_fmt(stats['median_price'])}",
                 f"Dividend {currency_symbol}{stats['yearly_dividend']:.2f}/yr · {percentile}{suffix} percentile",
                 f"{sector} · {currency_symbol}{stats['market_cap'] / 1e9:.0f}B mcap" if sector and stats['market_cap'] else sector or '']

    elif version == 'V2':
        # Yield percentile and where the price sits in its 52w range
        lines = [name, f"{percentile}{suffix} yield percentile in 25y"]
        low, high = info.get('fiftyTwoWeekLow'), info.get('fiftyTwoWeekHigh')
        if low and high and high > low:
            position = (shown(stats['price']) - shown(low)) / (shown(high) - shown(low))
            lines.append(f"{price}, {position * 100:.0f}% up its 52w range "
                         f"({price_fmt(low)}-{price_fmt(high)})")
            lines.append(f"{(shown(stats['price']) / shown(high) - 1) * 100:+.0f}% vs 52w high · "
                         f"{(shown(stats['price']) / shown(low) - 1) * 100:+.0f}% vs 52w low")
        else:
            lines.append(f"{price}")
        lines.append(f"Yield {yield_now} vs 25y median {stats['median_yield'] * 100:.2f}%")
        averages = []
        for label, key in [('50d avg', 'fiftyDayAverage'), ('200d avg', 'twoHundredDayAverage')]:
            average = info.get(key)
            if average and .5 < average / stats['price'] < 2:
                averages.append(f"{label} {price_fmt(average)}")
        if averages:
            lines.append(' · '.join(averages))

    elif version == 'V3':
        # Dividend safety: size, payout, growth, cuts
        first = f"Dividend {currency_symbol}{stats['yearly_dividend']:.2f}/yr"
        if stats['payout']:
            first += f" · payout {stats['payout'] * 100:.0f}%"
        lines = [name, first]
        second = []
        if stats['div_cagr_5y'] is not None:
            second.append(f"5y dividend growth {stats['div_cagr_5y'] * 100:+.1f}%/yr")
        if stats['cut_5y']:
            second.append('dividend cut in last 5y')
        if second:
            lines.append(' · '.join(second))
        lines.append(f"Yield {yield_now} · {percentile}{suffix} percentile in 25y")
        debt = sane(info.get('debtToEquity'), 0, 500)
        if debt is not None and sector not in ('Financial Services', 'Real Estate'):
            lines.append(f"Debt/equity {debt / 100:.2f}x")
        if stats['market_cap']:
            lines.append(f"{sector} · {currency_symbol}{stats['market_cap'] / 1e9:.0f}B mcap" if sector else f"{currency_symbol}{stats['market_cap'] / 1e9:.0f}B mcap")

    elif version == 'V4':
        # Valuation multiples, no verdict
        multiples = []
        forward_pe = sane(info.get('forwardPE'), 0, 60)
        trailing_pe = sane(info.get('trailingPE'), 0, 60)
        if sector == 'Real Estate':
            forward_pe = trailing_pe = None  # P/E means little for REITs
        if forward_pe:
            multiples.append(f"Fwd P/E {forward_pe:.1f}")
        if trailing_pe and trailing_pe != forward_pe:
            multiples.append(f"trailing {trailing_pe:.1f}")
        ev_ebitda = sane(info.get('enterpriseToEbitda'), 0, 40)
        if ev_ebitda and sector not in ('Financial Services', 'Real Estate'):
            multiples.append(f"EV/EBITDA {ev_ebitda:.1f}")
        price_book = sane(info.get('priceToBook'), 0, 40)
        if price_book:
            multiples.append(f"P/B {price_book:.1f}")
        sales = []
        peg = sane(info.get('trailingPegRatio') or info.get('pegRatio'), 0, 5)
        if peg:
            sales.append(f"PEG {peg:.2f}")
        ev_sales = sane(info.get('enterpriseToRevenue'), 0, 30)
        if ev_sales and sector not in ('Financial Services', 'Real Estate'):
            sales.append(f"EV/Revenue {ev_sales:.1f}")
        price_sales = sane(info.get('priceToSalesTrailing12Months'), 0, 30)
        if price_sales:
            sales.append(f"P/S {price_sales:.1f}")
        lines = [name] + [' · '.join(part) for part in (multiples, sales) if part]
        lines.append(f"Yield {yield_now} · {percentile}{suffix} percentile in 25y")
        if stats['market_cap']:
            lines.append(f"{price} · {currency_symbol}{stats['market_cap'] / 1e9:.0f}B mcap")

    elif version == 'V5':
        # Quality: returns, margins, growth, beta
        first, second = [], []
        roe = sane(info.get('returnOnEquity'), -1, 1)
        if roe is not None:
            first.append(f"ROE {roe * 100:.0f}%")
        margin = sane(info.get('operatingMargins'), -1, 1)
        if margin is not None:
            first.append(f"operating margin {margin * 100:.0f}%")
        profit = sane(info.get('profitMargins'), -1, 1)
        if profit is not None:
            first.append(f"net margin {profit * 100:.0f}%")
        growth = sane(info.get('revenueGrowth'), -1, 1)
        if growth is not None:
            second.append(f"revenue growth {growth * 100:+.1f}%")
        earnings = sane(info.get('earningsGrowth'), -.6, .6)
        if earnings is not None:
            second.append(f"earnings growth {earnings * 100:+.1f}%")
        third = []
        debt = sane(info.get('debtToEquity'), 0, 500)
        if debt is not None and sector not in ('Financial Services', 'Real Estate'):
            third.append(f"debt/equity {debt / 100:.2f}x")
        current = sane(info.get('currentRatio'), 0, 10)
        if current is not None and sector not in ('Financial Services', 'Real Estate'):
            third.append(f"current ratio {current:.2f}")
        beta = sane(info.get('beta'), 0, 3)
        if beta is not None:
            third.append(f"beta {beta:.2f}")
        lines = [name] + [' · '.join(part) for part in (first, second, third) if part]
        lines.append(f"Yield {yield_now}")
        if len(lines) == 1:
            lines.append(f"Yield {yield_now} · {percentile}{suffix} percentile in 25y")
        if stats['market_cap']:
            lines.append(f"{sector} · {currency_symbol}{stats['market_cap'] / 1e9:.0f}B mcap" if sector else f"{currency_symbol}{stats['market_cap'] / 1e9:.0f}B mcap")

    elif version == 'V6':
        # What analysts and short sellers think
        lines = [name]
        target = info.get('targetMeanPrice')
        if target and .5 < target / stats['price'] < 2:
            gap = shown(target) / shown(stats['price']) - 1
            lines.append(f"Analyst target {price_fmt(target)}, {gap * 100:+.0f}% vs {price}")
        second = []
        opinions = info.get('numberOfAnalystOpinions') or 0
        consensus = {'strong_buy': 'Strong buy', 'buy': 'Buy', 'hold': 'Hold',
                     'sell': 'Sell', 'strong_sell': 'Strong sell'}.get(info.get('recommendationKey'))
        if consensus and opinions >= 3:
            second.append(f"{consensus} consensus ({opinions} analysts)")
        short = sane(info.get('shortPercentOfFloat'), 0, .5)
        if short is not None:
            second.append(f"short interest {short * 100:.1f}%")
        low, high = info.get('targetLowPrice'), info.get('targetHighPrice')
        if low and high and low < high and .3 < low / stats['price'] and high / stats['price'] < 3:
            lines.append(f"Target range {price_fmt(low)} to {price_fmt(high)}")
        mean = sane(info.get('recommendationMean'), 1, 5)
        if consensus and opinions >= 3 and mean:
            second[0] += f", mean score {mean:.1f}/5"
        institutions = sane(info.get('heldPercentInstitutions'), 0, 1)
        if institutions is not None:
            second.append(f"{institutions * 100:.0f}% held by institutions")
        if second:
            lines.append(' · '.join(second))
        lines.append(f"Yield {yield_now} · {percentile}{suffix} percentile in 25y")

    elif version == 'V7':
        # Sector identity and size
        identity = ' · '.join(part for part in (sector, info.get('industry')) if part)
        lines = [name]
        if identity:
            lines.append(identity)
        size = ''
        if stats['market_cap']:
            cap = stats['market_cap'] / 1e9
            size = f"{currency_symbol}{cap / 1000:.2f}T mcap · " if cap >= 1000 else f"{currency_symbol}{cap:.0f}B mcap · "
        country = info.get('country')
        lines.append(f"{size}{country}" if country else size.rstrip(' ·'))
        employees = info.get('fullTimeEmployees')
        if employees and 100 < employees < 5000000:
            lines.append(f"{employees:,} employees")
        lines.append(f"{price} · yield {yield_now}, {percentile}{suffix} percentile in 25y")
        lines.append(f"Dividend {currency_symbol}{stats['yearly_dividend']:.2f}/yr")

    else:
        raise ValueError(f'Unknown text version {version}')

    lines = [line for line in lines if line]
    text = '\n'.join(lines)
    while tweet_length(text) > 270 and len(lines) > 2:
        # Long names or industries: drop the last line, keep the angle
        lines = lines[:-1]
        text = '\n'.join(lines)
    return text



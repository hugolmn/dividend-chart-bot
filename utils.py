import yfinance as yf
import pandas as pd
import numpy as np
import seaborn as sns
import datetime
import os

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
        
        if (trailing_pe := info.get('trailingPE')) and trailing_pe > 0 and (sector := info.get('sector') != 'Real Estate') :
            if (forward_pe := info.get('forwardPE')) and forward_pe > 0:
                details += [f"• P/E (TTM) {trailing_pe:.1f}, P/E (FWD) {forward_pe:.1f}"]
            else:
                details += [f"• P/E (TTM): {trailing_pe:.1f}"]

        if ev_ebitda := info.get('enterpriseToEbitda'):
            if (pb_ratio := info.get('priceToBook')) and pb_ratio > 0:
                details += [f"• EV/EBITDA: {ev_ebitda:.1f}, Price/Book: {pb_ratio:.1f}"]
            else:
                details += [f"• EV/EBITDA: {ev_ebitda:.1f}"]

        if (dividend_rate := info.get('dividendRate')) and (dividend_yield := info.get('dividendYield')):
            # dividendYield is in percent since yfinance 0.2.58, not a fraction anymore
            details += [f"• Forward Dividend & Yield: {dividend_rate:.2f} ({dividend_yield:.1f}%)"]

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

def load_ticker_data(ticker: str, period: str) -> pd.DataFrame:
    """
    Returns stock history from a ticker and a period.

    Parameters:
    ----------
    - ticker: str
        Ticker from yahoo finance
    - period: str
        Period to collect data from (ytd, 1wk, 1m, 6m, 1y, 10y, ..., max)

    Returns:
    -------
    - pd.DataFrame containing stock historical data
    """
    return yf.Ticker(ticker).history(
        period=period,
        auto_adjust=False
    )

def process_dividend_history(history: pd.DataFrame) -> pd.DataFrame:
    # Get df with dividend distributions
    dividends = history.loc[history.Dividends > 0, 'Dividends'].to_frame()

    # Keep one distribution per month
    dividends['Month'] = dividends.index.to_period('1M')
    dividends = (dividends
        .reset_index()
        .groupby('Month', as_index=False)
        .first()
        .set_index('Date')
        .drop(columns=['Month'])
    )

    # Count distributions per year
    yearly_distributions = dividends.groupby(dividends.index.year).Dividends.count()
    # First and current year do not have all distributions, use next and previous year's numbers
    yearly_distributions.iloc[0] = yearly_distributions.iloc[1]
    yearly_distributions.iloc[-1] = yearly_distributions.iloc[-2]
    # Map values
    dividends['AnnualDividendCount'] = dividends.index.year.map(yearly_distributions)
    dividends['AnnualDividendCount'] = pd.cut(
        dividends.AnnualDividendCount,
        bins=[-np.inf, 0, 1, 2, 3, 4, 8, 12],
        labels=[0, 1, 2, 4, 4, 4, 12],
        ordered=False,
    ).astype(int)

    dividends['SmoothedDividends'] = (dividends
        .Dividends
        .rolling(5, center=True)
        .median()
    )
    # ).bfill().ffill()
    dividends['SmoothedDividends'] = dividends.SmoothedDividends.combine_first(dividends.Dividends)
    # dividends['YearlyDividends'] = dividends.SmoothedDividends * dividends.AnnualDividendCount

    dividends['YearlyDividends']= np.where(
        dividends.AnnualDividendCount <= 3, 
        dividends.index.year.map(dividends.groupby(dividends.index.year).Dividends.sum()),
        dividends.SmoothedDividends * dividends.AnnualDividendCount
    )

    if len(dividends) < 4:
        raise ValueError('Not enough dividend history')

    # Get at least one full year
    dividends = dividends.loc[dividends.index > dividends.index[0] + datetime.timedelta(days=365)]
    if len(dividends) == 0:
        raise ValueError('Not enough dividend history')

    # Growth in dividends since beginning of timeframe
    dividends['DivGrowth'] = dividends['YearlyDividends'] / dividends['YearlyDividends'].iloc[0] - 1
    dividends = dividends.reset_index()
    
    return dividends

# Mobile chart (portrait, made for the X app timeline)
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.patheffects as path_effects
from matplotlib.patches import FancyBboxPatch, Polygon
from matplotlib.ticker import FuncFormatter

def generate_mobile_chart(ticker: str, period: str, name: str = '', currency_symbol: str = '$'):
    """
    Generate the portrait dividend chart for a ticker.

    Header with the company name and a row of metrics, a bar showing
    where the current price sits between the prices corresponding to
    the highest and lowest yield of the period, the price with the
    yield percentile bands, and the yield below it, filled against
    its median in the colour of its percentile zone. Segment widths
    of the bar are proportional to the price cutoffs.

    Parameters:
    ----------
    - ticker: str
        Ticker from yahoo finance
    - period: str
        Period to collect data from (only years are supported, e.g. '20y')
    - name: str
        Company name shown next to the ticker, can be left empty
    - currency_symbol: str
        Symbol for ticker currency

    Returns:
    -------
    - matplotlib figure, save it with fig.savefig('chart.png')
    """
    # Fetch one extra year, the first year of dividends is dropped in process_dividend_history
    history = load_ticker_data(ticker=ticker, period=f"{int(period.split('y')[0]) + 1}y")
    dividends = process_dividend_history(history)

    # Merge dividends with price history
    df = pd.merge(
        left=history.reset_index(),
        right=dividends.drop(columns=['Dividends']),
        on='Date',
        how='left'
    ).ffill(limit=300).fillna(0)

    # Keep data from first dividend
    df = df.loc[df[df.YearlyDividends > 0].index[0]:]
    df = df[df.YearlyDividends.notna()].copy()
    df['DividendYield'] = df.YearlyDividends / df.Close
    df['Date'] = pd.to_datetime(df['Date']).dt.tz_localize(None)

    # Ignore token-dividend initiation years: a near-zero yield at the
    # start (UnitedHealth paid 3 cents a year until 2010) makes the
    # lowest-yield bound explode and squeezes the whole bar into one
    # end. Drop the leading stretch paying under 5% of today's yearly
    # dividend, at most 5 years of it, and always keep at least 10.
    # The 5-year cap trims exactly 5 years when the stretch is longer,
    # rather than nothing, so a higher threshold never trims less.
    below_token_yield = df.YearlyDividends < .05 * df.YearlyDividends.iloc[-1]
    if below_token_yield.iloc[0] and not below_token_yield.all():
        first_real_dividend = below_token_yield.values.argmin()
        trimmed_years = (df.Date.iloc[first_real_dividend] - df.Date.min()).days / 365
        if trimmed_years > 5:
            first_real_dividend = (df.Date >= df.Date.min() + pd.Timedelta(days=5 * 365)).values.argmax()
        remaining_years = (df.Date.max() - df.Date.iloc[first_real_dividend]).days / 365
        if remaining_years >= 10:
            df = df.iloc[first_real_dividend:]

    # Price corresponding to each yield decile, for every date
    quantiles = df.DividendYield.quantile(q=np.arange(0, 1.1, .1))
    bands = pd.DataFrame(df.YearlyDividends.to_numpy()[:, None] / quantiles.to_numpy(), index=df.Date)

    price = df.Close.iloc[-1]
    current_yield = df.DividendYield.iloc[-1]
    yearly_dividends = df.YearlyDividends.iloc[-1]
    median_yield = df.DividendYield.median()
    # Price at which the yield would be back to its median
    median_price = yearly_dividends / median_yield
    # Percentile of the current yield, kept between 1st and 99th
    percentile = min(99, max(1, round((df.DividendYield < current_yield).mean() * 100)))
    percentile_suffix = ('st' if percentile % 10 == 1 and percentile % 100 != 11
                         else 'nd' if percentile % 10 == 2 and percentile % 100 != 12
                         else 'rd' if percentile % 10 == 3 and percentile % 100 != 13
                         else 'th')

    # Dividend growth keeps the Newsletter Candidates definition: last
    # complete calendar year against five years earlier, as a CAGR
    annual_dividends = history[history.Dividends > 0].groupby(
        history[history.Dividends > 0].index.year
    ).Dividends.sum()
    annual_complete = annual_dividends.iloc[:-1]
    if len(annual_complete) >= 6:
        div_5y_cagr = (annual_complete.iloc[-1] / annual_complete.iloc[-6]) ** (1 / 5) - 1
    else:
        div_5y_cagr = np.nan

    # Payout ratio as reported by Yahoo, only shown when it is
    # consistent: with negative trailing earnings it can flatter
    # exactly the cheapest-looking stocks
    info = yf.Ticker(ticker).info
    payout = info.get('payoutRatio')
    payout_ok = bool(payout and 0 < payout <= 1 and (info.get('trailingEps') or 0) > 0)
    if not name:
        name = info.get('displayName') or info.get('shortName') or ticker
        for suffix in [', Inc.', ' Inc.', ' Corporation', ' Corp.', ' Company', ' Co.']:
            name = name.removesuffix(suffix)

    # Colors, flat and print-like
    background = '#111318'
    font_color = '#fafafa'
    label_color = '#9aa0a6'
    metric_label_color = '#a7b0c2'
    dim_color = '#565d66'
    blue_tint = '#8fb6dd'
    red_tint = '#e08a8a'
    palette = sns.color_palette('vlag_r', len(quantiles) - 1).as_hex()
    left, right = .064, .936
    panel_width = .775

    # Prices are integers, one decimal only for stocks under 20
    def price_fmt(value):
        return f"{currency_symbol}{value:.1f}" if price < 20 else f"{currency_symbol}{value:.0f}"

    # Lato is installed in the docker image, register it when running locally
    import glob
    from matplotlib import font_manager
    for font_file in glob.glob(os.path.expanduser('~/.local/share/fonts/lato/*.ttf')):
        font_manager.fontManager.addfont(font_file)
    plt.rcParams['font.family'] = 'Lato'
    fig = plt.figure(figsize=(10.8, 13.5), dpi=100)
    fig.patch.set_facecolor(background)

    # One tick every 5 years ending 4 years ago, plus Now
    x_ticks = [pd.Timestamp(df.Date.max().year - n, 1, 1) for n in (14, 9, 4)
               if pd.Timestamp(df.Date.max().year - n, 1, 1) >= df.Date.min()]
    x_ticks.append(df.Date.max())
    x_labels = [str(tick.year) for tick in x_ticks[:-1]] + ['Now']

    def style_ax(ax, rect, date_labels=False):
        ax = fig.add_axes(rect)
        ax.set_facecolor(background)
        for spine in ax.spines.values():
            spine.set_visible(False)
        ax.tick_params(colors=label_color, labelsize=18, length=0, pad=1)
        ax.grid(True, color=label_color, lw=.7, alpha=.16, linestyle=(0, (2, 4)))
        ax.set_axisbelow(True)
        ax.set_xticks(x_ticks)
        ax.set_xticklabels(x_labels if date_labels else [])
        ax.yaxis.tick_right()
        for tick in x_ticks:
            ax.axvline(tick, color='white', alpha=.12, lw=.9, zorder=3)
        ax.set_xlim(df.Date.min(), df.Date.max())
        return ax

    def nice_ticks(low, high):
        # Round axis steps of 1, 2, 2.5 or 5 times a power of ten
        raw_step = (high - low) / 4
        steps = [m * 10**k for k in range(-3, 6) for m in (1, 2, 2.5, 5)]
        step = min(steps, key=lambda value: abs(np.log(value / raw_step)))
        ticks = np.arange(np.ceil(low / step) * step, high + step / 2, step)
        return ticks[ticks <= high], step

    def finish_axis(ax, ticks, step, value):
        # Axis values in their own column, right-aligned on the card
        # edge. Keep both labels when the current value overlaps a
        # tick: dim the tick, the endpoint label has a halo
        nearest = min(ticks, key=lambda tick: abs(tick - value))
        for tick_label, tick in zip(ax.get_yticklabels(), ticks):
            tick_label.set_ha('right')
            if tick == nearest and abs(tick - value) < .35 * step:
                tick_label.set_color(dim_color)
        ax.tick_params(axis='y', pad=76, labelsize=21)

    def endpoint(ax, value, text):
        ax.plot([df.Date.iloc[-1]], [value], marker='o', markersize=9,
                markerfacecolor='white', markeredgecolor=background,
                markeredgewidth=2, zorder=6, clip_on=False)
        ax.annotate(text, (df.Date.iloc[-1], value), color=font_color,
                    fontsize=26, fontweight='bold', xytext=(8, 0),
                    textcoords='offset points', va='center', clip_on=False,
                    path_effects=[path_effects.withStroke(linewidth=6, foreground=background)])

    # Header, handle on the same baseline, thin gray line under it
    fig.text(left, .928, f"{name} ${ticker}", color=font_color,
             fontsize=43 if len(name) + len(ticker) <= 20 else 34,
             fontweight='bold', va='baseline')
    fig.text(right, .928, '@DividendChart', color=label_color, fontsize=21,
             va='baseline', ha='right')
    fig.add_artist(plt.Line2D([left, right], [.912, .912],
                              transform=fig.transFigure, color='#4b5568', lw=1.2))

    # Metrics row, last one right-aligned on the card edge. Payout is
    # dropped when inconsistent, the other five respread
    stats = [
        ('Price', price_fmt(price)),
        ('Yield', f"{current_yield:.1%}"),
        ('Percentile', f"{percentile}{percentile_suffix}"),
        ('To Median', '≈0%' if abs(median_price / price - 1) < .005
         else f"{median_price / price - 1:+.0%}"),
        ('Div 5Y CAGR', f"{div_5y_cagr:+.1%}" if not np.isnan(div_5y_cagr) else 'n/a'),
    ]
    if payout_ok:
        stats += [('Payout', f"{payout:.0%}")]
    for i, (label, value) in enumerate(stats):
        x = right if i == len(stats) - 1 else left + i * (right - .075 - left) / (len(stats) - 1)
        ha = 'right' if i == len(stats) - 1 else 'left'
        fig.text(x, .894, label, color=metric_label_color, fontsize=19, va='top', ha=ha)
        fig.text(x, .864, value, color=font_color, fontsize=31,
                 fontweight='bold', va='top', ha=ha)

    # Bar with the percentile bands, widths proportional to the price
    # cutoffs. Bounds are in increasing price order, highest yield first
    bounds = (yearly_dividends / quantiles).iloc[::-1].values
    xs = (bounds - bounds[0]) / (bounds[-1] - bounds[0])
    current_x = (price - bounds[0]) / (bounds[-1] - bounds[0])
    bar_y = .765
    ax_bar = fig.add_axes([left, bar_y, right - left, .024])
    ax_bar.axis('off')
    ax_bar.set_xlim(0, 1)
    ax_bar.set_ylim(0, 1)
    for i in range(10):
        ax_bar.axvspan(xs[i], xs[i + 1], color=palette[::-1][i], lw=0)
    # Current position: white rounded rectangle with a thin gray
    # outline, triangle floating above it with a gap. Drawn in figure
    # coordinates so the corners round properly, triangle last so it
    # stays on top
    marker_x = left + current_x * (right - left)
    fig.add_artist(FancyBboxPatch(
        (marker_x - .006, bar_y - .003), .012, .030,
        boxstyle='round,pad=0,rounding_size=0.005',
        facecolor=font_color, edgecolor='#6b7280', lw=1.0,
        clip_on=False, zorder=4, transform=fig.transFigure,
    ))
    fig.add_artist(Polygon(
        [(marker_x - .008, bar_y + .046), (marker_x + .008, bar_y + .046),
         (marker_x, bar_y + .032)],
        closed=True, facecolor=font_color, edgecolor='#6b7280', lw=.8,
        clip_on=False, zorder=5, transform=fig.transFigure,
    ))
    # Small ticks under the bar at the highest, median and lowest
    # yield, end ticks shifted in so they stay within the bar
    tick_inset = (xs[10] - xs[0]) * .002
    for tick_x, tick_color in ((xs[0] + tick_inset, blue_tint),
                               (xs[5], font_color),
                               (xs[10] - tick_inset, red_tint)):
        ax_bar.plot([tick_x, tick_x], [-.36, -.16], color=tick_color, lw=2.4,
                    clip_on=False, transform=ax_bar.get_xaxis_transform())
    # Bar labels, median label slides right when an outlier bound
    # squeezes it against the highest yield label
    label_y = bar_y - .018
    fig.text(left, label_y, 'Highest Yield', color=blue_tint, fontsize=19, va='top')
    fig.text(left, label_y - .025, f"{quantiles.iloc[-1]:.1%} · {price_fmt(bounds[0])}",
             color=font_color, fontsize=21, fontweight='bold', va='top')
    median_x = max(left + xs[5] * (right - left), left + .235)
    fig.text(median_x, label_y, 'Median Yield', color=font_color, fontsize=19,
             fontweight='bold', va='top', ha='center')
    fig.text(median_x, label_y - .025, f"{median_yield:.1%} · {price_fmt(median_price)}",
             color=font_color, fontsize=21, fontweight='bold', va='top', ha='center')
    fig.text(right, label_y, 'Lowest Yield', color=red_tint, fontsize=19, va='top', ha='right')
    fig.text(right, label_y - .025, f"{quantiles.iloc[0]:.1%} · {price_fmt(bounds[-1])}",
             color=font_color, fontsize=21, fontweight='bold', va='top', ha='right')

    # Price chart with the yield percentile bands, weekly line
    fig.text(left, .668, 'Price', color=font_color, fontsize=26,
             fontweight='bold', va='top')
    ax = style_ax(fig, [left, .305, panel_width, .323])
    for i in range(10):
        ax.fill_between(bands.index, bands.iloc[:, i], bands.iloc[:, i + 1],
                        color=palette[i], alpha=.95, lw=0, step='post')
    weekly = pd.concat([df.iloc[::5], df.iloc[[-1]]])
    ax.plot(weekly.Date, weekly.Close, color='white', lw=2.4, zorder=5)
    price_low, price_high = df.Close.min() * .88, df.Close.max() * 1.07
    price_ticks, price_step = nice_ticks(price_low, price_high)
    ax.set_ylim(price_low, price_high)
    ax.set_yticks(price_ticks)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda value, pos: f"{currency_symbol}{value:.0f}"))
    # Thin solid lines at the round values, no dashed grid doubling up
    ax.grid(False, axis='y')
    for tick in price_ticks:
        ax.axhline(tick, color='white', alpha=.18, lw=.8, zorder=3)
    finish_axis(ax, price_ticks, price_step, price)
    endpoint(ax, price, price_fmt(price))

    # Yield ribbon, filled against the median in the colour of its
    # percentile zone. The decile comes from a smoothed yield so the
    # fill does not stripe around the zone boundaries
    fig.text(left, .275, 'Yield', color=font_color, fontsize=26,
             fontweight='bold', va='top')
    ax = style_ax(fig, [left, .056, panel_width, .174], date_labels=True)
    ax.axhline(median_yield * 100, color=label_color, lw=1.2, ls=(0, (2, 3)))
    weekly_yield = weekly.reset_index(drop=True)
    smoothed_yield = weekly_yield.DividendYield.rolling(5, center=True, min_periods=1).median()
    decile = np.clip(np.searchsorted(quantiles.values, smoothed_yield.values) - 1, 0, 9)
    start = 0
    for i in range(1, len(weekly_yield) + 1):
        if i == len(weekly_yield) or decile[i] != decile[start]:
            segment = slice(start, min(i + 1, len(weekly_yield)))
            ax.fill_between(weekly_yield.Date.iloc[segment], median_yield * 100,
                            weekly_yield.DividendYield.iloc[segment] * 100,
                            color=palette[::-1][9 - decile[start]], alpha=.9, lw=0)
            start = i
    ax.plot(weekly_yield.Date, weekly_yield.DividendYield * 100,
            color='white', lw=1.8, zorder=5)
    # Thin lines at round yield values, over the fill, covering the
    # whole axis range and not only the data range
    ax.grid(False, axis='y')
    for round_yield in range(int(np.ceil(df.DividendYield.min() * 100 - .5)),
                             int(np.floor(df.DividendYield.max() * 100 + .5)) + 1):
        ax.axhline(round_yield, color='white', alpha=.18, lw=.8, zorder=3)
    yield_low = df.DividendYield.min() * 100
    yield_high = df.DividendYield.max() * 100
    yield_ticks, yield_step = nice_ticks(yield_low - .15 * (yield_high - yield_low),
                                         yield_high + .08 * (yield_high - yield_low))
    ax.set_ylim(yield_low - .15 * (yield_high - yield_low),
                yield_high + .08 * (yield_high - yield_low))
    ax.set_yticks(yield_ticks)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda value, pos: f"{value:g}%"))
    finish_axis(ax, yield_ticks, yield_step, current_yield * 100)
    ax.set_xticklabels(x_labels, fontsize=24)
    endpoint(ax, current_yield * 100, f"{current_yield:.1%}")

    return fig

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
        details = [f"{info['shortName']} ${info['symbol']} :"]
        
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
        details = [f"{info['shortName']} ${info['symbol']} :"]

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
from matplotlib.ticker import FuncFormatter

def generate_mobile_chart(ticker: str, period: str, name: str = '', currency_symbol: str = '$'):
    """
    Generate the portrait dividend chart for a ticker.

    Price with the yield percentile bands on top, dividend yield below,
    and a bar at the top showing where the current price sits between
    the prices corresponding to the highest and lowest yield of the period.
    Segment widths of the bar are proportional to the price cutoffs.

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
    df = df[df.YearlyDividends.notna()]
    df['DividendYield'] = df.YearlyDividends / df.Close
    df['Date'] = pd.to_datetime(df['Date']).dt.tz_localize(None)

    # Price corresponding to each yield decile, for every date
    quantiles = df.DividendYield.quantile(q=np.arange(0, 1.1, .1))
    bands = pd.DataFrame(df.YearlyDividends.to_numpy()[:, None] / quantiles.to_numpy(), index=df.Date)
    bands.columns = [f"{decile * 10}%" for decile in bands.columns[::-1]]

    price = df.Close.iloc[-1]
    current_yield = df.DividendYield.iloc[-1]
    median_yield = df.DividendYield.quantile(q=0.5)
    # Price at which the yield would be back to its median
    median_price = price * current_yield / median_yield
    upside_downside = current_yield / median_yield - 1
    if upside_downside > 0:
        upside_downside_str = f"{upside_downside:.0%} upside to median yield (~{currency_symbol}{median_price:.0f})"
    else:
        upside_downside_str = f"{-upside_downside:.0%} downside to median yield (~{currency_symbol}{median_price:.0f})"

    # Colors from the streamlit theme
    background = "#0e1117"
    font_color = "#FAFAFA"
    label_color = "#9aa0a6"
    grid_color = "#49494a"
    palette = sns.color_palette("vlag_r", len(quantiles) - 1).as_hex()

    # Lato is installed in the docker image, register it when running locally
    import glob
    from matplotlib import font_manager
    for font_file in glob.glob(os.path.expanduser('~/.local/share/fonts/lato/*.ttf')):
        font_manager.fontManager.addfont(font_file)
    plt.rcParams['font.family'] = 'Lato'
    fig = plt.figure(figsize=(10.8, 13.5), dpi=100)
    fig.patch.set_facecolor(background)

    def style_ax(ax):
        ax.set_facecolor(background)
        for spine in ax.spines.values():
            spine.set_visible(False)
        ax.tick_params(colors=label_color, labelsize=23, length=0)
        ax.grid(True, color=grid_color, lw=.7, alpha=.55)
        ax.set_axisbelow(True)
        # One tick every 5 years, more than that is unreadable on a phone
        years = pd.date_range(df.Date.min(), df.Date.max(), freq='5YS')
        ax.set_xticks(years)
        ax.set_xticklabels([str(year.year) for year in years])

    # Title and upside/downside
    fig.text(.07, .97, f"${ticker}  {name}", color=font_color, fontsize=46, fontweight='bold', va='top')
    fig.text(.07, .912, upside_downside_str, color=font_color, fontsize=30, fontweight='bold', va='top')

    # Bar with the percentile bands, widths proportional to the price cutoffs
    # bounds are in increasing price order, so highest yield first
    yearly_dividends = df.YearlyDividends.iloc[-1]
    bounds = (yearly_dividends / quantiles).iloc[::-1].values
    xs = (bounds - bounds[0]) / (bounds[-1] - bounds[0])
    median_x = xs[5]
    current_x = (price - bounds[0]) / (bounds[-1] - bounds[0])

    ax_bar = fig.add_axes([.07, .812, .86, .042])
    ax_bar.axis('off')
    for i in range(10):
        ax_bar.axvspan(xs[i], xs[i + 1], color=palette[::-1][i], lw=0)
    for x in xs[1:-1]:
        ax_bar.axvline(x, color=background, lw=1.5)
    # Current price marker, dark with a white halo so it stays visible
    # on the pale segments around the median
    ax_bar.axvline(current_x, color=font_color, lw=6)
    ax_bar.axvline(current_x, color=background, lw=3)
    ax_bar.annotate('', (current_x, 1.04), xytext=(current_x, 1.32),
                    xycoords=('data', 'axes fraction'),
                    textcoords=('data', 'axes fraction'),
                    arrowprops=dict(arrowstyle='-|>', color=font_color, lw=0, mutation_scale=26),
                    annotation_clip=False)
    # Label inside the bar, flipped when the price is close to the right edge
    flip = current_x > .88
    label_color_price = background if .3 < current_x < .75 else font_color
    ax_bar.annotate(f"{currency_symbol}{price:.0f}", (current_x, .5), color=label_color_price,
                    fontsize=24, fontweight='bold', ha='right' if flip else 'left', va='center',
                    xycoords=('data', 'axes fraction'),
                    xytext=(-8 if flip else 8, 0), textcoords='offset points',
                    annotation_clip=False)
    ax_bar.set_xlim(0, 1)
    ax_bar.set_ylim(-1.5, 1.35)
    ax_bar.text(0, -1.55, f"Highest yield\n{quantiles.iloc[-1]:.1%} / {currency_symbol}{bounds[0]:.0f}",
                color=label_color, fontsize=23, va='top')
    ax_bar.text(median_x, -1.55, f"Median yield\n{median_yield:.1%} / {currency_symbol}{median_price:.0f}",
                color=font_color, fontsize=23, fontweight='bold', va='top', ha='center')
    ax_bar.text(1, -1.55, f"Lowest yield\n{quantiles.iloc[0]:.1%} / {currency_symbol}{bounds[-1]:.0f}",
                color=label_color, fontsize=23, va='top', ha='right')

    # Price chart with the yield percentile bands
    ax = fig.add_axes([.07, .36, .79, .32])
    style_ax(ax)
    # All 10 yield percentile bands
    for i, (col1, col2) in enumerate(zip(bands.columns[:-1], bands.columns[1:])):
        ax.fill_between(bands.index, bands[col1], bands[col2],
                        color=palette[i], alpha=.85, lw=0, step='post')
    ax.plot(df.Date, df.Close, color='white', lw=2.4)
    ax.set_ylim(df.Close.min() * .85, df.Close.max() * 1.18)
    ax.yaxis.tick_right()
    ax.yaxis.set_major_formatter(FuncFormatter(lambda value, pos: f"{currency_symbol}{value:.0f}"))
    ax.set_title('Price', color=font_color, fontsize=28, loc='left', fontweight='bold')
    ax.annotate(f"{currency_symbol}{price:.0f}", (df.Date.iloc[-1], price), color=font_color,
                fontsize=29, fontweight='bold', xytext=(8, 0),
                textcoords='offset points', va='center')

    # Dividend yield chart
    ax = fig.add_axes([.07, .09, .79, .20])
    style_ax(ax)
    ax.plot(df.Date, df.DividendYield * 100, color='white', lw=2.2)
    ax.yaxis.tick_right()
    ax.yaxis.set_major_formatter(FuncFormatter(lambda value, pos: f"{value:.0f}%"))
    ax.set_title('Yield', color=font_color, fontsize=28, loc='left', fontweight='bold')
    ax.annotate(f"{current_yield:.1%}", (df.Date.iloc[-1], current_yield * 100), color=font_color,
                fontsize=29, fontweight='bold', xytext=(8, 0),
                textcoords='offset points', va='center')

    fig.text(.07, .028, "@DividendChart", color=label_color, fontsize=22)
    return fig

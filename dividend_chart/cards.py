"""The cards: bot template and yield scatterplot.

Both render from one stock_snapshot and share header, metrics and
percentile bar through components. A card function takes a ticker
(or a ready snapshot, to avoid refetching) and returns a figure.
"""
import math

import matplotlib.patheffects as path_effects
import matplotlib.pyplot as plt
from matplotlib.ticker import FixedLocator, FuncFormatter, NullFormatter
import numpy as np
import pandas as pd

from dividend_chart import components, theme
from dividend_chart.stats import FORWARD_HORIZONS, stock_snapshot


def _snapshot(ticker, period, name, snapshot):
    return snapshot if snapshot is not None else stock_snapshot(ticker, period, name)


def mobile_card(ticker: str, period: str = '25y', name: str = '',
                currency_symbol: str = '$', snapshot: dict = None):
    """Portrait dividend chart: price bands over yield ribbon.

    Header with the company name and a row of metrics, a bar
    showing where the current price sits between the prices
    corresponding to the highest and lowest yield of the period,
    the price with the yield percentile bands, and the yield
    below it, filled against its median in the colour of its
    percentile zone. Bar segment widths follow the log price
    cutoffs, so equal distances mean equal percentage moves.
    """
    snap = _snapshot(ticker, period, name, snapshot)
    df, bands = snap['df'], snap['bands']
    price, current_yield = snap['price'], snap['yield']
    median_yield, median_price = snap['median_yield'], snap['median_price']
    quantiles = snap['quantiles']
    left, right, panel_width = theme.LEFT, theme.RIGHT, theme.PANEL_WIDTH

    def fmt(value):
        return components.price_fmt(snap, value, currency_symbol)

    fig = theme.new_card()

    # One tick every 5 years, ending last year, no Now
    last_tick_year = df.Date.max().year - 1
    last_tick_year -= last_tick_year % 5
    x_ticks = [pd.Timestamp(year, 1, 1) for year in range(last_tick_year, 1999, -5)
               if pd.Timestamp(year, 1, 1) >= df.Date.min()][::-1]
    x_labels = [str(tick.year) for tick in x_ticks]

    def style_ax(rect, date_labels=False):
        ax = fig.add_axes(rect)
        ax.set_facecolor(theme.BACKGROUND)
        for spine in ax.spines.values():
            spine.set_visible(False)
        ax.tick_params(colors=theme.LABEL_COLOR, labelsize=18, length=0, pad=1)
        ax.grid(True, color=theme.LABEL_COLOR, lw=.7, alpha=.16,
                linestyle=(0, (2, 4)))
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
        # Axis values in their own column, right-aligned on the
        # card edge. Hide the tick the endpoint label would sit on
        nearest = min(ticks, key=lambda tick: abs(tick - value))
        for tick_label, tick in zip(ax.get_yticklabels(), ticks):
            tick_label.set_ha('right')
            if tick == nearest and abs(tick - value) < .35 * step:
                tick_label.set_visible(False)
        ax.tick_params(axis='y', pad=76, labelsize=21)

    def endpoint(ax, value, text):
        ax.plot([df.Date.iloc[-1]], [value], marker='o', markersize=9,
                markerfacecolor='white', markeredgecolor=theme.BACKGROUND,
                markeredgewidth=2, zorder=6, clip_on=False)
        ax.annotate(text, (df.Date.iloc[-1], value), color=theme.FONT_COLOR,
                    fontsize=26, fontweight='bold', xytext=(8, 0),
                    textcoords='offset points', va='center', clip_on=False,
                    path_effects=[path_effects.withStroke(
                        linewidth=6, foreground=theme.BACKGROUND)])

    components.draw_header(fig, snap)
    components.draw_metrics(fig, snap, currency_symbol)

    # Bar bounds in increasing price order, highest yield first,
    # on a log price scale
    bounds = (snap['yearly_dividend'] / quantiles).iloc[::-1].values
    edges = ((np.log(bounds) - np.log(bounds[0]))
             / (np.log(bounds[-1]) - np.log(bounds[0])))
    current_frac = ((np.log(price) - np.log(bounds[0]))
                    / (np.log(bounds[-1]) - np.log(bounds[0])))
    components.draw_percentile_bar(fig, snap, left, right - left, .782,
                                   edges, current_frac, theme.PALETTE[::-1])

    # Price chart with the yield percentile bands, weekly line
    verdict = 'Upside' if median_price >= price else 'Downside'
    sentence = fig.text(left, .712, f'Price {verdict.lower()} to median yield: ',
                        color=theme.FONT_COLOR, fontsize=26,
                        fontweight='bold', va='top')
    fig.canvas.draw()
    width = sentence.get_window_extent().width / fig.get_figwidth() / fig.dpi
    fig.text(left + width, .712,
             f"{median_price / price - 1:+.0%} ({fmt(median_price)})",
             color=theme.FONT_COLOR, fontsize=26, fontweight='bold', va='top')
    ax = style_ax([left, .305, panel_width, .367])
    for i in range(10):
        ax.fill_between(bands.index, bands.iloc[:, i], bands.iloc[:, i + 1],
                        color=theme.PALETTE[i], alpha=.95, lw=0, step='post')
    weekly = pd.concat([df.iloc[::5], df.iloc[[-1]]])
    ax.plot(weekly.Date, weekly.Close, color='white', lw=2.4, zorder=5)
    price_low, price_high = df.Close.min() * .88, df.Close.max() * 1.07
    price_ticks, price_step = nice_ticks(price_low, price_high)
    ax.set_ylim(price_low, price_high)
    ax.set_yticks(price_ticks)
    ax.yaxis.set_major_formatter(
        FuncFormatter(lambda value, pos: f"{currency_symbol}{value:.0f}"))
    # Thin solid lines at the round values, no dashed grid doubling up
    ax.grid(False, axis='y')
    for tick in price_ticks:
        ax.axhline(tick, color='white', alpha=.18, lw=.8, zorder=3)
    finish_axis(ax, price_ticks, price_step, price)
    endpoint(ax, price, fmt(price))

    # Yield ribbon, filled against the median in the colour of its
    # percentile zone. The decile comes from a smoothed yield so
    # the fill does not stripe around the zone boundaries
    components.draw_panel_title(
        fig, f'Dividend yield vs median ({median_yield:.1%})', .275)
    ax = style_ax([left, .056, panel_width, .174], date_labels=True)
    ax.axhline(median_yield * 100, color=theme.LABEL_COLOR, lw=1.2,
               ls=(0, (2, 3)))
    weekly_yield = weekly.reset_index(drop=True)
    smoothed = weekly_yield.DividendYield.rolling(5, center=True, min_periods=1).median()
    decile = np.clip(np.searchsorted(quantiles.values, smoothed.values) - 1, 0, 9)
    start = 0
    for i in range(1, len(weekly_yield) + 1):
        if i == len(weekly_yield) or decile[i] != decile[start]:
            segment = slice(start, min(i + 1, len(weekly_yield)))
            ax.fill_between(weekly_yield.Date.iloc[segment], median_yield * 100,
                            weekly_yield.DividendYield.iloc[segment] * 100,
                            color=theme.PALETTE[::-1][9 - decile[start]],
                            alpha=.9, lw=0)
            start = i
    ax.plot(weekly_yield.Date, weekly_yield.DividendYield * 100,
            color='white', lw=1.8, zorder=5)
    # Thin lines at round yield values, over the fill, covering
    # the whole axis range and not only the data range
    ax.grid(False, axis='y')
    for round_yield in range(int(np.ceil(df.DividendYield.min() * 100 - .5)),
                             int(np.floor(df.DividendYield.max() * 100 + .5)) + 1):
        ax.axhline(round_yield, color='white', alpha=.18, lw=.8, zorder=3)
    yield_low = df.DividendYield.min() * 100
    yield_high = df.DividendYield.max() * 100
    yield_ticks, yield_step = nice_ticks(
        yield_low - .15 * (yield_high - yield_low),
        yield_high + .08 * (yield_high - yield_low))
    ax.set_ylim(yield_low - .15 * (yield_high - yield_low),
                yield_high + .08 * (yield_high - yield_low))
    ax.set_yticks(yield_ticks)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda value, pos: f"{value:g}%"))
    finish_axis(ax, yield_ticks, yield_step, current_yield * 100)
    ax.set_xticklabels(x_labels, fontsize=24)
    endpoint(ax, current_yield * 100, f"{current_yield:.1%}")
    return fig


def scatter_card(ticker: str, period: str = '25y', name: str = '',
                 currency_symbol: str = '$', snapshot: dict = None,
                 horizon: int = 5):
    """Yield at a moment against subsequent forward returns.

    One dot per month-end on a reversed log yield axis, cheap on
    the left as in the template bar, which shares the axis above
    the panel. The shaded band is the proportional near-today
    band behind the median forward returns below; no trend line,
    the cloud and the table carry the relationship.
    """
    snap = _snapshot(ticker, period, name, snapshot)
    monthly = snap['monthly']
    sub = monthly.dropna(subset=[f'fwd{horizon}'])
    current, median_yield = snap['yield'], snap['median_yield']
    deciles = snap['quantiles'].values
    left, panel_left, panel_width = theme.LEFT, .145, theme.PANEL_WIDTH
    label = '#ccd4de'  # brighter than the shared gray, for phone reading

    fig = theme.new_card()
    components.draw_header(fig, snap)
    components.draw_metrics(fig, snap, currency_symbol)
    components.draw_panel_title(
        fig, f'Dividend yield vs subsequent {horizon}Y returns', .816, fontsize=22)

    # Full yield range so no dot is cut off by the axis limits
    xlo = min(monthly['yield'].min(), current, deciles[0])
    xhi = max(monthly['yield'].max(), current, deciles[-1])
    pad = 0.03 * (np.log(xhi) - np.log(xlo))
    xlo, xhi = xlo * np.exp(-pad), xhi * np.exp(pad)

    def frac(value):
        # Position on the reversed axis: highest yield at 0
        return 1 - (np.log(value) - np.log(xlo)) / (np.log(xhi) - np.log(xlo))

    edges = np.array([frac(deciles[10 - i]) if 0 < i < 10 else float(i > 0)
                      for i in range(11)])
    components.draw_percentile_bar(fig, snap, panel_left, panel_width, .739,
                                   edges, frac(current), theme.PALETTE[::-1])

    ax = fig.add_axes([panel_left, .215, panel_width, .475])
    ax.set_facecolor(theme.BACKGROUND)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.tick_params(colors=label, labelsize=17, length=0)
    ax.grid(True, color=theme.GRID_COLOR, lw=0.8, alpha=0.9)
    ax.set_axisbelow(True)
    ax.axhline(0, color=theme.FONT_COLOR, lw=1.4, alpha=0.85, zorder=2)
    # Shaded area is the proportional near-today band itself,
    # white current line, dotted median line
    band_lo, band_hi = snap['near_band']
    ax.axvspan(band_lo, band_hi, color=theme.FONT_COLOR, alpha=0.16,
               zorder=1, linewidth=0)
    ax.axvline(current, color=theme.FONT_COLOR, lw=3, alpha=0.85, zorder=2)
    ax.axvline(median_yield, color=theme.FONT_COLOR, lw=2,
               linestyle=(0, (1.2, 1.8)), zorder=4)
    # Semi-transparent circles: dense eras brighten by stacking
    # instead of clumping into one opaque blob
    ax.scatter(sub['yield'], sub[f'fwd{horizon}'], s=50, marker='o',
               color='#f4f7fb', alpha=0.65, linewidths=0, zorder=3)
    returns = sub[f'fwd{horizon}']
    y_pad = 0.04 * (returns.max() - returns.min())
    ax.set_xscale('log')
    ax.set_xlim(xhi, xlo)
    ax.set_ylim(min(returns.min() - y_pad, -0.01), returns.max() + y_pad)
    # Consistent yield grid: one clean step across the whole
    # axis, sized to the range so labels never collide
    step = next(st for st in (0.0025, 0.005, 0.01, 0.02, 0.025, 0.05)
                if (xhi - xlo) / st <= 8)
    tick_vals = [step * k for k in range(1, int(0.20 / step) + 1)
                 if xlo * 1.03 < step * k < xhi / 1.03]
    ax.xaxis.set_major_locator(FixedLocator(tick_vals))
    ax.xaxis.set_minor_formatter(NullFormatter())
    ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.1%}"))
    # Clean integer y steps only: a 2.5pt locator rounded to
    # integers reads as an uneven axis
    lo, hi = ax.get_ylim()
    ystep = next(st for st in (0.02, 0.04, 0.05, 0.10, 0.20)
                 if (hi - lo) / st <= 6)
    yticks = [ystep * k for k in range(math.ceil(lo / ystep),
                                       math.floor(hi / ystep) + 1)]
    ax.yaxis.set_major_locator(FixedLocator(yticks))
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
    ax.set_xlabel('Dividend yield', color=label, fontsize=18)
    ax.set_ylabel('Annualized total return', color=label, fontsize=18, labelpad=10)

    # Median forward returns near today's yield against the
    # historical median, coloured by the gap: blue above, red
    # below, white within half a point
    fig.text(left, .15, 'Median forward returns', color=theme.FONT_COLOR,
             fontsize=20, fontweight='bold')
    columns = [.30, .47, .64, .81]
    for i, h in enumerate(FORWARD_HORIZONS):
        fig.text(columns[i], .115, f'{h}Y CAGR', color=label, fontsize=17)
    for row, (row_label, y) in enumerate([("Near today's yield", .075),
                                          ('Historical median', .035)]):
        fig.text(left, y, row_label, color=label, fontsize=18, va='baseline')
        for i, h in enumerate(FORWARD_HORIZONS):
            values = snap['forward'][h]
            if row == 0:
                value = values['near']
                color = ('#7fb0e0' if value > values['historical'] + 0.005 else
                         theme.RED_TINT if value < values['historical'] - 0.005
                         else theme.FONT_COLOR)
            else:
                value, color = values['historical'], theme.FONT_COLOR
            fig.text(columns[i], y, f'{value:+.1%}', color=color,
                     fontsize=28, fontweight='bold', va='baseline')
    return fig

"""Shared card components, drawn from a stock snapshot.

Header, metrics row and percentile bar exist exactly once. Cards
differ only in geometry: the bot template bar spans the card on a
log price scale, the scatterplot bar spans the panel on a log
yield scale. Both call draw_percentile_bar with their own edges.
"""
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import FancyBboxPatch, Polygon

from dividend_chart import theme
from dividend_chart.stats import ordinal


def price_fmt(snap: dict, value: float, currency_symbol: str = '$') -> str:
    """Prices are integers, one decimal only for stocks under 20."""
    return (f"{currency_symbol}{value:.1f}" if snap['price'] < 20
            else f"{currency_symbol}{value:.0f}")


def draw_header(fig, snap: dict) -> None:
    """Company name and ticker, handle on the same baseline."""
    handle = fig.text(theme.RIGHT, theme.HEADER_BASELINE, '@DividendChart',
                      color=theme.LABEL_COLOR, fontsize=21,
                      va='baseline', ha='right')
    fig.canvas.draw()
    handle_left = (handle.get_window_extent().x0
                   / fig.get_figwidth() / fig.dpi)
    # Shrink long titles until a clear gap remains before the handle
    fontsize = 43 if len(snap['name']) + len(snap['ticker']) <= 20 else 34
    title = fig.text(theme.LEFT, theme.HEADER_BASELINE,
                     f"{snap['name']} · ${snap['ticker']}",
                     color=theme.FONT_COLOR, fontsize=fontsize,
                     fontweight='bold', va='baseline')
    while fontsize > 20:
        fig.canvas.draw()
        title_right = (title.get_window_extent().x1
                       / fig.get_figwidth() / fig.dpi)
        if title_right <= handle_left - .005:
            break
        fontsize -= 1
        title.set_fontsize(fontsize)
    fig.add_artist(plt.Line2D([theme.LEFT, theme.RIGHT],
                              [theme.HEADER_LINE_Y, theme.HEADER_LINE_Y],
                              transform=fig.transFigure,
                              color=theme.HEADER_LINE_COLOR, lw=1.2))


def draw_metrics(fig, snap: dict, currency_symbol: str = '$') -> None:
    """One row of five metrics, label above value.

    Payout is dropped when inconsistent, the other four respread.
    The percentile sits in a pill beside the yield, coloured by
    its zone on the bar: blue when cheap, red when expensive.
    """
    stats = [
        ('Price', price_fmt(snap, snap['price'], currency_symbol)),
        ('Yield & Percentile', f"{snap['yield']:.1%}", ordinal(snap['percentile'])),
        ('Annual Div', f"{currency_symbol}{snap['yearly_dividend']:.2f}"),
        ('Div 5Y CAGR',
         f"{snap['div_cagr_5y']:+.1%}" if not np.isnan(snap['div_cagr_5y']) else 'n/a'),
    ]
    if snap['payout'] is not None:
        stats += [('Payout (adj.)', f"{snap['payout']:.0%}")]
    # Yield/percentile label is wide, so columns get hand-set
    # positions instead of an equal pitch
    positions = ([.064, .210, .468, .651, theme.RIGHT]
                 if snap['payout'] is not None else [.064, .34, .62, theme.RIGHT])
    for i, stat in enumerate(stats):
        label, value = stat[0], stat[1]
        x = positions[i]
        ha = 'right' if i == len(stats) - 1 else 'left'
        fig.text(x, .894, label, color=theme.METRIC_LABEL_COLOR,
                 fontsize=17, va='top', ha=ha)
        text = fig.text(x, .842, value, color=theme.FONT_COLOR, fontsize=31,
                        fontweight='bold', va='baseline', ha=ha)
        if len(stat) > 2:
            fig.canvas.draw()
            width = text.get_window_extent().width / fig.get_figwidth() / fig.dpi
            zone = theme.PALETTE[9 - min(9, snap['percentile'] // 10)]
            # Middle zones are near white: dark text there, white
            # text on the saturated blue and red ends
            r, g, b = (int(zone[i:i + 2], 16) / 255 for i in (1, 3, 5))
            luminance = .2126 * r + .7152 * g + .0722 * b
            pill_text = theme.BACKGROUND if luminance > .62 else 'white'
            fig.text(x + width + .024, .849, stat[2], color=pill_text,
                     fontsize=19, fontweight='bold', va='baseline', ha='left',
                     bbox=dict(boxstyle='round,pad=0.45,rounding_size=0.9',
                               facecolor=zone, edgecolor='none'))


def draw_percentile_bar(fig, snap: dict, left: float, width: float, y: float,
                        edges: np.ndarray, current_frac: float,
                        palette: list) -> None:
    """Decile bar with marker, end ticks and one-line yield labels.

    edges are the eleven segment boundaries as fractions of the
    bar width, cheapest first; current_frac is today's position
    on the same scale. Geometry is the caller's: log price for
    the template, log yield for the scatterplot.
    """
    quantiles = snap['quantiles']
    ax_bar = fig.add_axes([left, y, width, .024])
    ax_bar.axis('off')
    ax_bar.set_xlim(0, 1)
    ax_bar.set_ylim(0, 1)
    for i in range(10):
        ax_bar.axvspan(edges[i], edges[i + 1], color=palette[i], lw=0)
    # Current position: white rounded rectangle with a thin gray
    # outline, triangle floating above it with a gap. Drawn in
    # figure coordinates so the corners round properly
    marker_x = left + current_frac * width
    fig.add_artist(FancyBboxPatch(
        (marker_x - .006, y - .003), .012, .030,
        boxstyle='round,pad=0,rounding_size=0.005',
        facecolor=theme.FONT_COLOR, edgecolor=theme.MARKER_EDGE, lw=1.0,
        clip_on=False, zorder=4, transform=fig.transFigure))
    fig.add_artist(Polygon(
        [(marker_x - .008, y + .046), (marker_x + .008, y + .046),
         (marker_x, y + .032)],
        closed=True, facecolor=theme.FONT_COLOR,
        edgecolor=theme.MARKER_EDGE, lw=.8,
        clip_on=False, zorder=5, transform=fig.transFigure))
    # Small ticks under the bar at the highest, median and lowest
    # yield, end ticks shifted in so they stay within the bar
    inset = .002
    for tick_x, tick_color in ((edges[0] + inset, theme.BLUE_TINT),
                               (edges[5], theme.FONT_COLOR),
                               (edges[10] - inset, theme.RED_TINT)):
        ax_bar.plot([tick_x, tick_x], [-.36, -.16], color=tick_color, lw=2.4,
                    clip_on=False, transform=ax_bar.get_xaxis_transform())
    # Bar labels on one line: Highest x%, Median Yield y%, Lowest z%.
    # Slide the median label only as far as needed to clear Highest
    label_y = y - .018
    probe = fig.text(0, 0, f"Highest {quantiles.iloc[-1]:.1%}",
                     fontsize=19, alpha=0)
    fig.canvas.draw()
    highest_end = left + probe.get_window_extent().width / fig.get_figwidth() / fig.dpi
    probe.set_text(f"Median Yield {snap['median_yield']:.1%}")
    probe.set_fontweight('bold')
    fig.canvas.draw()
    median_half = probe.get_window_extent().width / fig.get_figwidth() / fig.dpi / 2
    probe.remove()
    median_x = max(left + edges[5] * width, highest_end + median_half + .015)
    median_x = min(median_x, left + width - median_half)
    fig.text(left, label_y, f"Highest {quantiles.iloc[-1]:.1%}",
             color=theme.BLUE_TINT, fontsize=19, va='top')
    fig.text(median_x, label_y, f"Median Yield {snap['median_yield']:.1%}",
             color=theme.FONT_COLOR, fontsize=19, fontweight='bold',
             va='top', ha='center')
    fig.text(left + width, label_y, f"Lowest {quantiles.iloc[0]:.1%}",
             color=theme.RED_TINT, fontsize=19, va='top', ha='right')


def draw_panel_title(fig, text: str, y: float, fontsize: int = 26) -> None:
    fig.text(theme.LEFT, y, text, color=theme.FONT_COLOR,
             fontsize=fontsize, fontweight='bold', va='top')

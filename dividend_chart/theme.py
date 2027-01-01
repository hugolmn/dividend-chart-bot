"""Visual theme shared by every Dividend Chart card.

One palette, one set of margins and label colours, so the bot
template, the scatterplot card and any future card cannot drift
apart. The Streamlit app keeps its own interactive styling but
imports the palette from here through dividend_chart.data.
"""
import glob
import os

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager

# Yield percentile bands, expensive (red) to cheap (blue).
# This is the seaborn "vlag_r" palette, inlined to drop the dependency.
PALETTE = [
    "#b95b5a", "#c87e7b", "#d7a09d", "#e6c5c3", "#f7eae8",
    "#efeef1", "#cad0dd", "#a3b4cd", "#7e9ac2", "#5782bc",
]

BACKGROUND = '#111318'
FONT_COLOR = '#fafafa'
LABEL_COLOR = '#9aa0a6'
METRIC_LABEL_COLOR = '#a7b0c2'
BLUE_TINT = '#8fb6dd'
RED_TINT = '#e08a8a'
GRID_COLOR = '#3a4353'
HEADER_LINE_COLOR = '#4b5568'
MARKER_EDGE = '#6b7280'

# Card geometry, in figure fractions. Every card is portrait
# 1080x1350 with the same outer margins.
LEFT, RIGHT = .064, .936
PANEL_WIDTH = .775
HEADER_BASELINE = .928
HEADER_LINE_Y = .912


def new_card():
    """Blank portrait card with the shared background and font."""
    # Lato is installed in the docker image, register it when running locally
    for font_file in glob.glob(os.path.expanduser('~/.local/share/fonts/lato/*.ttf')):
        font_manager.fontManager.addfont(font_file)
    plt.rcParams['font.family'] = 'Lato'
    fig = plt.figure(figsize=(10.8, 13.5), dpi=100)
    fig.patch.set_facecolor(BACKGROUND)
    return fig

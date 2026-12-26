"""Matplotlib 描画の共通部品。

配色は theme.json にまとめてあり、UI デザイン確定後はそこだけ差し替える。
グラフ内の文字は、日本語フォントのない環境で文字化けしないよう英語表記にしている。
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

THEME = json.loads((Path(__file__).parent / "theme.json").read_text(encoding="utf-8"))
_RC = {"font.family": "DejaVu Sans", "font.size": 8.5, "axes.titlesize": 9.5, "axes.unicode_minus": True}


def _number(options, key, default, low, high):
    try:
        return min(max(float(options.get(key, default)), low), high)
    except (TypeError, ValueError):
        return default


def new_figure(options):
    width = _number(options, "plot_width", 820, 300, 2400)
    height = _number(options, "plot_height", 440, 200, 1600)
    scale = _number(options, "plot_scale", 2, 1, 3)
    matplotlib.rcParams.update(_RC)
    fig = Figure(figsize=(width / 100, height / 100), dpi=100 * scale, facecolor=THEME["surface"])
    FigureCanvasAgg(fig)
    return fig


def style_axes(ax, title, grid="y"):
    ax.set_facecolor("none")
    ax.set_title(title, loc="left", color=THEME["text"], pad=8)
    ax.tick_params(colors=THEME["text_muted"], length=0, pad=5)
    ax.xaxis.label.set_color(THEME["text_muted"])
    ax.yaxis.label.set_color(THEME["text_muted"])
    for name, spine in ax.spines.items():
        spine.set_visible(name == "bottom")
        spine.set_color(THEME["axis"])
    ax.set_axisbelow(True)
    if grid:
        ax.grid(axis=grid, color=THEME["grid"], linewidth=0.8)


def save(fig, path, options):
    """読み手が書きかけの画像を開かないよう、別名で書いてから置き換える。"""
    tmp = f"{path}.part"
    fig.savefig(tmp, format="png", transparent=options.get("theme") == "transparent",
                facecolor="none" if options.get("theme") == "transparent" else THEME["surface"])
    os.replace(tmp, path)

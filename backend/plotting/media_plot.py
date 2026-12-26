from __future__ import annotations

import numpy as np

from plotting.loudness_plot import envelope
from plotting.style import THEME, new_figure, save, style_axes


def render(ctx, x, rate):
    fig = new_figure(ctx.options)
    names = ["Left", "Right"] if x.shape[1] == 2 else ["Mono"]
    grid = fig.add_gridspec(len(names), 1, left=0.085, right=0.965, top=0.92, bottom=0.11, hspace=0.45)
    limit = max(1.0, float(np.abs(x).max())) * 1.05
    for i, name in enumerate(names):
        ctx.check()
        ax = fig.add_subplot(grid[i])
        style_axes(ax, f"Waveform – {name}")
        centers, low, high = envelope(x[:, i:i + 1])
        ax.fill_between(centers / rate, low, high, color=THEME["series"][0], linewidth=0.4)
        ax.set_xlim(0, max(x.shape[0] / rate, 0.1))
        ax.set_ylim(-limit, limit)
        ax.set_yticks([-1, 0, 1], ["-1", "0", "+1"])
        if i == len(names) - 1:
            ax.set_xlabel("Time (s)")
        else:
            ax.tick_params(labelbottom=False)
    save(fig, ctx.plot_path, ctx.options)

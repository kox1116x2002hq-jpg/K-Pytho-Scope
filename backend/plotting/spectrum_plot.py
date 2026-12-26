from __future__ import annotations

import numpy as np

from plotting.style import THEME, new_figure, save, style_axes

RANGE_DB = 60.0
BAND_NAMES = {"sub": "Sub", "bass": "Bass", "low_mid": "Low mid", "mid": "Mid", "high_mid": "High mid", "high": "High"}


def _hz(value):
    return f"{value / 1000:.1f} kHz" if value >= 1000 else f"{value:.0f} Hz"


def render(ctx, centers, levels, metrics, bands):
    fig = new_figure(ctx.options)
    grid = fig.add_gridspec(2, 1, height_ratios=[2.3, 1], left=0.085, right=0.965, top=0.92, bottom=0.09, hspace=0.5)
    blue, orange = THEME["series"][:2]

    top = fig.add_subplot(grid[0])
    style_axes(top, "Average spectrum (1/24 octave, dB relative to peak)")
    top.set_xscale("log")
    top.set_xlim(20, 20000)
    top.set_ylim(-RANGE_DB, 9)
    top.set_yticks(range(-60, 1, 12))
    ticks = [20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000]
    top.set_xticks(ticks, ["20", "50", "100", "200", "500", "1k", "2k", "5k", "10k", "20k"])
    top.minorticks_off()
    top.set_xlabel("Frequency (Hz)")
    for _, low, _ in bands[1:]:
        top.axvline(low, color=THEME["grid"], linewidth=0.8)
    if not metrics["is_silent"]:
        relative = levels - levels.max()
        shown = np.maximum(relative, -RANGE_DB)
        top.fill_between(centers, shown, -RANGE_DB, color=blue, alpha=0.18, linewidth=0)
        top.plot(centers, shown, color=blue, linewidth=1.5)
        for peak in metrics["resonances"]:
            at = float(np.interp(peak["frequency_hz"], centers, relative))
            top.plot([peak["frequency_hz"]], [at], "o", color=orange, markersize=6,
                     markeredgecolor=THEME["surface"], markeredgewidth=1.5)
        # 近いピークどうしで文字が重ならないよう、一番強いものだけに値を付ける
        if metrics["resonances"]:
            peak = metrics["resonances"][0]
            frequency = peak["frequency_hz"]
            at = float(np.interp(frequency, centers, relative))
            right_side = frequency < 5000
            top.annotate(f"{_hz(frequency)}  {peak['excess_db']:+.1f} dB", (frequency, at),
                         xytext=(8 if right_side else -8, 4), textcoords="offset points",
                         ha="left" if right_side else "right", color=THEME["text"], fontsize=8)
    ctx.check()

    bars = fig.add_subplot(grid[1])
    style_axes(bars, "Energy by band (%)", grid=None)
    values = [metrics[f"{name}_percent"] for name, _, _ in bands]
    for i, value in enumerate(values):
        if value is not None:
            bars.bar(i, value, width=0.62, color=blue)
            bars.text(i, value + 2, f"{value:.0f}" if value >= 1 or value == 0 else "<1", ha="center", va="bottom", color=THEME["text"],
                      fontsize=8.5)
    bars.set_ylim(0, max([v for v in values if v is not None] + [40]) * 1.25)
    bars.set_yticks([])
    bars.set_xlim(-0.6, len(bands) - 0.4)
    bars.set_xticks(range(len(bands)), [BAND_NAMES[name] for name, _, _ in bands])

    save(fig, ctx.plot_path, ctx.options)

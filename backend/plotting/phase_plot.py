from __future__ import annotations

import numpy as np
from matplotlib.colors import LinearSegmentedColormap

from plotting.style import THEME, new_figure, save, style_axes


def _goniometer(ax, x, bins):
    # サンプル数は形を見るのに十分な量まで間引く
    pts = x[::max(1, x.shape[0] // 2_000_000)].astype(np.float32)
    horizontal = (pts[:, 1] - pts[:, 0]) / np.sqrt(2)
    vertical = (pts[:, 0] + pts[:, 1]) / np.sqrt(2)
    radius = float(np.percentile(np.maximum(np.abs(horizontal), np.abs(vertical)), 99.8)) * 1.1
    radius = max(radius, 1e-5)
    hist, _, _ = np.histogram2d(vertical, horizontal, bins=bins, range=[[-radius, radius]] * 2)
    density = np.log1p(hist)
    cmap = LinearSegmentedColormap.from_list("density", THEME["sequential"])
    density = np.ma.masked_equal(density, 0)
    guide = dict(color=THEME["grid"], linewidth=0.8, zorder=0)
    ax.plot([-1, 1], [-1, 1], **guide)
    ax.plot([-1, 1], [1, -1], **guide)
    ax.axhline(0, **guide)
    ax.axvline(0, **guide)
    ax.imshow(density, origin="lower", extent=[-1, 1, -1, 1], cmap=cmap, vmin=0, interpolation="nearest")
    label = dict(color=THEME["text_muted"], ha="center", va="center", fontsize=9)
    for text, px, py in (("L", -1.08, 1.08), ("R", 1.08, 1.08), ("Mono", 0, 1.08), ("Side", 1.17, 0)):
        ax.text(px, py, text, **label)
    ax.set_xlim(-1.25, 1.25)
    ax.set_ylim(-1.05, 1.18)
    ax.set_aspect("equal")
    ax.set_xticks([])
    ax.set_yticks([])


def render(ctx, x, rate, times, corr_series, metrics, bins):
    fig = new_figure(ctx.options)
    # 画面の縦横比が変わっても、右側の軸ラベルがゴニオメーターに重ならないよう列を分ける
    left = fig.add_gridspec(1, 1, left=0.015, right=0.40, top=0.92, bottom=0.04)
    right = fig.add_gridspec(2, 1, height_ratios=[1.35, 1], left=0.56, right=0.965, top=0.92, bottom=0.11, hspace=0.62)

    gonio = fig.add_subplot(left[0])
    style_axes(gonio, "Goniometer", grid=None)
    gonio.spines["bottom"].set_visible(False)
    if not metrics["is_silent"]:
        _goniometer(gonio, x, bins)
    else:
        gonio.set_xticks([])
        gonio.set_yticks([])
    ctx.check()

    blue = THEME["series"][0]
    over_time = fig.add_subplot(right[0])
    style_axes(over_time, "Phase correlation over time")
    over_time.axhspan(-1.1, 0, color=THEME["critical"], alpha=0.10, linewidth=0)
    over_time.axhline(0, color=THEME["axis"], linewidth=1)
    if np.isfinite(corr_series).sum() == 1:
        over_time.plot(times, corr_series, "o", color=blue, markersize=6)
    else:
        over_time.plot(times, corr_series, color=blue, linewidth=1.5, solid_capstyle="round")
    over_time.set_ylim(-1.1, 1.1)
    over_time.set_yticks([-1, 0, 1], ["-1", "0", "+1"])
    over_time.set_xlim(0, max(metrics["duration_sec"], 0.1))
    over_time.set_xlabel("Time (s)")
    over_time.text(0.995, 0.04, "out of phase", transform=over_time.transAxes, ha="right", va="bottom",
                   color=THEME["text_muted"], fontsize=8)

    bars = fig.add_subplot(right[1])
    style_axes(bars, "Correlation by band", grid="x")
    low = metrics["low_band_cutoff_hz"]
    rows = [(f"Low (<{low:.0f} Hz)", metrics["correlation_low_band"]),
            ("Mid", metrics["correlation_mid_band"]),
            ("High (>4 kHz)", metrics["correlation_high_band"])]
    for i, (_, value) in enumerate(rows):
        if value is None:
            bars.text(0.03, i, "no signal", va="center", color=THEME["text_muted"], fontsize=8)
            continue
        bars.barh(i, value, height=0.42, color=blue)
        bars.text(value + (0.04 if value >= 0 else -0.04), i, f"{value:+.2f}", va="center",
                  ha="left" if value >= 0 else "right", color=THEME["text"], fontsize=8.5)
    bars.axvline(0, color=THEME["axis"], linewidth=1)
    bars.set_xlim(-1.55, 1.55)
    bars.set_xticks([-1, 0, 1], ["-1", "0", "+1"])
    bars.set_yticks(range(3), [name for name, _ in rows])
    bars.set_ylim(2.6, -0.6)
    bars.spines["bottom"].set_visible(False)

    save(fig, ctx.plot_path, ctx.options)

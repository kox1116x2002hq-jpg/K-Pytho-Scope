from __future__ import annotations

import numpy as np

from plotting.style import THEME, new_figure, save, style_axes

FLOOR_LUFS = -60.0


def envelope(x, columns=1200):
    """波形を描画幅に合わせて最小・最大の帯にまとめる。"""
    size = max(1, int(np.ceil(x.shape[0] / columns)))
    starts = np.arange(0, x.shape[0], size)
    low = np.minimum.reduceat(x.min(axis=1), starts)
    high = np.maximum.reduceat(x.max(axis=1), starts)
    return starts + size / 2, low, high


def render(ctx, x, rate, step_sec, momentary, short_term, metrics):
    fig = new_figure(ctx.options)
    grid = fig.add_gridspec(2, 1, height_ratios=[1.7, 1], left=0.085, right=0.965, top=0.86, bottom=0.11,
                            hspace=0.55)
    m_color, s_color = THEME["series"][:2]
    duration = max(metrics["duration_sec"], 0.1)

    top = fig.add_subplot(grid[0])
    style_axes(top, "Loudness over time (LUFS)")
    # 各点は測定窓の終わりの時刻に置く（メーターの読みと同じ見え方）
    for series, steps, color, width, name in ((momentary, 4, m_color, 1.1, "Momentary (400 ms)"),
                                              (short_term, 30, s_color, 2.0, "Short-term (3 s)")):
        if series.size:
            times = (np.arange(series.size) + steps) * step_sec
            shown = np.where(series < FLOOR_LUFS, np.nan, series)
            marker = "o" if series.size == 1 else None
            top.plot(times, shown, color=color, linewidth=width, label=name, marker=marker)
    integrated = metrics["integrated_lufs"]
    if integrated is not None:
        top.axhline(integrated, color=THEME["text"], linewidth=1, linestyle=(0, (4, 3)),
                    label=f"Integrated {integrated:.1f} LUFS")
    values = np.concatenate([momentary, short_term, [integrated if integrated is not None else -23.0]])
    values = values[values > FLOOR_LUFS]
    if values.size:
        low, high = np.percentile(values, 2), values.max()
        top.set_ylim(max(min(low - 3, high - 12), FLOOR_LUFS), high + 3)
    top.set_xlim(0, duration)
    if top.get_legend_handles_labels()[0]:
        # 幅が狭くても題名と重ならないよう、凡例は題名の下の行に置く
        top.set_title("")
        top.set_title("Loudness over time (LUFS)", loc="left", color=THEME["text"], pad=24)
        top.legend(loc="lower left", bbox_to_anchor=(0.0, 1.0), ncols=3, frameon=False,
                   labelcolor=THEME["text_muted"], fontsize=8, borderaxespad=0.1, borderpad=0.2,
                   handlelength=1.6, columnspacing=1.4)
    ctx.check()

    wave = fig.add_subplot(grid[1])
    style_axes(wave, "Waveform")
    centers, low, high = envelope(x)
    wave.fill_between(centers / rate, low, high, color=m_color, linewidth=0.4)
    limit = max(1.0, float(np.abs(x).max())) * 1.12
    wave.set_ylim(-limit, limit)
    wave.set_yticks([-1, 0, 1], ["-1", "0", "+1"])
    wave.set_xlim(0, duration)
    wave.set_xlabel("Time (s)")
    peak = metrics["true_peak_dbtp"]
    if peak is not None:
        at = metrics["true_peak_time_sec"]
        wave.axvline(at, color=THEME["text"], linewidth=1, linestyle=(0, (2, 2)))
        right_side = at < duration * 0.75
        wave.annotate(f"True peak {peak:+.1f} dBTP", (at, 1.0), xycoords=("data", "axes fraction"),
                      xytext=(5 if right_side else -5, 4), textcoords="offset points",
                      ha="left" if right_side else "right", va="bottom",
                      color=THEME["text"], fontsize=8)
        if at < duration * 0.12:
            wave.set_title("")
            wave.set_title("Waveform", loc="left", color=THEME["text"], pad=20)

    save(fig, ctx.plot_path, ctx.options)

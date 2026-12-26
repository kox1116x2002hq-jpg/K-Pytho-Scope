from __future__ import annotations

import numpy as np
from matplotlib.colors import LinearSegmentedColormap

from plotting.style import THEME, new_figure, save, style_axes


def render(ctx, mel_db, mel_hz, frame_sec, chroma, notes, tempo_curve, metrics):
    fig = new_figure(ctx.options)
    grid = fig.add_gridspec(2, 1, height_ratios=[1.6, 1], left=0.085, right=0.965, top=0.92, bottom=0.11, hspace=0.6)
    lower = grid[1].subgridspec(1, 2, wspace=0.2)
    blue, orange = THEME["series"][:2]

    top = fig.add_subplot(grid[0])
    style_axes(top, "Mel spectrogram (dB relative to peak)", grid=None)
    # 長い音声は、描画幅に合わせて最大値でまとめる
    step = max(1, int(np.ceil(mel_db.shape[0] / 1500)))
    image = np.maximum.reduceat(mel_db, np.arange(0, mel_db.shape[0], step), axis=0).T
    cmap = LinearSegmentedColormap.from_list("level", THEME["sequential"])
    top.imshow(image, origin="lower", aspect="auto", cmap=cmap, vmin=-80, vmax=0, interpolation="nearest",
               extent=[0, max(mel_db.shape[0] * frame_sec, 0.1), 0, len(mel_hz)])
    ticks = [100, 500, 1000, 2000, 5000, 10000]
    top.set_yticks(np.interp(ticks, mel_hz, np.arange(len(mel_hz)) + 0.5), ["100", "500", "1k", "2k", "5k", "10k"])
    top.set_ylabel("Hz")
    top.set_xlabel("Time (s)")
    ctx.check()

    pitch = fig.add_subplot(lower[0])
    key = metrics["key"]
    style_axes(pitch, f"Pitch classes   key: {key}" if key else "Pitch classes", grid=None)
    tonic = key.split(" ")[0] if key else None
    for i, value in enumerate(chroma):
        pitch.bar(i, value, width=0.66, color=orange if notes[i] == tonic else blue)
    pitch.set_ylim(0, 1.08)
    pitch.set_yticks([])
    pitch.set_xticks(range(12), notes)

    tempo = fig.add_subplot(lower[1])
    bpm = metrics["tempo_bpm"]
    style_axes(tempo, f"Tempo strength   {bpm:.1f} BPM" if bpm else "Tempo strength")
    tempo.set_xscale("log")
    tempo.set_xlim(40, 240)
    tempo.set_xticks([40, 60, 90, 120, 180, 240], ["40", "60", "90", "120", "180", "240"])
    tempo.minorticks_off()
    tempo.set_ylim(0, 1)
    tempo.set_yticks([0, 0.5, 1], ["0", "0.5", "1"])
    tempo.set_xlabel("BPM")
    if bpm:
        tempo.plot(*tempo_curve, color=blue, linewidth=1.5)
        tempo.axvline(bpm, color=orange, linewidth=1.5)
    else:
        tempo.text(0.5, 0.5, "not enough beats", transform=tempo.transAxes, ha="center", va="center",
                   color=THEME["text_muted"], fontsize=8)

    save(fig, ctx.plot_path, ctx.options)

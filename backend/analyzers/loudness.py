"""ラウドネス・ダイナミクス解析（ITU-R BS.1770 / EBU Tech 3341・3342）。"""

from __future__ import annotations

import numpy as np
import pyloudnorm
from scipy import signal

from analyzers.common import SILENCE_PEAK, AnalysisResult, db, finite
from plotting import loudness_plot

STEP_SEC = 0.1          # Momentary / Short-term の更新間隔
MOMENTARY_STEPS = 4     # 400 ms
SHORT_TERM_STEPS = 30   # 3 s
CLIP_LEVEL = 0.9999
CLIP_RUN = 3            # 連続して張り付いたサンプル数。これ以上をクリップとみなす
# pyloudnorm の既定フィルターは近似値。こちらは BS.1770 の規格係数と一致する
FILTER_CLASS = "DeMan"


def _step_energies(x, meter, rate, ctx):
    """K 特性をかけた信号の、100 ms ごとの平均パワー（全チャンネル合計）。"""
    step = int(round(rate * STEP_SEC))
    count = x.shape[0] // step
    stages = [(f.b, f.a, np.zeros((max(len(f.a), len(f.b)) - 1, x.shape[1]))) for f in meter._filters.values()]
    energies = np.empty(count)
    steps_per_block = 50
    for first in range(0, count, steps_per_block):
        ctx.check()
        n = min(steps_per_block, count - first)
        block = x[first * step:(first + n) * step].astype(np.float64)
        for i, (b, a, zi) in enumerate(stages):
            block, zi = signal.lfilter(b, a, block, axis=0, zi=zi)
            stages[i] = (b, a, zi)
        energies[first:first + n] = (block.reshape(n, step, -1) ** 2).mean(axis=1).sum(axis=1)
    return energies


def _sliding_lufs(energies, steps):
    if energies.size < steps:
        return np.empty(0)
    # 累積和の引き算は大音量の後の静かな区間で誤差が出るため、直接畳み込む
    mean = np.convolve(energies, np.full(steps, 1.0 / steps), mode="valid")
    return -0.691 + 10.0 * np.log10(np.maximum(mean, 1e-12))


def _loudness_range(short_term):
    gated = short_term[short_term >= -70.0]
    if gated.size < 10:
        return None
    relative = 10.0 * np.log10(np.mean(10 ** (gated / 10))) - 20.0
    gated = gated[gated >= relative]
    low, high = np.percentile(gated, [10, 95])
    return float(high - low)


def _true_peak(x, rate, ctx):
    """オーバーサンプリングしたピーク（線形値）と、その時刻。"""
    factor = 4 if rate < 88200 else 2 if rate < 176400 else 1
    peak, position = 0.0, 0
    block, pad = 1 << 18, 256
    for start in range(0, x.shape[0], block):
        ctx.check()
        a, b = max(start - pad, 0), min(start + block + pad, x.shape[0])
        up = signal.resample_poly(x[a:b].astype(np.float64), factor, 1, axis=0) if factor > 1 else x[a:b]
        # 重ねた部分は端の乱れを避けるためだけのもの。担当区間だけを見る
        own = np.abs(up[(start - a) * factor:(min(start + block, x.shape[0]) - a) * factor]).max(axis=1)
        i = int(own.argmax())
        if own[i] > peak:
            peak, position = float(own[i]), start + i / factor
    # 補間後の値がサンプル値を下回ったときの保険。値と時刻をそろえてサンプル側に切り替える
    samples = np.abs(x).max(axis=1)
    i = int(samples.argmax())
    if samples[i] > peak:
        peak, position = float(samples[i]), i
    return peak, position / rate


def _count_clips(x):
    count = 0
    for ch in range(x.shape[1]):
        hot = np.concatenate(([False], np.abs(x[:, ch]) >= CLIP_LEVEL, [False]))
        edges = np.flatnonzero(hot[1:] != hot[:-1])
        count += int(np.sum((edges[1::2] - edges[0::2]) >= CLIP_RUN))
    return count


def run(audio, ctx):
    x, rate = audio.samples, audio.sample_rate
    peak = float(np.abs(x).max())
    silent = peak < SILENCE_PEAK

    meter = pyloudnorm.Meter(rate, filter_class=FILTER_CLASS)
    energies = _step_energies(x, meter, rate, ctx)
    momentary = _sliding_lufs(energies, MOMENTARY_STEPS)
    short_term = _sliding_lufs(energies, SHORT_TERM_STEPS)

    ctx.check()
    integrated = None
    if not silent and audio.duration >= 0.4:
        integrated = finite(meter.integrated_loudness(x))

    ctx.check()
    true_peak, true_peak_time = _true_peak(x, rate, ctx)
    mean_square = float(np.mean([np.mean(np.square(x[:, ch], dtype=np.float64)) for ch in range(x.shape[1])]))
    true_peak_db = None if silent else db(true_peak)

    def loudest(series):
        return finite(series.max()) if series.size and not silent and series.max() > -100 else None

    metrics = {
        "integrated_lufs": integrated,
        "short_term_max_lufs": loudest(short_term),
        "momentary_max_lufs": loudest(momentary),
        "true_peak_dbtp": true_peak_db,
        "true_peak_time_sec": None if silent else true_peak_time,
        "sample_peak_dbfs": None if silent else db(peak),
        "loudness_range_lu": None if silent else _loudness_range(short_term),
        "crest_factor_db": None if silent else db(peak / np.sqrt(mean_square)),
        "plr_db": true_peak_db - integrated if true_peak_db is not None and integrated is not None else None,
        "clip_count": _count_clips(x),
        "is_silent": silent,
        "duration_sec": audio.duration,
    }

    ctx.check()
    loudness_plot.render(ctx, x, rate, STEP_SEC, momentary, short_term, metrics)

    return AnalysisResult(metrics, [
        ("integrated_lufs", "Integrated", "LUFS", 1),
        ("short_term_max_lufs", "Short-term 最大", "LUFS", 1),
        ("momentary_max_lufs", "Momentary 最大", "LUFS", 1),
        ("true_peak_dbtp", "True Peak", "dBTP", 1),
        ("loudness_range_lu", "ラウドネスレンジ（LRA）", "LU", 1),
        ("crest_factor_db", "クレストファクター", "dB", 1),
        ("plr_db", "PLR（ピーク対ラウドネス比）", "dB", 1),
        ("clip_count", "クリップ箇所", "", 0),
    ])

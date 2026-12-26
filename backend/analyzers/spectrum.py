"""周波数・スペクトラム解析。"""

from __future__ import annotations

import numpy as np
from scipy import ndimage, signal

from analyzers.common import SILENCE_PEAK, AnalysisResult, db
from plotting import spectrum_plot

FRAME_SEC = 0.34            # 低域まで分解できる長さ（48 kHz で 16384 点）
FRAMES_PER_BLOCK = 32
BANDS_PER_OCTAVE = 24
LOWEST_HZ, HIGHEST_HZ = 20.0, 20000.0
# これより小さい瞬間（最大比）は、曲間やフェードとみなして平均から外す
FRAME_GATE_DB = -40.0
# 最大の帯域よりこれだけ小さい帯域は、ピークやディップとして扱わない
LEVEL_FLOOR_DB = -50.0
MAX_RESONANCES = 3

BANDS = [
    ("sub", "超低域（20–60 Hz）", 20, 60),
    ("bass", "低域（60–250 Hz）", 60, 250),
    ("low_mid", "中低域（250–500 Hz）", 250, 500),
    ("mid", "中域（500 Hz–2 kHz）", 500, 2000),
    ("high_mid", "中高域（2–6 kHz）", 2000, 6000),
    ("high", "高域（6–20 kHz）", 6000, 20000),
]


def _frame_powers(x, rate, ctx):
    """フレームごとのパワースペクトル（全チャンネルの平均）を、まとめて少しずつ返す。"""
    size = 1 << int(np.clip(round(np.log2(rate * FRAME_SEC)), 10, 17))
    if x.shape[0] < size:
        x = np.pad(x, ((0, size - x.shape[0]), (0, 0)))
    hop = size // 2
    window = signal.windows.hann(size, sym=False)
    scale = 2.0 / (rate * np.sum(window ** 2))
    count = 1 + (x.shape[0] - size) // hop
    for first in range(0, count, FRAMES_PER_BLOCK):
        ctx.check()
        n = min(FRAMES_PER_BLOCK, count - first)
        block = x[first * hop:first * hop + (n - 1) * hop + size].astype(np.float64)
        power = 0.0
        for ch in range(x.shape[1]):
            frames = np.lib.stride_tricks.sliding_window_view(block[:, ch], size)[::hop]
            frames = frames - frames.mean(axis=1, keepdims=True)
            power = power + np.abs(np.fft.rfft(frames * window, axis=1)) ** 2 * scale
        yield power / x.shape[1]


def _band_power(power, bin_hz, edges):
    """edges で区切った各帯域のパワー。帯域がビンより狭くても、ビンを按分して求める。"""
    cumulative = np.concatenate([np.zeros((power.shape[0], 1)), np.cumsum(power, axis=1)], axis=1) * bin_hz
    position = np.clip(edges / bin_hz + 0.5, 0, power.shape[1])
    index = np.minimum(position.astype(int), power.shape[1] - 1)
    at_edges = cumulative[:, index] + (position - index) * (cumulative[:, index + 1] - cumulative[:, index])
    return np.diff(at_edges, axis=1)


def _to_db(power):
    return 10.0 * np.log10(np.maximum(power, 1e-20))


def _resonances(levels, centers):
    """周囲より飛び出した、幅の狭いピーク。(周波数, 飛び出した量 dB) を強い順に返す。"""
    baseline = ndimage.median_filter(levels, size=BANDS_PER_OCTAVE + 1, mode="nearest")
    excess = levels - baseline
    peaks, info = signal.find_peaks(excess, height=6.0, distance=BANDS_PER_OCTAVE // 6,
                                    width=(None, BANDS_PER_OCTAVE / 3), rel_height=0.5)
    found = [(float(centers[p]), float(h)) for p, h in zip(peaks, info["peak_heights"])
             if 80 <= centers[p] <= 16000 and levels[p] > levels.max() + LEVEL_FLOOR_DB]
    return sorted(found, key=lambda peak: -peak[1])[:MAX_RESONANCES]


def _refine(frequency, power, bin_hz):
    """帯域の中央の周波数を、もとの細かいスペクトルの山の位置に直す。"""
    reach = 2 ** (1 / BANDS_PER_OCTAVE)
    low = max(1, int(frequency / reach / bin_hz))
    high = min(power.size - 2, int(np.ceil(frequency * reach / bin_hz)))
    if high <= low:
        return frequency
    peak = low + int(power[low:high + 1].argmax())
    a, b, c = _to_db(power[peak - 1:peak + 2])
    bend = a - 2 * b + c
    return float((peak + (np.clip(0.5 * (a - c) / bend, -0.5, 0.5) if bend < 0 else 0.0)) * bin_hz)


def _deepest_dip(levels, centers):
    """両側の帯域に比べて大きくへこんだ帯域。(周波数, 深さ dB) か None。"""
    smooth = ndimage.uniform_filter1d(levels, BANDS_PER_OCTAVE // 3, mode="nearest")
    reach = BANDS_PER_OCTAVE
    best = None
    for i in np.flatnonzero((centers >= 100) & (centers <= 8000)):
        if i < reach or i + reach >= smooth.size:
            continue
        depth = min(smooth[i - reach:i].max(), smooth[i + 1:i + reach + 1].max()) - smooth[i]
        shoulders = min(smooth[i - reach:i].max(), smooth[i + 1:i + reach + 1].max())
        if shoulders > levels.max() + LEVEL_FLOOR_DB / 2 and (best is None or depth > best[1]):
            best = (float(centers[i]), float(depth))
    return best


def _cutoff(density_db, centers):
    """高域が急に途切れる周波数。圧縮音源などに見られる。なだらかに下がるだけなら None。"""
    step = BANDS_PER_OCTAVE // 6
    for i in range(density_db.size - step - 1, 0, -1):
        if centers[i] < 8000:
            return None
        if density_db[i] - density_db[i + step] > 25 and density_db[i + step:].max() < density_db[i] - 20:
            while i > 0 and density_db[i - 1] > density_db[i] + 1:
                i -= 1
            return float(centers[i])
    return None


def run(audio, ctx):
    x, rate = audio.samples, audio.sample_rate
    silent = float(np.abs(x).max()) < SILENCE_PEAK

    top = min(HIGHEST_HZ, rate / 2 * 0.98)
    count = int(np.log2(top / LOWEST_HZ) * BANDS_PER_OCTAVE)
    edges = LOWEST_HZ * 2 ** (np.arange(count + 1) / BANDS_PER_OCTAVE)
    centers = np.sqrt(edges[:-1] * edges[1:])
    wide_edges = np.array([min(low, rate / 2) for _, _, low, _ in BANDS] + [min(HIGHEST_HZ, rate / 2)], dtype=float)

    fine, wide, total_power = [], [], 0.0
    for power in _frame_powers(x, rate, ctx):
        bin_hz = rate / 2 / (power.shape[1] - 1)
        total_power = total_power + power.sum(axis=0)
        fine.append(_band_power(power, bin_hz, edges))
        wide.append(_band_power(power, bin_hz, wide_edges))
    fine, wide = np.concatenate(fine), np.concatenate(wide)

    energy = wide.sum(axis=1)
    loud = energy >= max(energy.max() * 10 ** (FRAME_GATE_DB / 10), 1e-20)
    if not loud.any():
        loud[:] = True
    fine, wide = fine[loud], wide[loud].mean(axis=0)

    # 1/24 オクターブごとのパワー。ピンクノイズが平らに見える、音楽向きの表示になる
    average = _to_db(fine.mean(axis=0))
    # 共振は鳴り続けるが、演奏中の音程は入れ替わる。区別するため、静かな側の 25% 点で探す
    steady = np.percentile(_to_db(fine), 25, axis=0)
    resonances = [] if silent else [(_refine(f, total_power, bin_hz), h) for f, h in _resonances(steady, centers)]
    dip = None if silent else _deepest_dip(average, centers)
    density = average - _to_db(np.diff(edges))

    slope = None
    use = (centers >= 100) & (centers <= min(10000, rate * 0.4)) & (average > average.max() + LEVEL_FLOOR_DB)
    if not silent and use.sum() >= BANDS_PER_OCTAVE * 2:
        slope = float(np.polyfit(np.log2(centers[use]), density[use], 1)[0])

    total = wide.sum()
    share = {f"{name}_percent": None if silent or total <= 0 else float(100.0 * wide[i] / total)
             for i, (name, *_) in enumerate(BANDS)}
    dc = float(np.abs(x.mean(axis=0, dtype=np.float64)).max())
    first = resonances[0] if resonances else (None, None)

    metrics = {
        **share,
        "low_end_percent": None if silent or total <= 0 else share["sub_percent"] + share["bass_percent"],
        "slope_db_per_octave": slope,
        "peak_band_hz": None if silent else float(centers[average.argmax()]),
        "resonance_hz": first[0],
        "resonance_db": first[1],
        "resonance_count": len(resonances),
        "resonances": [{"frequency_hz": f, "excess_db": h} for f, h in resonances],
        "dip_hz": dip[0] if dip else None,
        "dip_db": dip[1] if dip else None,
        "cutoff_hz": None if silent or rate < 40000 else _cutoff(density, centers),
        "dc_offset_dbfs": None if silent else db(dc),
        "is_silent": silent,
        "duration_sec": audio.duration,
    }

    ctx.check()
    spectrum_plot.render(ctx, centers, average, metrics, [(name, low, high) for name, _, low, high in BANDS])

    return AnalysisResult(metrics, [
        *((f"{name}_percent", label, "%", 1) for name, label, _, _ in BANDS),
        ("slope_db_per_octave", "全体の傾き", "dB/oct", 1),
        ("resonance_hz", "最も目立つピーク", "Hz", 0),
        ("resonance_db", "ピークの突出量", "dB", 1),
    ])

"""位相・ステレオ解析。"""

from __future__ import annotations

import numpy as np
from scipy import signal

from analyzers.common import SILENCE_PEAK, AnalysisResult, db, finite
from plotting import phase_plot

CORR_WINDOW_SEC = 0.4
GONIO_BINS = 160
# 帯域のエネルギーが全体よりこれだけ低ければ、相関値に意味がないとみなす
BAND_FLOOR_DB = -50.0
MID_HIGH_SPLIT_HZ = 4000.0


class _Sums:
    """L²・R²・LR の累積。相関・バランス・モノラル化損失はすべてここから求まる。"""

    def __init__(self):
        self.ll = self.rr = self.lr = 0.0

    def add(self, block):
        left, right = block[:, 0].astype(np.float64), block[:, 1].astype(np.float64)
        self.ll += float(left @ left)
        self.rr += float(right @ right)
        self.lr += float(left @ right)

    @property
    def energy(self):
        return self.ll + self.rr

    @property
    def correlation(self):
        # 片チャンネルが無音なら相関は定義できない
        if min(self.ll, self.rr) <= self.energy * 1e-9:
            return None
        return float(np.clip(self.lr / np.sqrt(self.ll * self.rr), -1.0, 1.0))

    @property
    def mono_loss_db(self):
        """(L+R)/2 にしたときのエネルギー変化。同相なら 0 dB、無相関なら -3 dB。"""
        if self.energy <= 0:
            return None
        mono = max(self.energy + 2.0 * self.lr, 0.0) / 2.0
        change = db(mono / self.energy, power=True)
        return -120.0 if change is None else max(change, -120.0)


def _band_filters(rate, low_hz):
    nyquist = rate / 2
    bands = [("low", signal.butter(4, low_hz, "lowpass", fs=rate, output="sos"))]
    if MID_HIGH_SPLIT_HZ < nyquist * 0.95:
        bands.append(("mid", signal.butter(4, [low_hz, MID_HIGH_SPLIT_HZ], "bandpass", fs=rate, output="sos")))
        bands.append(("high", signal.butter(4, MID_HIGH_SPLIT_HZ, "highpass", fs=rate, output="sos")))
    else:
        bands.append(("mid", signal.butter(4, low_hz, "highpass", fs=rate, output="sos")))
    return bands


def run(audio, ctx):
    x, rate = audio.samples, audio.sample_rate
    is_mono = audio.channels == 1
    if is_mono:
        x = np.repeat(x, 2, axis=1)

    low_hz = float(ctx.options.get("low_band_cutoff_hz", 150))
    low_hz = float(np.clip(low_hz, 20.0, min(1000.0, rate * 0.2)))
    silent = float(np.abs(x).max()) < SILENCE_PEAK

    total = _Sums()
    bands = {name: _Sums() for name in ("low", "mid", "high")}
    filters = [(name, sos, np.zeros((sos.shape[0], 2, 2))) for name, sos in _band_filters(rate, low_hz)]

    # 1 秒前後のブロックで流し、長いファイルでもメモリを増やさない
    window = max(int(rate * CORR_WINDOW_SEC), 1)
    block_len = window * 3
    window_sums = []
    for start in range(0, x.shape[0], block_len):
        ctx.check()
        block = x[start:start + block_len].astype(np.float64)
        total.add(block)
        for w in range(0, block.shape[0], window):
            part = block[w:w + window]
            if part.shape[0] >= window // 2 or not window_sums:
                s = _Sums()
                s.add(part)
                window_sums.append(((start + w + part.shape[0] / 2) / rate, s))
        for i, (name, sos, zi) in enumerate(filters):
            filtered, zi = signal.sosfilt(sos, block, axis=0, zi=zi)
            filters[i] = (name, sos, zi)
            bands[name].add(filtered)

    # 全体より 50 dB 以上小さい瞬間の相関は揺れるだけなので、時系列と割合から外す
    loudest = max(s.energy for _, s in window_sums)
    times = np.array([t for t, _ in window_sums])
    corr_series = np.array([
        s.correlation if s.correlation is not None and s.energy > loudest * 1e-5 else np.nan
        for _, s in window_sums
    ], dtype=np.float64)
    if silent:
        corr_series[:] = np.nan
    valid = corr_series[np.isfinite(corr_series)]

    def band_correlation(name):
        s = bands[name]
        ratio = db(s.energy / total.energy, power=True) if total.energy > 0 else None
        return s.correlation if not silent and ratio is not None and ratio > BAND_FLOOR_DB else None

    low_corr = band_correlation("low")
    one_sided = not silent and total.correlation is None
    balance = None
    if not silent and not one_sided:
        balance = db(total.ll / total.rr, power=True)

    side = max(total.energy - 2 * total.lr, 0.0)
    mid = max(total.energy + 2 * total.lr, 0.0)

    metrics = {
        "correlation_overall": None if silent else total.correlation,
        "correlation_low_band": low_corr,
        "correlation_mid_band": band_correlation("mid"),
        "correlation_high_band": band_correlation("high"),
        "correlation_min": finite(valid.min()) if valid.size else None,
        "negative_time_percent": finite(100.0 * np.mean(valid < 0)) if valid.size else None,
        "lr_balance_db": balance,
        "side_ratio_percent": None if silent else 100.0 * side / max(side + mid, 1e-30),
        "mono_loss_db": None if silent else total.mono_loss_db,
        "mono_loss_low_band_db": bands["low"].mono_loss_db if low_corr is not None else None,
        "low_band_cutoff_hz": low_hz,
        "is_mono": is_mono,
        "is_silent": silent,
        "is_one_sided": one_sided,
        "duration_sec": audio.duration,
    }

    ctx.check()
    phase_plot.render(ctx, x, rate, times, corr_series, metrics, GONIO_BINS)

    return AnalysisResult(metrics, [
        ("correlation_overall", "相関値（全体）", "", 2),
        ("correlation_low_band", f"相関値（{low_hz:.0f} Hz以下）", "", 2),
        ("correlation_mid_band", "相関値（中域）", "", 2),
        ("correlation_high_band", "相関値（高域）", "", 2),
        ("correlation_min", "相関値の最小", "", 2),
        ("negative_time_percent", "逆相の時間割合", "%", 0),
        ("lr_balance_db", "L/Rバランス（＋でL寄り）", "dB", 1),
        ("side_ratio_percent", "Side成分の割合", "%", 0),
        ("mono_loss_db", "モノラル化での変化", "dB", 1),
    ])

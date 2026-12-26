"""音楽的特徴の解析（メルスペクトログラム、テンポ、オンセット、キー）。

librosa と同じ考え方の計算を NumPy / SciPy で実装している。librosa が必要とする Numba は
Intel Mac 用の配布が終わっており、同梱すると対応機種が減るため使わない。
"""

from __future__ import annotations

import numpy as np
from scipy import ndimage, signal

from analyzers.common import SILENCE_PEAK, AnalysisResult
from plotting import musical_plot

RATE = 22050
N_FFT, HOP, MELS = 2048, 512, 128
CHROMA_FFT = 8192
FRAME_RATE = RATE / HOP
MIN_TEMPO_SEC = 4.0         # これより短いとテンポは決められない
TEMPO_WINDOW_SEC = 8.0
NOTES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
# Krumhansl-Kessler のキープロファイル
MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


def _power_frames(y, size, hop, ctx, transform):
    """中央そろえの STFT パワーに transform をかけたものを、時間方向につなげて返す。"""
    padded = np.pad(y, size // 2)
    window = signal.windows.hann(size, sym=False).astype(np.float32)
    count = 1 + (padded.size - size) // hop
    out = []
    for first in range(0, count, 256):
        ctx.check()
        n = min(256, count - first)
        block = padded[first * hop:first * hop + (n - 1) * hop + size]
        frames = np.lib.stride_tricks.sliding_window_view(block, size)[::hop]
        out.append(transform(np.abs(np.fft.rfft(frames * window, axis=1)) ** 2))
    return np.concatenate(out)


def _hz_to_mel(hz):
    hz = np.asarray(hz, dtype=float)
    return np.where(hz < 1000, hz * 3 / 200, 15 + np.log(np.maximum(hz, 1e-9) / 1000) * 27 / np.log(6.4))


def _mel_to_hz(mel):
    return np.where(mel < 15, mel * 200 / 3, 1000 * np.exp((mel - 15) * np.log(6.4) / 27))


def _mel_filters():
    """Slaney 方式のメルフィルターバンク。"""
    edges = _mel_to_hz(np.linspace(0, _hz_to_mel(RATE / 2), MELS + 2))
    bins = np.fft.rfftfreq(N_FFT, 1 / RATE)
    rising = (bins - edges[:-2, None]) / np.diff(edges)[:-1, None]
    falling = (edges[2:, None] - bins) / np.diff(edges)[1:, None]
    return np.maximum(0, np.minimum(rising, falling)) * (2 / (edges[2:] - edges[:-2]))[:, None], edges[1:-1]


def _tempo(onset):
    """テンポ（BPM）、はっきりさの目安（0〜1）、BPM ごとの強さ。"""
    size = int(TEMPO_WINDOW_SEC * FRAME_RATE)
    padded = np.pad(onset, size // 2, mode="linear_ramp")
    window = signal.windows.hann(size, sym=False)
    total = np.zeros(size)
    frames = np.lib.stride_tricks.sliding_window_view(padded, size)[::4]
    for first in range(0, len(frames), 512):
        # 平均を引いておかないと、拍のないノイズでも一致度が高く出る
        part = frames[first:first + 512]
        part = (part - part.mean(axis=1, keepdims=True)) * window
        spectrum = np.abs(np.fft.rfft(part, 2 * size, axis=1)) ** 2
        correlation = np.fft.irfft(spectrum, axis=1)[:, :size]
        peak = correlation.max(axis=1, keepdims=True)
        total += (correlation / np.where(peak > 0, peak, 1)).sum(axis=0)
    strength = total / len(frames)

    lags = np.arange(1, size)
    bpm = 60 * FRAME_RATE / lags
    usable = (bpm >= 40) & (bpm <= 240)
    # 倍や半分のテンポと取り違えにくいよう、120 BPM 付近をやや優先する
    prior = np.exp(-0.5 * np.log2(bpm / 120) ** 2)
    score = np.where(usable, np.maximum(strength[1:], 0) * prior, -np.inf)
    lag = int(lags[score.argmax()])

    # 数拍先の一致も使って、1 フレーム単位より細かく求める
    refined = float(lag)
    for beats in (1, 2, 4, 8):
        center = int(round(refined * beats))
        reach = max(1, min(beats, 3))
        if center + reach + 1 >= size:
            break
        near = center - reach + int(strength[center - reach:center + reach + 1].argmax())
        a, b, c = strength[near - 1:near + 2]
        bend = a - 2 * b + c
        if b <= 0 or b < 0.05 * strength[lag]:
            break
        refined = (near + (0.5 * (a - c) / bend if bend < 0 else 0.0)) / beats
    return float(60 * FRAME_RATE / refined), float(np.clip(strength[lag], 0, 1)), bpm[usable], strength[1:][usable]


def _onsets(onset):
    """librosa の onset_detect と同じ条件で、音の立ち上がりを数える。"""
    top = onset.max()
    if top <= 0:
        return np.empty(0, int)
    x = (onset - onset.min()) / max(top - onset.min(), 1e-12)
    pre_max, pre_avg, post_avg = int(0.03 * FRAME_RATE), int(0.10 * FRAME_RATE), int(0.10 * FRAME_RATE) + 1
    gap = int(0.03 * FRAME_RATE)
    padded = np.concatenate([np.zeros(pre_avg), x, np.zeros(post_avg)])
    mean = np.lib.stride_tricks.sliding_window_view(padded, pre_avg + post_avg)[:x.size].mean(axis=1)
    highest = np.lib.stride_tricks.sliding_window_view(np.pad(x, (pre_max, 0)), pre_max + 1).max(axis=1)
    found, last = [], -np.inf
    for i in np.flatnonzero((x == highest) & (x >= mean + 0.07)):
        if i > last + gap:
            found.append(i)
            last = i
    return np.array(found, int)


def _chroma_filters(tuning):
    """FFT のビンを 12 の音名へ振り分ける重み（A4 = 440 Hz に tuning 半音を加えた基準）。"""
    hz = np.fft.rfftfreq(CHROMA_FFT, 1 / RATE)
    use = (hz >= 55) & (hz <= 2000)
    pitch = np.zeros_like(hz)
    pitch[use] = 12 * np.log2(hz[use] / 440) + 9 - tuning
    distance = (pitch[None, :] - np.arange(12)[:, None] + 6) % 12 - 6
    width = np.maximum(0.5, 12 * (RATE / CHROMA_FFT) / np.maximum(hz, 55) / np.log(2))
    weights = np.exp(-0.5 * (distance / (width / 2)) ** 2) * use
    return weights / np.maximum(weights.sum(axis=0), 1e-12)


def _estimate_tuning(power):
    """平均スペクトルの山が、平均律から何半音ずれているか（-0.5〜0.5）。"""
    hz = np.fft.rfftfreq(CHROMA_FFT, 1 / RATE)
    level = np.log(np.maximum(power, 1e-12))
    peaks, _ = signal.find_peaks(level, prominence=1.0)
    peaks = peaks[(hz[peaks] >= 150) & (hz[peaks] <= 2000)]
    if peaks.size == 0:
        return 0.0
    a, b, c = level[peaks - 1], level[peaks], level[peaks + 1]
    exact = (peaks + 0.5 * (a - c) / np.minimum(a - 2 * b + c, -1e-9)) * RATE / CHROMA_FFT
    offset = 12 * np.log2(exact / 440)
    # 円周平均。±0.5 半音の境目をまたいでも正しく平均できる
    return float(np.angle(np.sum(power[peaks] ** 0.5 * np.exp(2j * np.pi * offset))) / (2 * np.pi))


def _key(chroma):
    """キーの名前、相関、2 番目の候補との差。"""
    if np.ptp(chroma) < 1e-9:
        return None, None, None
    scores = [(float(np.corrcoef(chroma, np.roll(profile, i))[0, 1]), f"{NOTES[i]} {mode}")
              for mode, profile in (("major", MAJOR), ("minor", MINOR)) for i in range(12)]
    scores.sort(reverse=True)
    return scores[0][1], scores[0][0], scores[0][0] - scores[1][0]


def run(audio, ctx):
    x, rate = audio.samples, audio.sample_rate
    silent = float(np.abs(x).max()) < SILENCE_PEAK
    mono = x.mean(axis=1, dtype=np.float32)
    # 左右が打ち消し合う音声では、モノラルにすると何も残らない
    if not silent and np.abs(mono).max() < np.abs(x).max() * 0.01:
        mono = x[:, 0].astype(np.float32)
    ctx.check()
    if rate != RATE:
        divisor = int(np.gcd(int(rate), RATE))
        mono = signal.resample_poly(mono, RATE // divisor, int(rate) // divisor).astype(np.float32)

    filters, mel_hz = _mel_filters()
    mel = _power_frames(mono, N_FFT, HOP, ctx, lambda p: p @ filters.T)
    reference = max(float(mel.max()), 1e-10)
    mel_db = np.maximum(10 * np.log10(np.maximum(mel, 1e-10) / reference), -80.0)
    rise = np.maximum(0, np.diff(mel_db, axis=0)).mean(axis=1)
    # librosa と同じく、中央そろえの窓のぶんだけ立ち上がりを後ろへずらす
    onset = np.concatenate([np.zeros(1 + N_FFT // (2 * HOP)), rise])[:mel_db.shape[0]]

    tempo = clarity = None
    curve = (np.empty(0), np.empty(0))
    onsets = np.empty(0, int) if silent else _onsets(onset)
    if not silent and audio.duration >= MIN_TEMPO_SEC and onsets.size >= 4:
        tempo, clarity, *curve = _tempo(onset)

    chroma = np.zeros(12)
    key = key_score = key_margin = None
    tuning = None
    if not silent:
        spectra = _power_frames(mono, CHROMA_FFT, CHROMA_FFT // 2, ctx, lambda p: p)
        tuning = _estimate_tuning(spectra.mean(axis=0))
        frames = np.sqrt(spectra @ _chroma_filters(tuning).T)
        chroma = frames.mean(axis=0)
        chroma = chroma / max(chroma.max(), 1e-12)
        key, key_score, key_margin = _key(chroma)

    metrics = {
        "tempo_bpm": tempo,
        "tempo_clarity": clarity,
        "onset_count": None if silent else int(onsets.size),
        "onsets_per_second": None if silent else float(onsets.size / audio.duration),
        "key": key,
        "key_correlation": key_score,
        "key_margin": key_margin,
        "tuning_cents": None if tuning is None else 100 * tuning,
        "chroma": [float(v) for v in chroma],
        "is_silent": silent,
        "duration_sec": audio.duration,
    }

    ctx.check()
    musical_plot.render(ctx, mel_db, mel_hz, HOP / RATE, chroma, NOTES, curve, metrics)

    return AnalysisResult(metrics, [
        ("tempo_bpm", "推定テンポ", "BPM", 1),
        ("tempo_clarity", "拍のはっきりさ（0〜1）", "", 2),
        ("key", "推定キー", "", 0),
        ("key_correlation", "キーの一致度（最大1）", "", 2),
        ("tuning_cents", "基準ピッチのずれ", "cent", 0),
        ("onset_count", "音の立ち上がり", "か所", 0),
        ("onsets_per_second", "1秒あたりの立ち上がり", "か所", 1),
    ])

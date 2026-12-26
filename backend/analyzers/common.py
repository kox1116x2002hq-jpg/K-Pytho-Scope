"""解析モジュール共通のデータ型と音声読み込み。"""

from __future__ import annotations

import math
import os
import tempfile
import threading
from dataclasses import dataclass, field

import numpy as np
import soundfile as sf

import ffmpeg

# 長いファイルでメモリを使い切らないための上限（48 kHz で約 10 分）
MAX_FRAMES = 30_000_000
# これより小さいピークしかない音声は無音とみなす（-90 dBFS）
SILENCE_PEAK = 10 ** (-90 / 20)


class Cancelled(Exception):
    """ユーザーが解析を取り消した。"""


@dataclass
class Context:
    options: dict
    plot_path: str
    cancel_event: threading.Event = field(default_factory=threading.Event)

    def check(self):
        """時間のかかる処理の合間に呼ぶ。取り消されていれば中断する。"""
        if self.cancel_event.is_set():
            raise Cancelled()


@dataclass
class Audio:
    samples: np.ndarray  # shape = (frames, channels), float32
    sample_rate: int
    source_channels: int
    truncated: bool
    path: str = ""

    @property
    def frames(self):
        return self.samples.shape[0]

    @property
    def channels(self):
        return self.samples.shape[1]

    @property
    def duration(self):
        return self.frames / self.sample_rate


@dataclass
class AnalysisResult:
    metrics: dict
    # UI の数値欄に出す行: (metric キー, 表示名, 単位, 小数桁)
    display: list


def load_audio(path, work_dir=None, check=lambda: None):
    """音声ファイルを読む。libsndfile が対応しない形式は、FFmpeg で WAV に変換してから読む。"""
    if not os.path.isfile(path):
        raise FileNotFoundError("音声ファイルが見つかりません。")
    try:
        audio = _read(path)
    except sf.LibsndfileError:
        info = ffmpeg.probe(path, check)
        stream = next((s for s in (info or {}).get("streams", []) if s.get("codec_type") == "audio"), None)
        if stream is None:
            raise ValueError("この音声ファイルを読み込めませんでした。壊れているか、対応していない形式です。") from None
        rate = int(stream.get("sample_rate") or 48000)
        with tempfile.TemporaryDirectory(prefix="decode_", dir=work_dir, ignore_cleanup_errors=True) as folder:
            wav = os.path.join(folder, "audio.wav")
            # 上限より少し長く変換し、途中で切ったことを _read に判断させる
            if not ffmpeg.decode(path, wav, MAX_FRAMES / rate + 2, check):
                raise ValueError("この音声ファイルを変換できませんでした。壊れているか、対応していない形式です。") from None
            try:
                audio = _read(wav)
            except sf.LibsndfileError as e:
                raise ValueError("変換した音声を読み込めませんでした。") from e
    audio.path = path
    return audio


def _read(path):
    with sf.SoundFile(path) as f:
        total = f.frames
        samples = f.read(min(total, MAX_FRAMES), dtype="float32", always_2d=True)
        rate, channels = f.samplerate, f.channels
    if samples.shape[0] == 0:
        raise ValueError("音声データが空です。")
    if not np.isfinite(samples).all():
        samples = np.nan_to_num(samples, nan=0.0, posinf=0.0, neginf=0.0)
    return Audio(samples[:, :2], rate, channels, total > MAX_FRAMES)


def db(ratio, power=False):
    """比を dB にする。0 以下は None（JSON で表せない -inf の代わり）。"""
    if ratio is None or not math.isfinite(ratio) or ratio <= 0:
        return None
    return (10 if power else 20) * math.log10(ratio)


def finite(value):
    """NaN / inf を None にして JSON に載せられる値にする。"""
    if value is None:
        return None
    value = float(value)
    return value if math.isfinite(value) else None

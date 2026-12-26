"""ファイル情報（形式、コーデック、ビットレート、タグ）の表示。"""

from __future__ import annotations

import ffmpeg
from analyzers.common import SILENCE_PEAK, AnalysisResult
from plotting import media_plot

LOSSLESS = ("pcm_", "flac", "alac", "wavpack", "ape", "tta", "tak", "truehd", "mlp", "wmalossless", "dsd_", "shorten")
TAGS = (("title", "曲名"), ("artist", "アーティスト"), ("album", "アルバム"), ("date", "日付"), ("encoder", "エンコーダー"))
MAX_TAG_LENGTH = 40


def _number(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _tag(value):
    text = " ".join(str(value).split())
    return text if len(text) <= MAX_TAG_LENGTH else text[:MAX_TAG_LENGTH - 1] + "…"


def run(audio, ctx):
    info = ffmpeg.probe(audio.path, ctx.check)
    streams = (info or {}).get("streams", [])
    stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if stream is None:
        raise ValueError("このファイルの情報を読み取れませんでした。")
    container = info.get("format", {})
    # 形式によって、タグはファイル側と音声トラック側のどちらかに入っている
    tags = {k.lower(): v for source in (stream, container) for k, v in (source.get("tags") or {}).items()}

    codec = stream.get("codec_name", "")
    lossless = codec.startswith(LOSSLESS)
    bits = _number(stream.get("bits_per_raw_sample")) or _number(stream.get("bits_per_sample"))
    bit_rate = _number(stream.get("bit_rate")) or _number(container.get("bit_rate"))
    duration = _number(stream.get("duration")) or _number(container.get("duration")) or audio.duration
    peak = float(abs(audio.samples).max())

    metrics = {
        "container": container.get("format_long_name") or container.get("format_name"),
        "codec": codec,
        "codec_name": stream.get("codec_long_name") or codec,
        "is_lossless": lossless,
        "sample_rate_hz": _number(stream.get("sample_rate")),
        "channel_count": stream.get("channels"),
        "bit_depth": bits if lossless else None,
        "bit_rate_kbps": bit_rate / 1000 if bit_rate else None,
        "lossy_bit_rate_kbps": bit_rate / 1000 if bit_rate and not lossless else None,
        "file_duration_sec": duration,
        "audio_track_count": sum(s.get("codec_type") == "audio" for s in streams),
        "is_silent": peak < SILENCE_PEAK,
        "duration_sec": audio.duration,
        **{key: _tag(tags[key]) for key, _ in TAGS if tags.get(key)},
    }

    ctx.check()
    media_plot.render(ctx, audio.samples, audio.sample_rate)

    minutes, seconds = divmod(int(round(duration)), 60)
    metrics["duration_text"] = f"{minutes}:{seconds:02d}"
    return AnalysisResult(metrics, [
        ("container", "ファイル形式", "", 0),
        ("codec_name", "コーデック", "", 0),
        ("sample_rate_hz", "サンプルレート", "Hz", 0),
        ("channel_count", "チャンネル数", "", 0),
        *([("bit_depth", "ビット深度", "bit", 0)] if metrics["bit_depth"] else []),
        ("bit_rate_kbps", "ビットレート", "kbps", 0),
        ("duration_text", "長さ", "", 0),
        *((key, label, "", 0) for key, label in TAGS if key in metrics),
    ])

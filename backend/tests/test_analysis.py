import json
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from scipy import signal

import ffmpeg
from analyzers import loudness, media, musical, phase, spectrum
from analyzers.common import Audio, Cancelled, Context, load_audio
from diagnostics.engine import diagnose, load_rules

RATE = 48000
DATA = Path(__file__).parent / "data"
needs_ffmpeg = pytest.mark.skipif(ffmpeg.find("ffmpeg") is None, reason="FFmpeg がない")


def sine(freq, seconds, amp, rate=RATE, phase_=0.0):
    t = np.arange(int(seconds * rate)) / rate
    return amp * np.sin(2 * np.pi * freq * t + phase_)


def audio(*channels, rate=RATE):
    data = np.stack(channels, axis=1).astype(np.float32)
    return Audio(data, rate, data.shape[1], False)


@pytest.fixture
def ctx(tmp_path):
    return Context({}, str(tmp_path / "plot.png"))


def severities(kind, metrics):
    return {i["rule_id"]: i["severity"] for i in diagnose(kind, metrics)}


# ---- ラウドネス -----------------------------------------------------------
@pytest.mark.parametrize("rate", [44100, 48000, 96000])
def test_reference_sine_matches_bs1770(ctx, rate):
    # EBU Tech 3341: 1 kHz ステレオ正弦波 -23 dBFS は -23.0 LUFS（±0.1）
    x = sine(1000, 20, 10 ** (-23 / 20), rate)
    m = loudness.run(audio(x, x, rate=rate), ctx).metrics
    assert m["integrated_lufs"] == pytest.approx(-23.0, abs=0.1)
    assert m["short_term_max_lufs"] == pytest.approx(-23.0, abs=0.1)
    assert m["momentary_max_lufs"] == pytest.approx(-23.0, abs=0.1)
    assert m["crest_factor_db"] == pytest.approx(3.01, abs=0.05)
    assert m["loudness_range_lu"] == pytest.approx(0, abs=0.1)


def test_loudness_range_matches_tech3342(ctx):
    # EBU Tech 3342 ケース1: -20 LUFS 20 秒 + -30 LUFS 20 秒 → 10 LU（±1）
    x = np.concatenate([sine(1000, 20, 0.1), sine(1000, 20, 10 ** (-30 / 20))])
    assert loudness.run(audio(x, x), ctx).metrics["loudness_range_lu"] == pytest.approx(10, abs=1)


def test_true_peak_finds_intersample_peak(ctx):
    # fs/4・位相45度の正弦波はサンプル値が真のピークより 3 dB 低い
    x = sine(RATE / 4, 12, 0.5, phase_=np.pi / 4)
    fade = np.minimum(1, np.minimum(np.arange(x.size), np.arange(x.size)[::-1]) / 2000)
    m = loudness.run(audio(x * fade, x * fade), ctx).metrics
    assert m["sample_peak_dbfs"] == pytest.approx(-9.03, abs=0.05)
    assert m["true_peak_dbtp"] == pytest.approx(-6.02, abs=0.2)


def test_true_peak_falls_back_to_sample_peak_with_its_time(ctx, monkeypatch):
    # 今の補間フィルターでは起きないので、補間後のピークが低く出る状況を作って確かめる
    x = sine(100, 2, 0.01)
    x[RATE] = 0.5
    monkeypatch.setattr(loudness.signal, "resample_poly", lambda a, up, down, axis: np.zeros((len(a) * up, a.shape[1])))
    m = loudness.run(audio(x, x), ctx).metrics
    assert m["true_peak_dbtp"] == pytest.approx(m["sample_peak_dbfs"])
    assert m["true_peak_time_sec"] == pytest.approx(1.0)


def test_hot_master_is_flagged(ctx):
    x = np.clip(sine(200, 5, 3.0), -1, 1)
    m = loudness.run(audio(x, x), ctx).metrics
    found = severities("loudness", m)
    assert found["clipping"] == "critical"
    assert found["too_loud"] == "critical"
    assert "true_peak" in found


def test_very_short_audio(ctx):
    x = sine(440, 0.05, 0.3)
    m = loudness.run(audio(x, x), ctx).metrics
    assert m["integrated_lufs"] is None and m["true_peak_dbtp"] is not None
    phase.run(audio(x, x), ctx)


# ---- 位相 -----------------------------------------------------------------
def test_in_phase_is_ok(ctx):
    rng = np.random.default_rng(0)
    x = rng.normal(0, 0.1, RATE * 5)
    m = phase.run(audio(x, x), ctx).metrics
    assert m["correlation_overall"] == pytest.approx(1.0)
    assert m["lr_balance_db"] == pytest.approx(0.0, abs=1e-6)
    assert m["mono_loss_db"] == pytest.approx(0.0, abs=1e-6)
    assert severities("phase", m) == {"ok": "ok"}


def test_inverted_low_band_only(ctx):
    low, high = sine(60, 5, 0.3), sine(2000, 5, 0.5)
    m = phase.run(audio(high + low, high - low), ctx).metrics
    assert m["correlation_overall"] > 0.3
    assert m["correlation_low_band"] < -0.9
    assert m["correlation_mid_band"] > 0.9
    assert severities("phase", m)["low_band_phase"] == "critical"


def test_uncorrelated_noise(ctx):
    rng = np.random.default_rng(1)
    m = phase.run(audio(*rng.normal(0, 0.1, (2, RATE * 10))), ctx).metrics
    assert m["correlation_overall"] == pytest.approx(0, abs=0.02)
    assert m["mono_loss_db"] == pytest.approx(-3.01, abs=0.1)


def test_balance_direction(ctx):
    x = sine(440, 3, 0.2)
    m = phase.run(audio(x, x * 0.5), ctx).metrics
    assert m["lr_balance_db"] == pytest.approx(6.02, abs=0.01)
    assert severities("phase", m)["balance_left"] == "warn"
    m = phase.run(audio(x * 0.5, x), ctx).metrics
    assert severities("phase", m)["balance_right"] == "warn"


def test_one_sided_and_mono_and_silence(ctx):
    x = sine(440, 3, 0.2)
    assert "one_sided" in severities("phase", phase.run(audio(x, x * 0), ctx).metrics)
    assert list(severities("phase", phase.run(audio(x), ctx).metrics)) == ["mono_source"]
    for module, kind in ((phase, "phase"), (loudness, "loudness"), (spectrum, "spectrum"), (musical, "musical")):
        m = module.run(audio(x * 0, x * 0), ctx).metrics
        assert list(severities(kind, m)) == ["silent"]
        json.dumps(m, allow_nan=False)


# ---- 周波数 ---------------------------------------------------------------
def pink_noise(seconds, amp=0.3):
    n = int(seconds * RATE)
    spectrum_ = np.fft.rfft(np.random.default_rng(0).normal(size=n))
    freq = np.fft.rfftfreq(n, 1 / RATE)
    y = np.fft.irfft(spectrum_ / np.sqrt(np.maximum(freq, 20)) * (freq >= 20), n)
    return amp * y / np.abs(y).max()


def test_pink_noise_is_balanced(ctx):
    x = pink_noise(20)
    m = spectrum.run(audio(x, x), ctx).metrics
    assert m["slope_db_per_octave"] == pytest.approx(-3.0, abs=0.2)
    # ピンクノイズのエネルギーは、帯域のオクターブ数に比例する
    octaves = np.log2(20000 / 20)
    for name, _, low, high in spectrum.BANDS:
        assert m[f"{name}_percent"] == pytest.approx(100 * np.log2(high / low) / octaves, abs=1.5)
    assert severities("spectrum", m) == {"ok": "ok"}


def test_resonance_is_found_at_its_frequency(ctx):
    x = pink_noise(10)
    b, a = signal.iirpeak(3150, 30, fs=RATE)
    y = x + 6 * signal.lfilter(b, a, x)
    m = spectrum.run(audio(y, y), ctx).metrics
    assert m["resonance_hz"] == pytest.approx(3150, rel=0.01)
    issue = next(i for i in diagnose("spectrum", m) if i["rule_id"] == "resonance")
    assert issue["severity"] == "warn"
    assert "Hz付近に強いピークが検出されました" in issue["title"] and "狭帯域EQでのカット" in issue["advice"]


def test_spectrum_problems(ctx):
    x = pink_noise(10)
    lowpass = signal.ellip(10, 0.1, 80, 16000, fs=RATE, output="sos")
    m = spectrum.run(audio(*[signal.sosfiltfilt(lowpass, x) + 0.05] * 2), ctx).metrics
    assert m["cutoff_hz"] == pytest.approx(16000, rel=0.05)
    assert {"high_cutoff", "dc_offset"} <= set(severities("spectrum", m))
    x = sine(40, 5, 0.5)
    assert "rumble" in severities("spectrum", spectrum.run(audio(x, x), ctx).metrics)
    white = np.random.default_rng(0).normal(0, 0.1, RATE * 5)
    assert severities("spectrum", spectrum.run(audio(white, white), ctx).metrics)["too_bright"] == "warn"


@pytest.mark.parametrize("rate", [8000, 44100, 192000])
def test_spectrum_and_musical_accept_any_rate_and_length(ctx, rate):
    for seconds in (0.01, 1.0, 5.0):
        x = sine(440, seconds, 0.3, rate)
        for module, kind in ((spectrum, "spectrum"), (musical, "musical")):
            m = module.run(audio(x, x, rate=rate), ctx).metrics
            json.dumps(m, allow_nan=False)
            diagnose(kind, m)


def test_spectrum_without_energy_in_the_audible_bands(ctx):
    # 直流だけの音声は無音ではないが、20 Hz〜20 kHz のエネルギーは 0 になる
    x = np.full(RATE * 2, 0.5)
    m = spectrum.run(audio(x, x), ctx).metrics
    assert m["is_silent"] is False
    assert m["low_end_percent"] is None
    json.dumps(m, allow_nan=False)
    assert "dc_offset" in severities("spectrum", m)


@pytest.mark.parametrize("freq", [5, 22000])
def test_spectrum_of_a_tone_outside_the_bands(ctx, freq):
    x = sine(freq, 2, 0.5)
    m = spectrum.run(audio(x, x), ctx).metrics
    json.dumps(m, allow_nan=False)
    diagnose("spectrum", m)


def test_cutoff_stops_at_the_first_band():
    class NoWrap(np.ndarray):
        def __getitem__(self, index):
            assert not (isinstance(index, (int, np.integer)) and index < 0), "配列の末尾へ回り込んだ"
            return super().__getitem__(index)

    # 先頭まで 1 帯域ごとに 10 dB ずつ上がり続ける
    density = (-10.0 * np.arange(30)).view(NoWrap)
    centers = np.linspace(9000, 20000, 30)
    assert spectrum._cutoff(density, centers) == centers[0]


# ---- 音楽的特徴 -----------------------------------------------------------
def song(bpm, chords, seconds=20, detune=0.0):
    n = int(seconds * RATE)
    out = np.zeros(n + RATE)
    beat = 60 / bpm
    rng = np.random.default_rng(0)
    for i in range(int(seconds / beat)):
        at = int(i * beat * RATE)
        t = np.arange(int(beat * RATE)) / RATE
        for note in chords[(i // 4) % len(chords)]:
            f = 440 * 2 ** ((note - 69 + detune) / 12)
            out[at:at + t.size] += sum(np.sin(2 * np.pi * f * h * t) / h for h in (1, 2, 3)) * 0.07 * np.exp(-2 * t)
        out[at:at + 1000] += rng.normal(0, 0.2, 1000)
    return out[:n]


@pytest.mark.parametrize("bpm, chords, detune, key", [
    (120, [(60, 64, 67), (65, 69, 72), (67, 71, 74), (60, 64, 67)], 0.0, "C major"),
    (97.5, [(57, 60, 64), (62, 65, 69), (64, 68, 71), (57, 60, 64)], 0.3, "A minor"),
    (140, [(64, 68, 71), (69, 73, 76), (71, 75, 78), (64, 68, 71)], 0.0, "E major"),
])
def test_tempo_key_and_tuning(ctx, bpm, chords, detune, key):
    x = song(bpm, chords, detune=detune)
    m = musical.run(audio(x, x), ctx).metrics
    assert m["tempo_bpm"] == pytest.approx(bpm, rel=0.01)
    assert m["key"] == key
    assert m["tuning_cents"] == pytest.approx(detune * 100, abs=3)
    assert m["onset_count"] == pytest.approx(20 * bpm / 60, abs=2)
    assert ("detuned" in severities("musical", m)) == (detune != 0)


def test_musical_without_beat_or_center(ctx):
    x = sine(440, 10, 0.3)
    m = musical.run(audio(x, -x), ctx).metrics
    assert m["chroma"][9] == 1.0     # モノラルにすると消える音でも、A の音が見える
    noise = np.random.default_rng(0).normal(0, 0.1, RATE * 10)
    assert "unclear_tempo" in severities("musical", musical.run(audio(noise, noise), ctx).metrics)


# ---- FFmpeg ---------------------------------------------------------------
@needs_ffmpeg
@pytest.mark.parametrize("name, codec", [("tone.m4a", "aac"), ("tone.wma", "wmav2")])
def test_ffmpeg_formats(ctx, tmp_path, name, codec):
    # 先頭が "-" や記号入りの名前でも、オプションや URL と取り違えない
    path = tmp_path / f"-日本語 %d ' & 100%{name}"
    path.write_bytes((DATA / name).read_bytes())
    work = tmp_path / "work"
    work.mkdir()
    loaded = load_audio(str(path), str(work))
    assert (loaded.channels, loaded.sample_rate) == (2, 48000)
    assert loaded.duration == pytest.approx(2.0, abs=0.1)
    assert list(work.iterdir()) == []

    result = media.run(loaded, ctx)
    m = result.metrics
    assert (m["codec"], m["sample_rate_hz"], m["channel_count"], m["is_lossless"]) == (codec, 48000, 2, False)
    assert m["bit_rate_kbps"] == pytest.approx(96, rel=0.4)
    if name == "tone.m4a":
        assert (m["title"], m["artist"]) == ("テスト音", "PythoScope")
        assert "曲名" in [label for _, label, _, _ in result.display]
    assert "low_bit_rate" in severities("media", m)


@needs_ffmpeg
def test_media_info_of_wav(ctx, tmp_path):
    x = np.stack([sine(440, 1, 0.2)] * 2, axis=1)
    sf.write(tmp_path / "a.wav", x, RATE, subtype="PCM_24")
    m = media.run(load_audio(str(tmp_path / "a.wav")), ctx).metrics
    assert (m["bit_depth"], m["is_lossless"], m["lossy_bit_rate_kbps"]) == (24, True, None)
    assert severities("media", m) == {"ok": "ok"}


@needs_ffmpeg
def test_ffmpeg_can_be_cancelled(tmp_path):
    def cancel():
        raise Cancelled
    x = np.zeros((RATE * 60, 2), "float32")
    sf.write(tmp_path / "long.wav", x, RATE)
    with pytest.raises(Cancelled):
        for _ in range(20):
            ffmpeg.decode(str(tmp_path / "long.wav"), str(tmp_path / "out.wav"), 600, cancel)
            cancel()


def test_missing_ffmpeg_is_explained(tmp_path, monkeypatch):
    monkeypatch.setattr(ffmpeg, "find", lambda name: None)
    with pytest.raises(ValueError, match="FFmpeg"):
        load_audio(str(DATA / "tone.m4a"), str(tmp_path))


# ---- 共通 -----------------------------------------------------------------
def test_cancel_stops_analysis(ctx):
    ctx.cancel_event.set()
    x = sine(440, 3, 0.2)
    with pytest.raises(Cancelled):
        phase.run(audio(x, x), ctx)


def test_load_audio_formats_and_errors(tmp_path):
    x = np.stack([sine(440, 1, 0.2)] * 2, axis=1)
    for name in ("日本語 ファイル.wav", "a.flac", "a.aiff"):
        sf.write(tmp_path / name, x, RATE)
        loaded = load_audio(str(tmp_path / name))
        assert (loaded.frames, loaded.channels, loaded.sample_rate) == (RATE, 2, RATE)
    broken = tmp_path / "broken.wav"
    broken.write_bytes(b"not audio")
    with pytest.raises(ValueError):
        load_audio(str(broken))
    with pytest.raises(FileNotFoundError):
        load_audio(str(tmp_path / "missing.wav"))


def test_every_rule_renders_and_is_valid(ctx):
    x = sine(440, 4, 0.2)
    known = {kind: module.run(audio(x, x), ctx).metrics for kind, module in
             (("phase", phase), ("loudness", loudness), ("spectrum", spectrum), ("musical", musical))}
    if ffmpeg.find("ffmpeg"):
        known["media"] = media.run(load_audio(str(DATA / "tone.m4a")), ctx).metrics
    for rule in load_rules()["rules"]:
        for kind in known.keys() & set(rule["analysis"]):
            for condition in rule.get("when", []) + [lv["if"] for lv in rule["levels"]]:
                assert condition[0] in known[kind], f"{rule['id']}: 未知の指標 {condition[0]}"
            for key in ("title", "detail", "advice"):
                rule[key].format_map(dict.fromkeys(known[kind], 1.0))

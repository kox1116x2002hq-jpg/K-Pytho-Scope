#include "CaptureManager.h"
#include "Theme.h"

namespace
{
    constexpr double fifoSeconds = 2.0;
    constexpr int pollMs = 15;
    constexpr int maxHistorySamples = 30'000'000; // 解析側の上限（common.py の MAX_FRAMES）と同じ
    constexpr float silenceLevel = 1.0e-6f; // -120 dBFS
}

CaptureManager::CaptureManager() : Thread ("PythoScope capture") {}

CaptureManager::~CaptureManager()
{
    stopThread (5000);
}

void CaptureManager::prepare (double sampleRate, int numChannels)
{
    if (sampleRate <= 0 || numChannels <= 0)
        return;

    // 再生のたびに同じ設定で呼び直すホストがあるので、変化がなければ履歴を残す
    if (juce::exactlyEqual (sampleRate, currentRate.load()) && currentChannels.load() == numChannels && isThreadRunning())
        return;

    stopThread (5000);
    stopRecording();

    {
        const juce::ScopedLock sl (lock);
        currentRate = sampleRate;
        currentChannels = numChannels;
        fifoBuffer.setSize (numChannels, (int) (sampleRate * fifoSeconds));
        fifo.setTotalSize (fifoBuffer.getNumSamples());
        history.setSize (numChannels, getHistorySize (sampleRate, historySeconds));
        history.clear();
        historyWritePosition = 0;
        availableSamples = 0;
        droppedSamples = 0;
    }

    startThread (juce::Thread::Priority::high);
}

int CaptureManager::getHistorySize (double rate, int seconds)
{
    // 解析側は上限を超えると先頭側だけを使うため、超えないようにして最新の音を残す
    return (int) juce::jmin (rate * seconds, (double) maxHistorySamples);
}

void CaptureManager::setHistorySeconds (int seconds)
{
    const juce::ScopedLock sl (lock);
    historySeconds = juce::jlimit (minHistorySeconds, maxHistorySeconds, seconds);

    const auto oldSize = history.getNumSamples();
    const auto newSize = getHistorySize (currentRate.load(), historySeconds);

    if (history.getNumChannels() == 0 || newSize <= oldSize)
        return; // まだ再生の準備前なら、prepare() がこの長さで確保する

    juce::AudioBuffer<float> larger (history.getNumChannels(), newSize);
    const auto n = availableSamples.load();
    const auto start = (historyWritePosition - n + oldSize) % oldSize;
    const auto first = juce::jmin (n, oldSize - start);

    for (int ch = 0; ch < history.getNumChannels(); ++ch)
    {
        larger.copyFrom (ch, 0, history, ch, start, first);
        if (first < n)
            larger.copyFrom (ch, first, history, ch, 0, n - first);
    }

    history = std::move (larger);
    historyWritePosition = n; // n <= oldSize < newSize
}

void CaptureManager::push (const juce::AudioBuffer<float>& buffer, int numChannels, bool nonRealtime) noexcept
{
    const auto numSamples = buffer.getNumSamples();
    const auto channels = juce::jmin (numChannels, fifoBuffer.getNumChannels());

    if (numSamples == 0 || channels == 0)
        return;

    // 停止中のホストが送る無音で、直前に再生した音を押し流さない
    if (! recording.load (std::memory_order_relaxed))
    {
        auto peak = 0.0f;
        for (int ch = 0; ch < channels; ++ch)
            peak = juce::jmax (peak, buffer.getMagnitude (ch, 0, numSamples));

        if (peak < silenceLevel)
            return;
    }

    for (int offset = 0; offset < numSamples;)
    {
        // オフライン書き出しは実時間より速いので、空きができるまで待つ。PC の負荷が高いと
        // キャプチャスレッドが遅れるため長めに待つが、止まっていても固まらないよう上限を置く
        if (nonRealtime)
            for (int i = 0; i < 3000 && fifo.getFreeSpace() == 0; ++i)
                juce::Thread::sleep (1);

        const auto scope = fifo.write (numSamples - offset);
        const auto written = scope.blockSize1 + scope.blockSize2;

        for (int ch = 0; ch < channels; ++ch)
        {
            if (scope.blockSize1 > 0)
                fifoBuffer.copyFrom (ch, scope.startIndex1, buffer, ch, offset, scope.blockSize1);
            if (scope.blockSize2 > 0)
                fifoBuffer.copyFrom (ch, scope.startIndex2, buffer, ch, offset + scope.blockSize1, scope.blockSize2);
        }

        offset += written;

        if (written == 0 || ! nonRealtime)
        {
            if (offset < numSamples)
                droppedSamples.fetch_add (numSamples - offset, std::memory_order_relaxed);
            return;
        }
    }
}

void CaptureManager::run()
{
    while (! threadShouldExit())
    {
        drain();
        wait (pollMs);
    }

    drain();
}

void CaptureManager::drain()
{
    const juce::ScopedLock sl (lock);
    const auto scope = fifo.read (fifo.getNumReady());

    if (scope.blockSize1 > 0) consume (scope.startIndex1, scope.blockSize1);
    if (scope.blockSize2 > 0) consume (scope.startIndex2, scope.blockSize2);
}

void CaptureManager::consume (int fifoStart, int numSamples)
{
    const auto size = history.getNumSamples();

    for (int done = 0; done < numSamples;)
    {
        const auto n = juce::jmin (numSamples - done, size - historyWritePosition);

        for (int ch = 0; ch < history.getNumChannels(); ++ch)
            history.copyFrom (ch, historyWritePosition, fifoBuffer, ch, fifoStart + done, n);

        historyWritePosition = (historyWritePosition + n) % size;
        done += n;
    }

    availableSamples = juce::jmin (size, availableSamples.load() + numSamples);

    if (recordingWriter != nullptr)
    {
        const auto limit = (juce::int64) (currentRate.load() * maxRecordingSeconds);
        const auto n = (int) juce::jmin ((juce::int64) numSamples, limit - recordedSamples.load());

        if (n <= 0 || ! recordingWriter->writeFromAudioSampleBuffer (fifoBuffer, fifoStart, n))
        {
            // 上限に達したか、ディスクに書けなくなった。そこまでの録音は残す
            recording = false;
            recordingWriter.reset();
            return;
        }

        recordedSamples += n;
    }
}

std::unique_ptr<juce::AudioFormatWriter> CaptureManager::createWriter (const juce::File& file, double rate,
                                                                       int channels, juce::Result& result)
{
    result = file.getParentDirectory().createDirectory();

    if (result.failed())
        return {};

    file.deleteFile();
    std::unique_ptr<juce::OutputStream> stream = file.createOutputStream();

    if (stream == nullptr)
    {
        result = juce::Result::fail (ja ("一時ファイルを作成できませんでした: ") + file.getFullPathName());
        return {};
    }

    // 0 dBFS を超えた音も診断できるよう 32bit float で保存する
    auto writer = juce::WavAudioFormat().createWriterFor (stream, juce::AudioFormatWriterOptions{}
        .withSampleRate (rate)
        .withNumChannels (channels)
        .withBitsPerSample (32)
        .withSampleFormat (juce::AudioFormatWriterOptions::SampleFormat::floatingPoint));

    if (writer == nullptr)
        result = juce::Result::fail (ja ("WAVファイルを作成できませんでした。"));

    return writer;
}

juce::Result CaptureManager::writeRecent (const juce::File& destination, double seconds)
{
    juce::AudioBuffer<float> copy;
    double rate = 0;

    {
        const juce::ScopedLock sl (lock);
        rate = currentRate.load();
        const auto size = history.getNumSamples();
        const auto n = juce::jmin (availableSamples.load(), (int) (seconds * rate));

        if (n <= 0)
            return juce::Result::fail (ja ("まだ音声が入力されていません。DAWを再生してから、もう一度押してください。"));

        copy.setSize (history.getNumChannels(), n);
        const auto start = (historyWritePosition - n + size) % size;
        const auto first = juce::jmin (n, size - start);

        for (int ch = 0; ch < copy.getNumChannels(); ++ch)
        {
            copy.copyFrom (ch, 0, history, ch, start, first);
            if (first < n)
                copy.copyFrom (ch, first, history, ch, 0, n - first);
        }
    }

    auto result = juce::Result::ok();
    auto writer = createWriter (destination, rate, copy.getNumChannels(), result);

    if (writer != nullptr && ! writer->writeFromAudioSampleBuffer (copy, 0, copy.getNumSamples()))
        result = juce::Result::fail (ja ("一時ファイルへの書き込みに失敗しました。ディスクの空き容量を確認してください。"));

    return result;
}

juce::Result CaptureManager::startRecording (const juce::File& destination)
{
    stopRecording();

    const juce::ScopedLock sl (lock);

    if (history.getNumChannels() == 0)
        return juce::Result::fail (ja ("音声エンジンが動いていません。DAWのオーディオ設定を確認してください。"));

    auto result = juce::Result::ok();
    auto writer = createWriter (destination, currentRate.load(), history.getNumChannels(), result);

    if (writer != nullptr)
    {
        drain(); // 開始前にたまっていた音は履歴にだけ入れ、録音には含めない
        recordingWriter = std::move (writer);
        recordedSamples = 0;
        recording = true;
    }

    return result;
}

void CaptureManager::stopRecording()
{
    if (isThreadRunning() && recording.load())
        drain();

    const juce::ScopedLock sl (lock);
    recording = false;
    recordingWriter.reset(); // ここで WAV ヘッダーが確定する
}

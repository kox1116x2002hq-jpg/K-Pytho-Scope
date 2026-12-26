#pragma once

#include <juce_audio_formats/juce_audio_formats.h>
#include <atomic>

/** 音声のキャプチャ。

    オーディオスレッドはロックフリー FIFO へコピーするだけで、履歴の保持と WAV への
    書き出しは専用スレッドが行う。
*/
class CaptureManager final : private juce::Thread
{
public:
    /** 履歴は最低でもこの長さを確保する。これ以下の範囲で切り替えるなら、過去の音もすぐに使える。 */
    static constexpr int minHistorySeconds = 30;
    static constexpr int maxHistorySeconds = 300;
    static constexpr int maxRecordingSeconds = 600;

    CaptureManager();
    ~CaptureManager() override;

    /** 音声が流れていない間に、メッセージスレッドなどから呼ぶ。 */
    void prepare (double sampleRate, int numChannels);

    /** 履歴を seconds 秒以上残せるようにする。今ある履歴は引き継ぎ、短くする指定では縮めない。
        メモリを確保するので、オーディオスレッド以外から呼ぶ。 */
    void setHistorySeconds (int seconds);

    /** オーディオスレッドから呼ぶ。メモリ確保・ロック・I/O をしない。 */
    void push (const juce::AudioBuffer<float>& buffer, int numChannels, bool nonRealtime) noexcept;

    /** 直近 seconds 秒を WAV に書き出す。オーディオスレッド以外から呼ぶ。 */
    juce::Result writeRecent (const juce::File& destination, double seconds);

    juce::Result startRecording (const juce::File& destination);
    void stopRecording();

    bool isRecording() const noexcept          { return recording.load(); }
    double getRecordedSeconds() const noexcept { return (double) recordedSamples.load() / currentRate.load(); }
    double getAvailableSeconds() const noexcept{ return (double) availableSamples.load() / currentRate.load(); }
    juce::int64 getDroppedSamples() const noexcept { return droppedSamples.load(); }

private:
    void run() override;
    void drain();
    void consume (int fifoStart, int numSamples);
    static int getHistorySize (double rate, int seconds);
    static std::unique_ptr<juce::AudioFormatWriter> createWriter (const juce::File&, double rate, int channels, juce::Result&);

    // オーディオスレッド → キャプチャスレッド
    juce::AbstractFifo fifo { 1 };
    juce::AudioBuffer<float> fifoBuffer;

    // 以下は lock で保護する（オーディオスレッドは触らない）
    juce::CriticalSection lock;
    juce::AudioBuffer<float> history;
    int historyWritePosition = 0;
    int historySeconds = minHistorySeconds;
    std::unique_ptr<juce::AudioFormatWriter> recordingWriter;

    std::atomic<bool> recording { false };
    std::atomic<double> currentRate { 48000.0 };
    std::atomic<int> currentChannels { 0 };
    std::atomic<int> availableSamples { 0 };
    std::atomic<juce::int64> recordedSamples { 0 }, droppedSamples { 0 };
};

#pragma once

#include "CaptureManager.h"
#include "WorkerClient.h"
#include <juce_graphics/juce_graphics.h>
#include <deque>
#include <memory>
#include <optional>

/** 解析の実行管理。ワーカーとのやり取りはすべて専用スレッドで行い、UI は getStatus() を見る。 */
class AnalysisEngine final : private juce::Thread
{
public:
    enum class State { idle, starting, analysing, cancelling, finished, failed };
    enum class Source { live, recording, file };

    struct Metric { juce::String label, text, unit; };
    struct Issue  { juce::String severity, title, detail, advice; };

    struct Report
    {
        juce::String analysisType, sourceLabel;
        juce::Image plot;
        std::vector<Metric> metrics;
        std::vector<Issue> issues;
    };

    struct Status
    {
        State state = State::idle;
        juce::String message;
        bool workerFailed = false;      // true なら再起動ボタンを出す
        bool canRerun = false;
        juce::String analysisType;      // 実行中または最後に実行した解析
        std::shared_ptr<const Report> report;
        int revision = 0;

        bool isBusy() const { return state == State::starting || state == State::analysing || state == State::cancelling; }
    };

    explicit AnalysisEngine (CaptureManager&);
    ~AnalysisEngine() override;

    // ---- UI から呼ぶ（すぐに戻る） ----
    void warmUp();
    void analyseLive (const juce::String& analysisType, int seconds);
    void analyseFile (const juce::String& analysisType, const juce::File&, const juce::String& sourceLabel);
    void rerun();
    void cancel();
    void restartWorker();

    /** 次の解析で作るグラフの大きさ。 */
    void setPlotSize (int width, int height, float scale);

    Status getStatus() const;

    /** このプラグイン専用の一時フォルダー。破棄時に消える。 */
    const juce::File& getInstanceFolder() const { return instanceFolder; }

    /** テスト用: 解析の待ち時間の上限を変える。 */
    void setAnalysisTimeout (int ms) { analysisTimeoutMs = ms; }

private:
    struct Job
    {
        enum class Kind { warmUp, analyse, restart } kind = Kind::warmUp;
        juce::String analysisType, sourceLabel;
        juce::File audio;               // 空ならキャプチャ履歴から書き出す
        int liveSeconds = 0;
    };

    void run() override;
    void enqueue (Job);
    void perform (Job&);
    bool ensureWorker();
    void runAnalysis (Job&);
    std::shared_ptr<const Report> parseReport (const juce::var&, const Job&);
    void publish (State, const juce::String& message = {}, bool workerFailed = false);
    bool shouldAbort() const { return cancelRequested.load() || threadShouldExit(); }
    static void removeStaleFolders();

    CaptureManager& capture;
    WorkerClient worker;                // エンジンのスレッドだけが使う
    const juce::File instanceFolder;
    juce::File liveCaptureFile;

    mutable juce::CriticalSection lock; // 以下 3 つを保護する
    std::deque<Job> jobs;
    Job lastAnalysis;
    Status status;

    std::atomic<bool> cancelRequested { false };
    std::atomic<int> plotWidth { 820 }, plotHeight { 440 }, analysisTimeoutMs { 180000 };
    std::atomic<float> plotScale { 2.0f };
};

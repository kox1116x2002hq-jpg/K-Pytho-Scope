#include "AnalysisEngine.h"
#include "Theme.h"

namespace
{
    constexpr int cancelGraceMs = 4000;

    juce::File getTempRoot()
    {
        return juce::File::getSpecialLocation (juce::File::tempDirectory).getChildFile ("PythoScope");
    }

    juce::var makeObject (std::initializer_list<std::pair<const char*, juce::var>> properties)
    {
        auto object = std::make_unique<juce::DynamicObject>();
        for (const auto& [name, value] : properties)
            object->setProperty (name, value);
        return juce::var (object.release());
    }
}

AnalysisEngine::AnalysisEngine (CaptureManager& c)
    : Thread ("PythoScope analysis"),
      capture (c),
      instanceFolder (getTempRoot().getChildFile ("instance_" + juce::Uuid().toString()))
{
}

AnalysisEngine::~AnalysisEngine()
{
    // 待ち受けはすべて短い間隔で終了要求を確認しているので、強制終了はしない
    stopThread (-1);
    worker.stop();
    instanceFolder.deleteRecursively();
}

void AnalysisEngine::enqueue (Job job)
{
    {
        const juce::ScopedLock sl (lock);

        if (status.isBusy() || (! jobs.empty() && job.kind != Job::Kind::warmUp))
            return;

        if (job.kind == Job::Kind::analyse)
        {
            lastAnalysis = job;
            status.analysisType = job.analysisType;
            status.canRerun = true;
        }

        if (job.kind != Job::Kind::warmUp)
        {
            // ボタンの二度押しを防ぐため、スレッドが動き出す前に実行中へ切り替える
            cancelRequested = false;
            status.state = State::starting;
            status.message = ja ("準備しています…");
            status.workerFailed = false;
            ++status.revision;
        }

        jobs.push_back (std::move (job));
    }

    if (! isThreadRunning())
        startThread();
    notify();
}

void AnalysisEngine::warmUp()
{
    if (! getStatus().workerFailed)
        enqueue ({});
}

void AnalysisEngine::analyseLive (const juce::String& type, int seconds)
{
    enqueue ({ Job::Kind::analyse, type, ja ("再生中の音声"), {}, seconds });
}

void AnalysisEngine::analyseFile (const juce::String& type, const juce::File& file, const juce::String& label)
{
    enqueue ({ Job::Kind::analyse, type, label, file, 0 });
}

void AnalysisEngine::rerun()
{
    Job job;
    {
        const juce::ScopedLock sl (lock);
        job = lastAnalysis;
    }

    if (job.kind == Job::Kind::analyse)
        enqueue (job);
}

void AnalysisEngine::restartWorker()
{
    Job job;
    job.kind = Job::Kind::restart;
    enqueue (job);
}

void AnalysisEngine::cancel()
{
    const juce::ScopedLock sl (lock);

    if (status.isBusy())
    {
        cancelRequested = true;
        status.state = State::cancelling;
        status.message = ja ("キャンセルしています…");
        ++status.revision;
    }
}

void AnalysisEngine::setPlotSize (int width, int height, float scale)
{
    plotWidth = width;
    plotHeight = height;
    plotScale = scale;
}

AnalysisEngine::Status AnalysisEngine::getStatus() const
{
    const juce::ScopedLock sl (lock);
    return status;
}

void AnalysisEngine::publish (State state, const juce::String& message, bool workerFailed)
{
    const juce::ScopedLock sl (lock);

    // キャンセル操作の後に「解析中」へ戻さない
    if (cancelRequested.load() && (state == State::starting || state == State::analysing))
        return;

    status.state = state;
    status.message = message;
    status.workerFailed = workerFailed;
    ++status.revision;
}

void AnalysisEngine::run()
{
    removeStaleFolders();

    while (! threadShouldExit())
    {
        std::optional<Job> job;
        {
            const juce::ScopedLock sl (lock);
            if (! jobs.empty())
            {
                job = std::move (jobs.front());
                jobs.pop_front();
            }
        }

        if (job.has_value())
        {
            perform (*job);
            continue;
        }

        // 待機中にワーカーが落ちたら知らせる
        if (worker.isConnected())
        {
            juce::var message;
            if (worker.read (message, 0) == WorkerClient::ReadStatus::disconnected)
            {
                worker.stop();
                publish (State::failed, ja ("解析プロセスが停止しました。再起動してください。"), true);
            }
        }

        wait (200);
    }

    worker.stop();
}

void AnalysisEngine::perform (Job& job)
{
    if (job.kind == Job::Kind::restart)
        worker.stop();

    if (! ensureWorker())
        return;

    if (job.kind == Job::Kind::analyse)
        runAnalysis (job);
    else if (job.kind == Job::Kind::restart)
        publish (State::idle, ja ("解析プロセスを再起動しました。"));
}

bool AnalysisEngine::ensureWorker()
{
    if (worker.isConnected() && worker.isProcessRunning())
        return true;

    const auto result = worker.start (instanceFolder, [this] { return shouldAbort(); });

    if (result.wasOk())
        return true;

    if (cancelRequested.load())
        publish (State::idle, ja ("キャンセルしました。"));
    else
        publish (State::failed, result.getErrorMessage(), true);

    return false;
}

void AnalysisEngine::runAnalysis (Job& job)
{
    if (job.audio == juce::File())
    {
        const auto file = instanceFolder.getChildFile ("capture_" + juce::Uuid().toString() + ".wav");
        const auto written = capture.writeRecent (file, job.liveSeconds);

        if (written.failed())
        {
            file.deleteFile();
            publish (State::failed, written.getErrorMessage());
            return;
        }

        // 直前のキャプチャは再実行に使うため、新しいものができてから消す
        if (liveCaptureFile != juce::File())
            liveCaptureFile.deleteFile();

        liveCaptureFile = job.audio = file;

        const juce::ScopedLock sl (lock);
        lastAnalysis = job; // 再実行は同じ音声に対して行う
    }

    publish (State::analysing, ja ("解析しています…"));

    const auto requestId = juce::Uuid().toString();
    const auto request = makeObject ({
        { "request_id", requestId },
        { "audio_path", job.audio.getFullPathName() },
        { "analysis_type", job.analysisType },
        { "options", makeObject ({ { "low_band_cutoff_hz", 150 },
                                   { "theme", "dark" },
                                   { "plot_width", plotWidth.load() },
                                   { "plot_height", plotHeight.load() },
                                   { "plot_scale", plotScale.load() } }) } });

    // 参考情報。ワーカーはファイル自身の情報を優先するので、WAV 以外では省略する
    if (auto stream = job.audio.createInputStream())
    {
        if (const std::unique_ptr<juce::AudioFormatReader> reader { juce::WavAudioFormat().createReaderFor (stream.release(), true) })
        {
            request.getDynamicObject()->setProperty ("sample_rate", reader->sampleRate);
            request.getDynamicObject()->setProperty ("channels", (int) reader->numChannels);
        }
    }

    if (! worker.send (request))
    {
        worker.stop();
        publish (State::failed, ja ("解析プロセスが停止しました。再起動してください。"), true);
        return;
    }

    const auto started = juce::Time::getMillisecondCounter();
    juce::uint32 cancelledAt = 0;
    bool cancelSent = false;

    while (! threadShouldExit())
    {
        const auto now = juce::Time::getMillisecondCounter();

        if (cancelRequested.load() && ! cancelSent)
        {
            worker.send (makeObject ({ { "type", "cancel" }, { "request_id", requestId } }));
            cancelSent = true;
            cancelledAt = now;
        }

        if (cancelSent && now - cancelledAt > (juce::uint32) cancelGraceMs)
        {
            worker.stop(); // 応答しないワーカーは止める。次の解析で自動的に起動し直す
            publish (State::idle, ja ("キャンセルしました。"));
            return;
        }

        if (now - started > (juce::uint32) analysisTimeoutMs.load())
        {
            worker.stop();
            publish (State::failed, ja ("解析が時間内に終わりませんでした。再起動して、短い音声で試してください。"), true);
            return;
        }

        juce::var response;
        const auto readStatus = worker.read (response, 50);

        if (readStatus == WorkerClient::ReadStatus::timeout)
            continue;

        if (readStatus == WorkerClient::ReadStatus::disconnected)
        {
            worker.stop();
            publish (State::failed, ja ("解析中に解析プロセスが停止しました。再起動してください。"), true);
            return;
        }

        if (response["request_id"].toString() != requestId)
            continue; // 起動完了の通知など

        const auto result = response["status"].toString();

        if (cancelRequested.load() || result == "cancelled")
        {
            // "cancelled" の応答には image_path がない
            if (const auto path = response["image_path"].toString(); juce::File::isAbsolutePath (path))
                juce::File (path).deleteFile();

            publish (State::idle, ja ("キャンセルしました。"));
        }
        else if (result == "ok")
        {
            auto report = parseReport (response, job);
            const juce::ScopedLock sl (lock);

            // 画像を読み込んでいる間にキャンセルされた場合
            if (cancelRequested.load())
            {
                publish (State::idle, ja ("キャンセルしました。"));
                return;
            }

            status.report = std::move (report);
            publish (State::finished);
        }
        else
        {
            publish (State::failed, response["error_message"].toString());
        }

        return;
    }
}

std::shared_ptr<const AnalysisEngine::Report> AnalysisEngine::parseReport (const juce::var& response, const Job& job)
{
    auto report = std::make_shared<Report>();
    report->analysisType = job.analysisType;
    report->sourceLabel = job.sourceLabel;

    if (const auto path = response["image_path"].toString(); juce::File::isAbsolutePath (path))
    {
        const juce::File image (path);
        report->plot = juce::ImageFileFormat::loadFrom (image);
        image.deleteFile();
    }

    if (const auto* metrics = response["metrics_display"].getArray())
        for (const auto& m : *metrics)
            report->metrics.push_back ({ m["label"].toString(), m["text"].toString(), m["unit"].toString() });

    if (const auto* issues = response["issues"].getArray())
        for (const auto& i : *issues)
            report->issues.push_back ({ i["severity"].toString(), i["title"].toString(), i["detail"].toString(), i["advice"].toString() });

    return report;
}

void AnalysisEngine::removeStaleFolders()
{
    // PC の強制終了などで残った古い一時フォルダーを片付ける。使用中のものは更新日時が新しい
    const auto limit = juce::Time::getCurrentTime() - juce::RelativeTime::days (7);

    for (const auto& folder : getTempRoot().findChildFiles (juce::File::findDirectories, false, "instance_*"))
        if (folder.getLastModificationTime() < limit)
            folder.deleteRecursively();
}

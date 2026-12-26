// プラグイン本体と実際の Python ワーカーをつないだ結合テスト。
// 環境変数 PYTHOSCOPE_BACKEND と PYTHOSCOPE_PYTHON を使う。
// 配布物を調べるときは、どちらも指定せずにプラグイン本体と同じフォルダーへ置いて実行する。
// PYTHOSCOPE_SCREENSHOT_DIR を指定すると、各状態の画面を PNG で保存する。

#include "BackendLocator.h"
#include "PluginEditor.h"
#include "Theme.h"
#include <cmath>
#include <cstring>
#include <functional>
#include <iostream>

namespace
{
int failures = 0;

void check (bool condition, const juce::String& what)
{
    std::cout << (condition ? "  ok    " : "  FAIL  ") << what << std::endl;
    failures += condition ? 0 : 1;
}

void pump (int ms) { juce::MessageManager::getInstance()->runDispatchLoopUntil (ms); }

AnalysisEngine::Status waitUntilDone (AnalysisEngine& engine, int timeoutMs = 60000)
{
    const auto end = juce::Time::getMillisecondCounter() + (juce::uint32) timeoutMs;
    while (engine.getStatus().isBusy() && juce::Time::getMillisecondCounter() < end)
        pump (20);
    return engine.getStatus();
}

/** 低域だけ逆相の音声を、ホストのように 512 サンプルずつ流す。出力が入力と一致するかも確かめる。 */
bool play (PythoScopeProcessor& p, double seconds, double rate = 48000.0)
{
    juce::AudioBuffer<float> buffer (2, 512);
    juce::MidiBuffer midi;
    juce::Random random (1);
    bool identical = true;

    for (int position = 0; position < (int) (seconds * rate); position += 512)
    {
        for (int i = 0; i < 512; ++i)
        {
            const auto t = (position + i) / rate;
            const auto low = 0.35f * (float) std::sin (juce::MathConstants<double>::twoPi * 60.0 * t);
            const auto beat = (float) std::exp (-10.0 * std::fmod (t, 0.5));
            const auto noise = (random.nextFloat() - 0.5f) * beat;
            const auto pad = 0.25f * (float) std::sin (juce::MathConstants<double>::twoPi * 440.0 * t);
            buffer.setSample (0, i, pad + noise + low);
            buffer.setSample (1, i, pad + noise * 0.6f - low);
        }

        juce::AudioBuffer<float> original;
        original.makeCopyOf (buffer);
        p.processBlock (buffer, midi);

        for (int ch = 0; ch < 2; ++ch)
            identical = identical && std::memcmp (buffer.getReadPointer (ch), original.getReadPointer (ch), 512 * sizeof (float)) == 0;

        // 実時間の約 10 倍速。負荷の高い CI でも FIFO（2 秒）があふれないよう息継ぎする
        if (position % (512 * 90) == 0)
            juce::Thread::sleep (100);
    }

    juce::Thread::sleep (60);
    return identical;
}

/** 別スレッドの処理が追いつくのを、条件を満たすまで最長 2 秒待つ。 */
bool eventually (const std::function<bool()>& condition)
{
    for (int i = 0; i < 200 && ! condition(); ++i)
        juce::Thread::sleep (10);
    return condition();
}

void screenshot (juce::Component& c, const juce::String& name)
{
    const auto folder = juce::SystemStats::getEnvironmentVariable ("PYTHOSCOPE_SCREENSHOT_DIR", {});
    if (folder.isEmpty())
        return;

    const auto file = juce::File (folder).getChildFile (name + ".png");
    file.deleteFile();
    juce::FileOutputStream stream (file);
    juce::PNGImageFormat().writeImageToStream (c.createComponentSnapshot (c.getLocalBounds(), true, 2.0f), stream);
}

double wavSeconds (const juce::File& file)
{
    const std::unique_ptr<juce::AudioFormatReader> reader { juce::WavAudioFormat().createReaderFor (file.createInputStream().release(), true) };
    return reader != nullptr ? (double) reader->lengthInSamples / reader->sampleRate : -1.0;
}

/** ワーカーを外から強制終了する（POSIX のみ）。 */
void killWorker (const juce::File& instanceFolder)
{
    juce::ChildProcess pkill;
    pkill.start (juce::StringArray { "pkill", "-KILL", "-f", instanceFolder.getFileName() });
    pkill.waitForProcessToFinish (3000);
}

void testCapture()
{
    std::cout << "capture" << std::endl;
    PythoScopeProcessor p;
    p.setPlayConfigDetails (2, 2, 48000, 512);
    p.prepareToPlay (48000, 512);
    const auto folder = p.engine.getInstanceFolder();

    check (p.capture.writeRecent (folder.getChildFile ("none.wav"), 10).failed(), "no audio yet is an error");
    check (play (p, 3), "output is bit-identical to input");
    check (p.capture.getDroppedSamples() == 0, "no samples dropped");
    check (eventually ([&] { return std::abs (p.capture.getAvailableSeconds() - 3.0) < 0.02; }), "history holds what was played");

    juce::AudioBuffer<float> silence (2, 512);
    silence.clear();
    juce::MidiBuffer midi;
    for (int i = 0; i < 50; ++i)
        p.processBlock (silence, midi);
    juce::Thread::sleep (50);
    check (std::abs (p.capture.getAvailableSeconds() - 3.0) < 0.02, "silence after stop does not push audio out");

    p.prepareToPlay (48000, 512);
    check (p.capture.getAvailableSeconds() > 2.9, "re-prepare with same settings keeps history");

    play (p, 34);
    const auto wav = folder.getChildFile ("recent.wav");
    check (p.capture.writeRecent (wav, 30).wasOk() && std::abs (wavSeconds (wav) - 30.0) < 0.01, "ring buffer wraps at 30 s");

    // 長い時間を選ぶと、今ある 30 秒を残したまま伸びる
    {
        const auto samplesOf = [] (const juce::File& file)
        {
            const std::unique_ptr<juce::AudioFormatReader> reader { juce::WavAudioFormat().createReaderFor (file.createInputStream().release(), true) };
            juce::AudioBuffer<float> samples (2, (int) reader->lengthInSamples);
            reader->read (&samples, 0, samples.getNumSamples(), 0, true, true);
            return samples;
        };
        const auto sameTail = [] (const juce::AudioBuffer<float>& a, int endA, const juce::AudioBuffer<float>& b, int endB, int n)
        {
            for (int ch = 0; ch < 2; ++ch)
                if (std::memcmp (a.getReadPointer (ch, endA - n), b.getReadPointer (ch, endB - n), (size_t) n * sizeof (float)) != 0)
                    return false;
            return true;
        };

        const auto before = samplesOf (wav);
        p.setCaptureSeconds (300);
        const auto grownFile = folder.getChildFile ("grown.wav");
        p.capture.writeRecent (grownFile, 300);
        const auto grown = samplesOf (grownFile);
        check (grown.getNumSamples() == before.getNumSamples()
                   && sameTail (grown, grown.getNumSamples(), before, before.getNumSamples(), before.getNumSamples()), "growing the history keeps the audio in order");

        play (p, 10);
        check (eventually ([&] { return std::abs (p.capture.getAvailableSeconds() - 40.0) < 0.02; }), "history continues past 30 s");
        p.setCaptureSeconds (10);
        p.setCaptureSeconds (300);
        check (p.capture.getAvailableSeconds() > 39.9, "choosing a shorter time does not discard history");
        p.capture.writeRecent (grownFile, 300);
        const auto longer = samplesOf (grownFile);
        const auto added = longer.getNumSamples() - before.getNumSamples();
        check (sameTail (longer, longer.getNumSamples() - added, before, before.getNumSamples(), before.getNumSamples()), "old audio is followed by the new audio");

        // 300 秒でも一周して、最新の部分が残る
        p.setNonRealtime (true);
        juce::AudioBuffer<float> ramp (2, 48000);
        for (int second = 0; second < 310; ++second)
        {
            for (int ch = 0; ch < 2; ++ch)
                juce::FloatVectorOperations::fill (ramp.getWritePointer (ch), (float) (second + 1) / 1000.0f, 48000);
            p.processBlock (ramp, midi);
        }
        p.setNonRealtime (false);
        juce::Thread::sleep (100);
        p.capture.writeRecent (grownFile, 300);
        const auto full = samplesOf (grownFile);
        check (full.getNumSamples() == 300 * 48000 && juce::approximatelyEqual (full.getSample (0, 0), 0.011f)
                   && juce::approximatelyEqual (full.getSample (1, full.getNumSamples() - 1), 0.310f), "ring buffer wraps at 300 s");
        grownFile.deleteFile();
    }

    // 解析側の上限を超える高いサンプルレートでは、最新の部分だけを残す
    {
        PythoScopeProcessor q;
        q.setCaptureSeconds (300);
        q.setPlayConfigDetails (2, 2, 192000, 512);
        q.prepareToPlay (192000, 512);
        q.setNonRealtime (true);
        juce::AudioBuffer<float> second (2, 192000);
        for (int ch = 0; ch < 2; ++ch)
            juce::FloatVectorOperations::fill (second.getWritePointer (ch), 0.1f, 192000);
        for (int i = 0; i < 160; ++i)
            q.processBlock (second, midi);
        check (eventually ([&] { return std::abs (q.capture.getAvailableSeconds() - 30.0e6 / 192000.0) < 0.001; }), "history stays within the analysis limit at 192 kHz");
    }

    check (p.startRecording().wasOk(), "recording starts");
    play (p, 2);
    p.stopRecording();
    check (std::abs (wavSeconds (p.getRecordingFile()) - 2.0) < 0.02, "recording has the right length");

    // 録音開始の直前に届いた音は、履歴には残り録音には入らない
    {
        PythoScopeProcessor q;
        q.setPlayConfigDetails (2, 2, 48000, 512);
        q.prepareToPlay (48000, 512);
        juce::AudioBuffer<float> tone (2, 512);
        for (int i = 0; i < 512; ++i)
            for (int ch = 0; ch < 2; ++ch)
                tone.setSample (ch, i, 0.1f);
        for (int i = 0; i < 90; ++i)
            q.processBlock (tone, midi);
        q.startRecording();
        q.stopRecording();
        check (std::abs (q.capture.getAvailableSeconds() - 90 * 512 / 48000.0) < 0.001, "starting a recording keeps live history");
        check (wavSeconds (q.getRecordingFile()) < 0.001, "audio before the start is not recorded");
    }

    // オフライン書き出し: 休みなく流しても欠けない
    // 実時間の再生を模した上の play() は、PC の負荷が高いと欠けることがあるため、ここからの増分だけを見る
    const auto droppedBefore = p.capture.getDroppedSamples();
    p.setNonRealtime (true);
    p.startRecording();
    for (int i = 0; i < 48000 * 20 / 512; ++i)
        p.processBlock (silence, midi);
    p.stopRecording();
    check (p.capture.getDroppedSamples() == droppedBefore, "offline render is not dropped");
    std::cout << "        dropped before the offline render: " << droppedBefore << std::endl;
    check (std::abs (wavSeconds (p.getRecordingFile()) - 20.0) < 0.001, "offline recording has the right length");

    // キャプチャスレッドが追いつかず、FIFO（2 秒）が必ず満杯になる場合
    juce::AudioBuffer<float> burst (2, 48000 * 5);
    burst.clear();
    p.startRecording();
    p.processBlock (burst, midi);
    p.stopRecording();
    check (p.capture.getDroppedSamples() == droppedBefore && std::abs (wavSeconds (p.getRecordingFile()) - 5.0) < 0.001, "offline render waits while the FIFO is full");
    p.setNonRealtime (false);

    p.prepareToPlay (96000, 512);
    check (p.capture.getAvailableSeconds() < 0.001, "sample rate change clears history");

    juce::MemoryBlock state;
    p.setCaptureSeconds (300);
    p.getStateInformation (state);
    PythoScopeProcessor other;
    other.setStateInformation (state.getData(), (int) state.getSize());
    check (other.getCaptureSeconds() == 300, "state round trip");
    other.setStateInformation ("garbage", 7);
}

void testAnalysis()
{
    std::cout << "analysis" << std::endl;
    juce::File folder;
    {
        PythoScopeProcessor p;
        folder = p.engine.getInstanceFolder();
        p.setPlayConfigDetails (2, 2, 48000, 512);
        p.prepareToPlay (48000, 512);
        std::unique_ptr<juce::AudioProcessorEditor> editor (p.createEditor());
        pump (100);
        screenshot (*editor, "1_start");

        p.engine.analyseLive ("phase", 10);
        check (waitUntilDone (p.engine).state == AnalysisEngine::State::failed, "analysis without audio reports an error");
        check (! p.engine.getStatus().workerFailed, "and does not blame the worker");

        play (p, 12);

        p.engine.analyseLive ("phase", 10);
        p.engine.analyseLive ("loudness", 10); // 実行中の二度押しは無視される
        pump (60);
        screenshot (*editor, "2_busy");
        auto status = waitUntilDone (p.engine);
        check (status.state == AnalysisEngine::State::finished, "phase analysis finishes " + status.message);
        check (status.report != nullptr && status.report->analysisType == "phase" && status.report->plot.isValid(), "phase plot arrives");
        check (status.report != nullptr && ! status.report->issues.empty() && status.report->issues[0].severity == "critical", "inverted low band is critical");
        pump (150);
        screenshot (*editor, "3_phase");

        const auto started = juce::Time::getMillisecondCounterHiRes();
        p.engine.analyseLive ("loudness", 10);
        status = waitUntilDone (p.engine);
        check (status.state == AnalysisEngine::State::finished && status.report->analysisType == "loudness", "loudness analysis finishes");
        std::cout << "        warm analysis took " << juce::roundToInt (juce::Time::getMillisecondCounterHiRes() - started) << " ms" << std::endl;
        pump (150);
        screenshot (*editor, "4_loudness");

        for (const auto* type : { "spectrum", "musical" })
        {
            p.engine.analyseLive (type, 10);
            status = waitUntilDone (p.engine);
            check (status.state == AnalysisEngine::State::finished && status.report->plot.isValid() && ! status.report->issues.empty(),
                   juce::String (type) + " analysis finishes " + status.message);
            pump (150);
            screenshot (*editor, juce::String ("4_") + type);
        }

        // いちばん長い 300 秒を、選び直してから最後まで解析する
        {
            p.setCaptureSeconds (300);
            editor.reset();
            editor.reset (p.createEditor());
            p.setNonRealtime (true);
            juce::AudioBuffer<float> second (2, 48000);
            juce::MidiBuffer midi;
            for (int i = 0; i < 48000; ++i)
                for (int ch = 0; ch < 2; ++ch)
                    second.setSample (ch, i, 0.2f * (float) std::sin (juce::MathConstants<double>::twoPi * 440.0 * i / 48000.0));
            for (int i = 0; i < 300; ++i)
                p.processBlock (second, midi);
            p.setNonRealtime (false);
            check (eventually ([&] { return p.capture.getAvailableSeconds() > 299.9; }), "300 s are available");

            const auto longStarted = juce::Time::getMillisecondCounterHiRes();
            p.engine.analyseLive ("loudness", p.getCaptureSeconds());
            status = waitUntilDone (p.engine);
            check (status.state == AnalysisEngine::State::finished && status.report->plot.isValid(), "300 s analysis finishes " + status.message);
            std::cout << "        300 s analysis took " << juce::roundToInt (juce::Time::getMillisecondCounterHiRes() - longStarted) << " ms" << std::endl;
            pump (150);
            screenshot (*editor, "4_loudness_300s");
        }

        // libsndfile では読めない形式を、FFmpeg で読む
        if (const auto media = juce::File (juce::SystemStats::getEnvironmentVariable ("PYTHOSCOPE_TEST_MEDIA", {})); media.existsAsFile())
        {
            p.selectedFile = media;
            p.source = AnalysisEngine::Source::file;
            for (const auto* type : { "loudness", "media" })
            {
                p.engine.analyseFile (type, media, media.getFileName());
                status = waitUntilDone (p.engine);
                check (status.state == AnalysisEngine::State::finished && status.report->plot.isValid(),
                       juce::String (type) + " analysis of a file read by FFmpeg " + status.message);
            }
            pump (150);
            screenshot (*editor, "4_media");
            p.source = AnalysisEngine::Source::live;
        }

        for (auto* child : editor->getChildren())
        {
            if (auto* about = dynamic_cast<AboutView*> (child))
            {
                about->setVisible (true);
                pump (50);
                screenshot (*editor, "7_about");
                about->setVisible (false);
            }
        }

        // 日本語と空白を含むパス、壊れたファイル
        const auto user = juce::File::createTempFile ("").getSiblingFile (ja ("日本語 テスト.wav"));
        p.capture.writeRecent (user, 5);
        p.engine.analyseFile ("phase", user, user.getFileName());
        check (waitUntilDone (p.engine).state == AnalysisEngine::State::finished, "file with Japanese path");
        user.replaceWithText ("broken");
        p.engine.rerun();
        status = waitUntilDone (p.engine);
        check (status.state == AnalysisEngine::State::failed && ! status.workerFailed && status.message.isNotEmpty(), "broken file reports an error");
        check (user.existsAsFile(), "user's file is never deleted");
        user.deleteFile();
        p.engine.rerun();
        check (waitUntilDone (p.engine).state == AnalysisEngine::State::failed, "missing file reports an error");

        p.engine.analyseLive ("phase", 10);
        p.engine.cancel();
        check (waitUntilDone (p.engine).state == AnalysisEngine::State::idle, "cancel returns to idle");

       #if ! JUCE_WINDOWS
        killWorker (folder);
        pump (600);
        status = p.engine.getStatus();
        check (status.state == AnalysisEngine::State::failed && status.workerFailed, "worker crash while idle is reported");
        pump (100);
        screenshot (*editor, "5_worker_crash");
        p.engine.restartWorker();
        check (waitUntilDone (p.engine).state == AnalysisEngine::State::idle, "restart button works");

        p.engine.analyseLive ("phase", 10);
        killWorker (folder);
        status = waitUntilDone (p.engine);
        check (status.state == AnalysisEngine::State::failed && status.workerFailed, "worker crash during analysis is reported");
        p.engine.restartWorker();
        waitUntilDone (p.engine);
       #endif

        p.engine.setAnalysisTimeout (1);
        p.engine.analyseLive ("phase", 10);
        status = waitUntilDone (p.engine);
        check (status.state == AnalysisEngine::State::failed && status.workerFailed, "timeout is reported");
        p.engine.setAnalysisTimeout (60000);
        p.engine.analyseLive ("phase", 10);
        check (waitUntilDone (p.engine).state == AnalysisEngine::State::finished, "next analysis restarts the worker by itself");

        // 画面を閉じて開き直しても結果が残る
        editor.reset();
        editor.reset (p.createEditor());
        pump (100);
        editor->setSize (820, 620);
        screenshot (*editor, "6_minimum_size");
        check (p.engine.getStatus().report != nullptr, "result survives reopening the editor");

        // 解析中にプラグインを外しても固まらない
        p.engine.analyseLive ("loudness", 10);
        p.startRecording();
        play (p, 0.5);
    }
    check (! folder.exists(), "temporary files are removed");
}
/** 商品画像用の画面。300 秒を選び、曲のように音量が変わるテスト音声を最後まで解析する。 */
void captureProductScreens()
{
    PythoScopeProcessor p;
    p.setPlayConfigDetails (2, 2, 48000, 512);
    p.prepareToPlay (48000, 512);
    p.setCaptureSeconds (300);
    std::unique_ptr<juce::AudioProcessorEditor> editor (p.createEditor());

    const float sections[] = { 0.45f, 0.7f, 1.0f, 0.6f, 0.75f, 1.0f, 0.35f, 1.0f, 1.0f, 0.5f }; // 30 秒ずつ
    juce::AudioBuffer<float> buffer (2, 512);
    juce::MidiBuffer midi;
    juce::Random random (1);
    p.setNonRealtime (true);
    for (int position = 0; position < 301 * 48000; position += 512)
    {
        for (int i = 0; i < 512; ++i)
        {
            const auto t = (position + i) / 48000.0;
            const auto gain = sections[juce::jmin (9, (int) (t / 30.0))];
            const auto low = 0.35f * (float) std::sin (juce::MathConstants<double>::twoPi * 60.0 * t);
            const auto noise = (random.nextFloat() - 0.5f) * (float) std::exp (-10.0 * std::fmod (t, 0.5));
            const auto pad = 0.25f * (float) std::sin (juce::MathConstants<double>::twoPi * 440.0 * t);
            buffer.setSample (0, i, gain * (pad + noise + low));
            buffer.setSample (1, i, gain * (pad + noise * 0.6f - low));
        }
        p.processBlock (buffer, midi);
    }
    p.setNonRealtime (false);
    check (eventually ([&] { return p.capture.getAvailableSeconds() > 299.9; }), "300 s are available");

    for (const auto* type : { "phase", "loudness", "spectrum", "musical" })
    {
        p.engine.analyseLive (type, p.getCaptureSeconds());
        const auto status = waitUntilDone (p.engine);
        check (status.state == AnalysisEngine::State::finished && status.report->plot.isValid(), juce::String (type) + " " + status.message);
        pump (300);
        screenshot (*editor, juce::String ("booth_") + type);
    }
}
}

int main()
{
    const juce::ScopedJuceInitialiser_GUI gui;
    std::cout << "backend: " << BackendLocator::find().command.joinIntoString (" ") << std::endl;
    captureProductScreens();
    std::cout << (failures == 0 ? "all passed" : juce::String (failures) + " failed") << std::endl;
    return failures == 0 ? 0 : 1;
}

#pragma once

#include "AnalysisEngine.h"
#include <juce_audio_processors/juce_audio_processors.h>

class PythoScopeProcessor final : public juce::AudioProcessor
{
public:
    PythoScopeProcessor();
    ~PythoScopeProcessor() override;

    void prepareToPlay (double sampleRate, int samplesPerBlock) override;
    void releaseResources() override {}
    bool isBusesLayoutSupported (const BusesLayout&) const override;
    using AudioProcessor::processBlock;
    void processBlock (juce::AudioBuffer<float>&, juce::MidiBuffer&) override;

    juce::AudioProcessorEditor* createEditor() override;
    bool hasEditor() const override { return true; }

    const juce::String getName() const override { return "K-Pytho Scope"; }
    bool acceptsMidi() const override { return false; }
    bool producesMidi() const override { return false; }
    double getTailLengthSeconds() const override { return 0.0; }

    int getNumPrograms() override { return 1; }
    int getCurrentProgram() override { return 0; }
    void setCurrentProgram (int) override {}
    const juce::String getProgramName (int) override { return {}; }
    void changeProgramName (int, const juce::String&) override {}

    void getStateInformation (juce::MemoryBlock&) override;
    void setStateInformation (const void*, int) override;

    /** 録音を始める・止める。止めた録音は次の解析の対象になる。 */
    juce::Result startRecording();
    void stopRecording();

    // 画面を閉じて開き直しても残る選択（メッセージスレッドで使う）
    AnalysisEngine::Source source = AnalysisEngine::Source::live;
    juce::File selectedFile;
    int getCaptureSeconds() const { return captureSeconds.load(); }
    void setCaptureSeconds (int seconds);

    juce::File getRecordingFile() const { return recordingFile; }

    CaptureManager capture;
    AnalysisEngine engine { capture };

private:
    std::atomic<int> captureSeconds { 20 };
    juce::File recordingFile;

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR (PythoScopeProcessor)
};

#include "PluginProcessor.h"
#include "PluginEditor.h"

PythoScopeProcessor::PythoScopeProcessor()
    : AudioProcessor (BusesProperties().withInput ("Input", juce::AudioChannelSet::stereo(), true)
                                       .withOutput ("Output", juce::AudioChannelSet::stereo(), true))
{
}

PythoScopeProcessor::~PythoScopeProcessor()
{
    // Windows では開いたままのファイルを消せないため、一時フォルダーの削除より先に閉じる
    capture.stopRecording();
}

bool PythoScopeProcessor::isBusesLayoutSupported (const BusesLayout& layouts) const
{
    const auto& in = layouts.getMainInputChannelSet();
    return in == layouts.getMainOutputChannelSet()
        && (in == juce::AudioChannelSet::stereo() || in == juce::AudioChannelSet::mono());
}

void PythoScopeProcessor::prepareToPlay (double sampleRate, int)
{
    capture.prepare (sampleRate, getTotalNumInputChannels());
}

void PythoScopeProcessor::processBlock (juce::AudioBuffer<float>& buffer, juce::MidiBuffer&)
{
    // 音声には一切手を加えない。コピーを FIFO に渡すだけ
    capture.push (buffer, getTotalNumInputChannels(), isNonRealtime());
}

juce::AudioProcessorEditor* PythoScopeProcessor::createEditor()
{
    return new PythoScopeEditor (*this);
}

juce::Result PythoScopeProcessor::startRecording()
{
    const auto file = engine.getInstanceFolder().getChildFile ("recording_" + juce::Uuid().toString() + ".wav");
    const auto result = capture.startRecording (file);

    if (result.wasOk())
    {
        if (recordingFile != juce::File())
            recordingFile.deleteFile();
        recordingFile = file;
        source = AnalysisEngine::Source::recording;
    }

    return result;
}

void PythoScopeProcessor::stopRecording()
{
    capture.stopRecording();
}

void PythoScopeProcessor::setCaptureSeconds (int seconds)
{
    captureSeconds = juce::jlimit (1, CaptureManager::maxHistorySeconds, seconds);
    capture.setHistorySeconds (captureSeconds.load());
}

void PythoScopeProcessor::getStateInformation (juce::MemoryBlock& destination)
{
    juce::ValueTree state ("PythoScope");
    state.setProperty ("captureSeconds", captureSeconds.load(), nullptr);
    juce::MemoryOutputStream stream (destination, false);
    state.writeToStream (stream);
}

void PythoScopeProcessor::setStateInformation (const void* data, int size)
{
    const auto state = juce::ValueTree::readFromData (data, (size_t) juce::jmax (0, size));
    if (state.hasType ("PythoScope"))
        setCaptureSeconds ((int) state.getProperty ("captureSeconds", 20));
}

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter()
{
    return new PythoScopeProcessor();
}

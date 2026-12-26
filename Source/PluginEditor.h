#pragma once

#include "PluginProcessor.h"
#include "Widgets.h"

/** 画面。配置は resized()、配色は Theme.h にまとめてある。 */
class PythoScopeEditor final : public juce::AudioProcessorEditor,
                               public juce::FileDragAndDropTarget,
                               private juce::Timer
{
public:
    explicit PythoScopeEditor (PythoScopeProcessor&);
    ~PythoScopeEditor() override;

    void paint (juce::Graphics&) override;
    void paintOverChildren (juce::Graphics&) override;
    void resized() override;

    bool isInterestedInFileDrag (const juce::StringArray&) override;
    void fileDragEnter (const juce::StringArray&, int, int) override { setDragging (true); }
    void fileDragExit (const juce::StringArray&) override            { setDragging (false); }
    void filesDropped (const juce::StringArray&, int, int) override;

private:
    struct Tool { const char* type; const char* label; bool needsFile; };
    static const std::vector<Tool>& getTools();

    void timerCallback() override;
    void refreshSource();
    void refreshStatus();
    bool canUse (const Tool&) const;
    void analyse (const juce::String& type);
    void toggleRecording();
    void chooseFile();
    void selectFile (const juce::File&);
    void showNotice (const juce::String&);
    void setDragging (bool);
    void updatePlotSize();

    PythoScopeProcessor& processor;
    PythoScopeLookAndFeel lookAndFeel;

    juce::TextButton liveButton, recordButton, fileButton, rerunButton, aboutButton;
    juce::ComboBox secondsBox;
    juce::Label sourceLabel;
    juce::OwnedArray<juce::TextButton> toolButtons;
    PlotView plot;
    MetricsView metrics;
    DiagnosticsView diagnostics;
    AboutView about;

    std::unique_ptr<juce::FileChooser> chooser;
    juce::String notice;
    juce::uint32 noticeUntil = 0;
    int shownRevision = -1;
    bool dragging = false;

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR (PythoScopeEditor)
};

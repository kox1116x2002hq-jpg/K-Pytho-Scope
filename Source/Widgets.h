#pragma once

#include "AnalysisEngine.h"
#include <juce_gui_basics/juce_gui_basics.h>

class PythoScopeLookAndFeel final : public juce::LookAndFeel_V4
{
public:
    PythoScopeLookAndFeel();
    void drawButtonBackground (juce::Graphics&, juce::Button&, const juce::Colour&, bool, bool) override;
    juce::Font getTextButtonFont (juce::TextButton&, int) override;
    juce::Font getComboBoxFont (juce::ComboBox&) override;
    juce::Font getPopupMenuFont() override;
};

/** グラフ画像。実行中はスピナー、エラー時はメッセージを重ねる。 */
class PlotView final : public juce::Component
{
public:
    PlotView();
    void setStatus (const AnalysisEngine::Status&);
    void advanceSpinner();
    void paint (juce::Graphics&) override;
    void resized() override;

    juce::TextButton cancelButton, restartButton;

private:
    AnalysisEngine::Status status;
    float spinnerAngle = 0;
};

/** 数値指標の一覧。 */
class MetricsView final : public juce::Component
{
public:
    void setReport (std::shared_ptr<const AnalysisEngine::Report>);
    void paint (juce::Graphics&) override;

private:
    std::shared_ptr<const AnalysisEngine::Report> report;
};

/** 問題点・重要度・改善案の一覧（画面下部）。 */
class DiagnosticsView final : public juce::Component
{
public:
    DiagnosticsView();
    void setReport (std::shared_ptr<const AnalysisEngine::Report>);
    void paint (juce::Graphics&) override;
    void resized() override;

private:
    struct List final : public juce::Component
    {
        void layoutFor (int width);
        void paint (juce::Graphics&) override;

        struct Row { AnalysisEngine::Issue issue; juce::TextLayout body; int y = 0, height = 0; };
        std::vector<Row> rows;
    };

    juce::Viewport viewport;
    List list;
    bool hasReport = false;
};

/** バージョン、使用ライブラリ、FFmpeg などの LGPL の告知。画面全体に重ねて表示する。 */
class AboutView final : public juce::Component
{
public:
    AboutView();
    void paint (juce::Graphics&) override;
    void resized() override;
    void mouseUp (const juce::MouseEvent&) override;

private:
    juce::Rectangle<int> getPanel() const;

    juce::TextButton closeButton;
    juce::TextEditor text;
    juce::ImageComponent vstLogo;
};

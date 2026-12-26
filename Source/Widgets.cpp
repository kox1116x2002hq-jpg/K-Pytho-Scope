#include "Widgets.h"
#include "Theme.h"
#include <BinaryData.h>
#include <cmath>

namespace
{
    void drawPanel (juce::Graphics& g, juce::Rectangle<int> area)
    {
        g.setColour (theme::panel);
        g.fillRoundedRectangle (area.toFloat(), theme::corner);
    }

    std::pair<juce::Colour, juce::String> describeSeverity (const juce::String& severity)
    {
        if (severity == "critical") return { theme::critical, ja ("重大") };
        if (severity == "warn")     return { theme::warn,     ja ("警告") };
        if (severity == "ok")       return { theme::ok,       ja ("良好") };
        return { theme::info, ja ("情報") };
    }
}

//==============================================================================
PythoScopeLookAndFeel::PythoScopeLookAndFeel()
{
    setColour (juce::ResizableWindow::backgroundColourId, theme::window);
    setColour (juce::TextButton::buttonColourId, theme::control);
    setColour (juce::TextButton::buttonOnColourId, theme::accent.withMultipliedBrightness (0.62f));
    setColour (juce::TextButton::textColourOffId, theme::text);
    setColour (juce::TextButton::textColourOnId, theme::text);
    setColour (juce::ComboBox::backgroundColourId, theme::control);
    setColour (juce::ComboBox::outlineColourId, juce::Colours::transparentBlack);
    setColour (juce::ComboBox::textColourId, theme::text);
    setColour (juce::ComboBox::arrowColourId, theme::textMuted);
    setColour (juce::PopupMenu::backgroundColourId, theme::control);
    setColour (juce::PopupMenu::textColourId, theme::text);
    setColour (juce::PopupMenu::highlightedBackgroundColourId, theme::accent.withMultipliedBrightness (0.62f));
    setColour (juce::Label::textColourId, theme::text);
    setColour (juce::ScrollBar::thumbColourId, theme::outline.brighter (0.2f));
}

void PythoScopeLookAndFeel::drawButtonBackground (juce::Graphics& g, juce::Button& button, const juce::Colour& colour,
                                                  bool highlighted, bool down)
{
    auto fill = colour;
    if (down)             fill = fill.darker (0.2f);
    else if (highlighted) fill = fill.brighter (0.12f);

    g.setColour (button.isEnabled() ? fill : fill.withMultipliedAlpha (0.4f));
    g.fillRoundedRectangle (button.getLocalBounds().toFloat(), theme::corner);

    if (button.hasKeyboardFocus (false))
    {
        g.setColour (theme::accent);
        g.drawRoundedRectangle (button.getLocalBounds().toFloat().reduced (0.75f), theme::corner, 1.5f);
    }
}

juce::Font PythoScopeLookAndFeel::getTextButtonFont (juce::TextButton&, int) { return theme::font (14.0f); }
juce::Font PythoScopeLookAndFeel::getComboBoxFont (juce::ComboBox&)          { return theme::font (14.0f); }
juce::Font PythoScopeLookAndFeel::getPopupMenuFont()                         { return theme::font (14.0f); }

//==============================================================================
PlotView::PlotView()
{
    cancelButton.setButtonText (ja ("キャンセル"));
    restartButton.setButtonText (ja ("解析プロセスを再起動"));
    addChildComponent (cancelButton);
    addChildComponent (restartButton);
}

void PlotView::setStatus (const AnalysisEngine::Status& newStatus)
{
    status = newStatus;
    cancelButton.setVisible (status.isBusy());
    cancelButton.setEnabled (status.state != AnalysisEngine::State::cancelling);
    restartButton.setVisible (status.state == AnalysisEngine::State::failed && status.workerFailed);
    repaint();
}

void PlotView::advanceSpinner()
{
    if (status.isBusy())
    {
        spinnerAngle = std::fmod (spinnerAngle + 0.35f, juce::MathConstants<float>::twoPi);
        repaint();
    }
}

void PlotView::resized()
{
    const auto button = getLocalBounds().withSizeKeepingCentre (200, 32).translated (0, 58);
    cancelButton.setBounds (button.withSizeKeepingCentre (120, 32));
    restartButton.setBounds (button);
}

void PlotView::paint (juce::Graphics& g)
{
    drawPanel (g, getLocalBounds());

    const auto hasPlot = status.report != nullptr && status.report->plot.isValid();
    const auto failed = status.state == AnalysisEngine::State::failed;

    if (hasPlot)
    {
        g.setOpacity (1.0f);
        g.setImageResamplingQuality (juce::Graphics::highResamplingQuality);
        g.drawImage (status.report->plot, getLocalBounds().reduced (theme::gap).toFloat(), juce::RectanglePlacement::centred);
    }

    if (status.isBusy() || failed)
    {
        if (hasPlot)
        {
            g.setColour (theme::panel.withAlpha (0.88f));
            g.fillRoundedRectangle (getLocalBounds().toFloat(), theme::corner);
        }

        const auto centre = getLocalBounds().getCentre().toFloat();

        if (status.isBusy())
        {
            juce::Path arc;
            arc.addCentredArc (centre.x, centre.y - 34.0f, 15.0f, 15.0f, spinnerAngle, 0.0f, 4.6f, true);
            g.setColour (theme::accent);
            g.strokePath (arc, juce::PathStrokeType (3.0f, juce::PathStrokeType::curved, juce::PathStrokeType::rounded));
        }

        g.setColour (theme::text);
        g.setFont (theme::font (15.0f));
        const auto area = failed ? getLocalBounds().withSizeKeepingCentre (juce::jmin (560, getWidth() - 40), 60).translated (0, -10)
                                 : getLocalBounds().withSizeKeepingCentre (getWidth() - 40, 24).translated (0, 8);
        g.drawFittedText (status.message, area, juce::Justification::centred, 3, 1.0f);
    }
    else if (! hasPlot)
    {
        g.setColour (theme::textMuted);
        g.setFont (theme::font (15.0f));
        g.drawFittedText (status.message.isNotEmpty() ? status.message
                                                      : ja ("DAWを再生してから、左の解析ボタンを押してください。\n音声ファイルをここにドロップして解析することもできます。"),
                          getLocalBounds().reduced (40), juce::Justification::centred, 3, 1.0f);
    }
}

//==============================================================================
void MetricsView::setReport (std::shared_ptr<const AnalysisEngine::Report> newReport)
{
    report = std::move (newReport);
    repaint();
}

void MetricsView::paint (juce::Graphics& g)
{
    drawPanel (g, getLocalBounds());
    auto area = getLocalBounds().reduced (14, 12);

    g.setColour (theme::text);
    g.setFont (theme::font (14.0f, true));
    g.drawText (ja ("測定値"), area.removeFromTop (20), juce::Justification::centredLeft);

    g.setFont (theme::font (12.0f));
    g.setColour (theme::textMuted);

    if (report == nullptr)
    {
        g.drawText (ja ("解析すると、ここに数値が表示されます。"), area.removeFromTop (24), juce::Justification::centredLeft);
        return;
    }

    g.drawText (report->sourceLabel, area.removeFromTop (18), juce::Justification::centredLeft, true);
    area.removeFromTop (4);

    if (report->metrics.empty())
        return;

    const auto rowHeight = juce::jlimit (24, 46, area.getHeight() / (int) report->metrics.size());

    for (const auto& metric : report->metrics)
    {
        auto row = area.removeFromTop (rowHeight);
        g.setColour (theme::outline);
        g.drawHorizontalLine (row.getY(), (float) row.getX(), (float) row.getRight());

        g.setColour (theme::textMuted);
        g.setFont (theme::font (12.0f));
        // コーデック名やタグのような長い文字は、数値より小さい文字で広く取る
        const auto isLongText = metric.unit.isEmpty() && metric.text.length() > 9;
        auto value = row.removeFromRight (isLongText ? 136 : 86);
        g.drawFittedText (metric.label, row, juce::Justification::centredLeft, 2, 0.85f);

        if (isLongText)
        {
            g.setColour (theme::text);
            g.drawFittedText (metric.text, value, juce::Justification::centredRight, 2, 0.75f);
            continue;
        }

        juce::AttributedString text;
        text.setJustification (juce::Justification::centredRight);
        text.append (metric.text, theme::font (17.0f), theme::text);
        if (metric.unit.isNotEmpty())
            text.append (" " + metric.unit, theme::font (11.0f), theme::textMuted);
        text.draw (g, value.toFloat());
    }
}

//==============================================================================
DiagnosticsView::DiagnosticsView()
{
    viewport.setViewedComponent (&list, false);
    viewport.setScrollBarsShown (true, false);
    addAndMakeVisible (viewport);
}

void DiagnosticsView::setReport (std::shared_ptr<const AnalysisEngine::Report> report)
{
    hasReport = report != nullptr;
    list.rows.clear();

    if (report != nullptr)
        for (const auto& issue : report->issues)
            list.rows.push_back ({ issue, {}, 0, 0 });

    viewport.setViewPosition (0, 0);
    resized();
    repaint();
}

void DiagnosticsView::resized()
{
    viewport.setBounds (getLocalBounds().reduced (14, 12).withTrimmedTop (24));
    list.layoutFor (viewport.getWidth() - viewport.getScrollBarThickness() - 4);
}

void DiagnosticsView::paint (juce::Graphics& g)
{
    drawPanel (g, getLocalBounds());
    auto area = getLocalBounds().reduced (14, 12);
    g.setColour (theme::text);
    g.setFont (theme::font (14.0f, true));
    g.drawText (ja ("診断と改善案"), area.removeFromTop (20), juce::Justification::centredLeft);

    if (! hasReport)
    {
        g.setColour (theme::textMuted);
        g.setFont (theme::font (13.0f));
        g.drawText (ja ("解析すると、見つかった問題と改善案がここに表示されます。"), area.removeFromTop (28), juce::Justification::centredLeft);
    }
}

void DiagnosticsView::List::layoutFor (int width)
{
    constexpr int badgeColumn = 62;
    int y = 0;

    for (auto& row : rows)
    {
        juce::AttributedString text;
        text.setLineSpacing (3.0f);
        text.append (row.issue.title + "\n", theme::font (15.0f, true), theme::text);
        text.append (row.issue.detail + "\n", theme::font (13.0f), theme::textMuted);
        text.append (ja ("改善案: ") + row.issue.advice, theme::font (13.0f), theme::text);
        row.body.createLayout (text, (float) juce::jmax (100, width - badgeColumn));
        row.y = y;
        row.height = (int) std::ceil (row.body.getHeight()) + 18;
        y += row.height;
    }

    setSize (juce::jmax (1, width), juce::jmax (1, y));
    repaint();
}

void DiagnosticsView::List::paint (juce::Graphics& g)
{
    for (const auto& row : rows)
    {
        if (row.y > 0)
        {
            g.setColour (theme::outline);
            g.drawHorizontalLine (row.y, 0.0f, (float) getWidth());
        }

        const auto [colour, name] = describeSeverity (row.issue.severity);
        const juce::Rectangle<float> badge (0.0f, (float) row.y + 9.0f, 46.0f, 20.0f);
        g.setColour (colour.withAlpha (0.2f));
        g.fillRoundedRectangle (badge, 4.0f);
        g.setColour (colour.brighter (0.25f));
        g.setFont (theme::font (12.0f, true));
        g.drawText (name, badge, juce::Justification::centred);

        row.body.draw (g, { 62.0f, (float) row.y + 8.0f, (float) getWidth() - 62.0f, (float) row.height });
    }
}

//==============================================================================
AboutView::AboutView()
{
    closeButton.setButtonText (ja ("閉じる"));
    closeButton.onClick = [this] { setVisible (false); };
    addAndMakeVisible (closeButton);

    // Steinberg の使用ガイドラインに従い、公式ロゴをそのまま表示する
    vstLogo.setImage (juce::ImageCache::getFromMemory (BinaryData::VST_Compatible_Logo_png, BinaryData::VST_Compatible_Logo_pngSize));
    addAndMakeVisible (vstLogo);

    text.setMultiLine (true);
    text.setReadOnly (true);
    text.setCaretVisible (false);
    text.setColour (juce::TextEditor::backgroundColourId, juce::Colours::transparentBlack);
    text.setColour (juce::TextEditor::outlineColourId, juce::Colours::transparentBlack);
    text.setColour (juce::TextEditor::focusedOutlineColourId, juce::Colours::transparentBlack);
    text.setColour (juce::TextEditor::shadowColourId, juce::Colours::transparentBlack);
    text.setLineSpacing (1.25f);
    addAndMakeVisible (text);

    const auto add = [this] (const juce::String& line, float size, juce::Colour colour, bool bold = false)
    {
        text.setFont (theme::font (size, bold));
        text.setColour (juce::TextEditor::textColourId, colour);
        text.insertTextAtCaret (line + "\n");
    };
    const auto heading = [&add] (const char* line) { add ("\n" + ja (line), 14.0f, theme::text, true); };
    const auto body = [&add] (const char* line)    { add (ja (line), 13.0f, theme::textMuted); };

    add ("K-Pytho Scope " PYTHOSCOPE_VERSION, 21.0f, theme::text, true);
    add (ja ("個人で開発しているプラグインです。"), 13.0f, theme::textMuted);

    heading ("FFmpeg について");
    body ("このソフトウェアは、FFmpeg プロジェクトのソフトウェアを GNU Lesser General Public License (LGPL) "
          "バージョン 2.1 以降にもとづいて使用しています。FFmpeg の著作権は FFmpeg の開発者にあり、制作者は所有していません。\n"
          "This software uses software from the FFmpeg project (https://ffmpeg.org) under the LGPL version 2.1 or later.");

    heading ("LGPL のソフトウェアとソースコード");
    body ("FFmpeg、libsndfile、LAME、mpg123、libquadmath（macOS 版のみ）を使用しています。"
          "対応するソースコードと FFmpeg のビルド設定は、K-Pytho Scope と同じ配布ページ（BOOTH）からダウンロードできます。\n"
          "これらは別のファイルとして入っているため、変更した版に差し替えられます。FFmpeg は K-Pytho Scope.vst3 の中の "
          "Contents/Resources/third_party_bin/ffmpeg にあります。");

    heading ("使用しているソフトウェア");
    body ("プラグイン: JUCE、VST® 3 SDK\n"
          "解析: Python、NumPy、SciPy、Matplotlib、python-soundfile、pyloudnorm、FFmpeg\n"
          "このほかの部品を含む一覧とライセンスの全文は、ダウンロードした zip の license フォルダーにあります。");

    heading ("商標");
    body ("VST is a registered trademark of Steinberg Media Technologies GmbH.\n"
          "FFmpeg は FFmpeg プロジェクトを始めた Fabrice Bellard の商標です。"
          "そのほかの名称は、それぞれの所有者の商標です。");

    text.moveCaretToTop (false);
}

juce::Rectangle<int> AboutView::getPanel() const
{
    return getLocalBounds().withSizeKeepingCentre (juce::jmin (700, getWidth() - 60), juce::jmin (580, getHeight() - 60));
}

void AboutView::resized()
{
    auto area = getPanel().reduced (20, 18);
    const auto footer = area.removeFromBottom (100);
    vstLogo.setBounds (footer.withWidth (107));
    closeButton.setBounds (footer.withSizeKeepingCentre (120, 34));
    area.removeFromBottom (theme::gap);
    text.setBounds (area);
}

void AboutView::paint (juce::Graphics& g)
{
    g.fillAll (theme::window.withAlpha (0.8f));
    drawPanel (g, getPanel());
}

void AboutView::mouseUp (const juce::MouseEvent& event)
{
    if (! getPanel().contains (event.getPosition()))
        setVisible (false);
}

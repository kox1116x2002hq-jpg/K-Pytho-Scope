#include "PluginEditor.h"
#include "Theme.h"

namespace
{
    const char* const audioPatterns = "*.wav;*.wave;*.w64;*.aif;*.aiff;*.aifc;*.caf;*.au;*.snd;*.flac;*.ogg;*.oga;*.opus;*.mp3;*.mp2;"
                                      "*.m4a;*.m4b;*.aac;*.wma;*.wv;*.ape;*.tta;*.tak;*.mpc;*.ac3;*.eac3;*.dts;*.dsf;*.amr;"
                                      "*.mp4;*.m4v;*.mov;*.mkv;*.mka;*.webm;*.avi;*.wmv;*.asf;*.flv;*.mpg;*.mpeg;*.ts";
}

const std::vector<PythoScopeEditor::Tool>& PythoScopeEditor::getTools()
{
    static const std::vector<Tool> tools {
        { "phase",    "位相・ステレオ",    false },
        { "loudness", "ラウドネス",        false },
        { "spectrum", "周波数バランス",    false },
        { "musical",  "テンポ・キー",      false },
        { "media",    "ファイル情報",      true },
    };
    return tools;
}

PythoScopeEditor::PythoScopeEditor (PythoScopeProcessor& p)
    : AudioProcessorEditor (p), processor (p)
{
    setLookAndFeel (&lookAndFeel);

    liveButton.setButtonText (ja ("再生中の音声"));
    liveButton.onClick = [this]
    {
        processor.source = AnalysisEngine::Source::live;
        refreshSource();
    };
    recordButton.onClick = [this] { toggleRecording(); };
    fileButton.setButtonText (ja ("ファイルを開く…"));
    fileButton.onClick = [this] { chooseFile(); };
    rerunButton.setButtonText (ja ("再実行"));
    rerunButton.setTooltip (ja ("同じ音声でもう一度解析します"));
    rerunButton.onClick = [this] { updatePlotSize(); processor.engine.rerun(); };

    for (const auto seconds : { 10, 20, 30, 60, 120, 180, 300 })
        secondsBox.addItem (ja ("直近 ") + juce::String (seconds) + ja (" 秒"), seconds);
    secondsBox.setSelectedId (processor.getCaptureSeconds(), juce::dontSendNotification);
    secondsBox.onChange = [this] { processor.setCaptureSeconds (secondsBox.getSelectedId()); };

    aboutButton.setButtonText (ja ("情報"));
    aboutButton.setTooltip (ja ("バージョンと、使用しているソフトウェアのライセンス"));
    aboutButton.onClick = [this] { about.setVisible (true); };

    sourceLabel.setFont (theme::font (13.0f));
    sourceLabel.setColour (juce::Label::textColourId, theme::textMuted);
    sourceLabel.setMinimumHorizontalScale (1.0f);

    for (auto* c : std::initializer_list<juce::Component*> { &liveButton, &secondsBox, &recordButton, &fileButton, &rerunButton,
                                                             &aboutButton, &sourceLabel, &plot, &metrics, &diagnostics })
        addAndMakeVisible (c);

    for (const auto& tool : getTools())
    {
        auto* button = toolButtons.add (new juce::TextButton (ja (tool.label)));
        if (tool.needsFile)
            button->setTooltip (ja ("「ファイルを開く」で選んだファイルの形式やタグを表示します"));
        button->onClick = [this, type = juce::String (tool.type)] { analyse (type); };
        addAndMakeVisible (button);
    }

    addChildComponent (about); // 必ず最後に追加し、ほかの部品の上に重ねる

    plot.cancelButton.onClick = [this] { processor.engine.cancel(); };
    plot.restartButton.onClick = [this] { processor.engine.restartWorker(); };

    setResizable (true, true);
    setResizeLimits (820, 620, 1920, 1440);
    setSize (1040, 760);

    refreshSource();
    refreshStatus();
    startTimerHz (20);

    // DAW のプラグインスキャンでは画面を開かないので、余計なプロセスは起動しない
    processor.engine.warmUp();
}

PythoScopeEditor::~PythoScopeEditor()
{
    stopTimer();
    setLookAndFeel (nullptr);
}

void PythoScopeEditor::paint (juce::Graphics& g)
{
    g.fillAll (theme::window);
    auto header = getLocalBounds().reduced (theme::gap * 3 / 2, theme::gap).removeFromTop (34);
    g.setColour (theme::text);
    g.setFont (theme::font (19.0f, true));
    g.drawText ("K-Pytho Scope", header, juce::Justification::centredLeft);
}

void PythoScopeEditor::paintOverChildren (juce::Graphics& g)
{
    if (dragging)
    {
        g.fillAll (theme::window.withAlpha (0.75f));
        g.setColour (theme::accent);
        g.drawRoundedRectangle (getLocalBounds().toFloat().reduced (8.0f), theme::corner, 2.0f);
        g.setColour (theme::text);
        g.setFont (theme::font (18.0f));
        g.drawText (ja ("ドロップして読み込む"), getLocalBounds(), juce::Justification::centred);
    }
}

void PythoScopeEditor::resized()
{
    constexpr auto gap = theme::gap;
    auto area = getLocalBounds().reduced (gap * 3 / 2, gap);

    auto header = area.removeFromTop (34);
    header.removeFromLeft (150);
    liveButton.setBounds (header.removeFromLeft (112));
    header.removeFromLeft (4);
    secondsBox.setBounds (header.removeFromLeft (106));
    header.removeFromLeft (gap);
    recordButton.setBounds (header.removeFromLeft (104));
    header.removeFromLeft (gap);
    fileButton.setBounds (header.removeFromLeft (126));
    header.removeFromLeft (gap);
    aboutButton.setBounds (header.removeFromRight (60));
    header.removeFromRight (gap);
    sourceLabel.setBounds (header);
    about.setBounds (getLocalBounds());

    area.removeFromTop (gap);
    diagnostics.setBounds (area.removeFromBottom (juce::jlimit (170, 320, area.getHeight() * 30 / 100)));
    area.removeFromBottom (gap);

    auto left = area.removeFromLeft (160);
    for (auto* button : toolButtons)
    {
        button->setBounds (left.removeFromTop (44));
        left.removeFromTop (8);
    }
    rerunButton.setBounds (left.removeFromBottom (34));

    area.removeFromLeft (gap);
    metrics.setBounds (area.removeFromRight (236));
    area.removeFromRight (gap);
    plot.setBounds (area);
    updatePlotSize();
}

void PythoScopeEditor::updatePlotSize()
{
    // Windows ではホストの拡大率と画面の拡大率に同じ DPI が現れるため、掛け合わせずに大きい方を使う
    const auto componentScale = juce::Component::getApproximateScaleFactorForComponent (this);
    const auto* display = juce::Desktop::getInstance().getDisplays().getDisplayForRect (getScreenBounds());
    const auto displayScale = display != nullptr ? (float) display->scale : 1.0f;
    const auto area = plot.getLocalBounds().reduced (theme::gap);
    processor.engine.setPlotSize (area.getWidth(), area.getHeight(),
                                  juce::jlimit (1.0f, 3.0f, juce::jmax (componentScale, displayScale)));
}

//==============================================================================
void PythoScopeEditor::timerCallback()
{
    refreshSource();
    refreshStatus();
    plot.advanceSpinner();
    updatePlotSize(); // 倍率の違うモニタへ移動しても resized() は呼ばれないため、ここで追従する
}

bool PythoScopeEditor::canUse (const Tool& tool) const
{
    return ! tool.needsFile || processor.source == AnalysisEngine::Source::file;
}

void PythoScopeEditor::refreshStatus()
{
    const auto status = processor.engine.getStatus();
    const auto recording = processor.capture.isRecording();

    for (int i = 0; i < toolButtons.size(); ++i)
    {
        const auto& tool = getTools()[(size_t) i];
        toolButtons[i]->setEnabled (canUse (tool) && ! status.isBusy() && ! recording);
        toolButtons[i]->setToggleState (status.analysisType == tool.type, juce::dontSendNotification);
    }
    rerunButton.setEnabled (status.canRerun && ! status.isBusy() && ! recording);

    if (status.revision == shownRevision)
        return;

    shownRevision = status.revision;
    plot.setStatus (status);
    metrics.setReport (status.report);
    diagnostics.setReport (status.report);
}

void PythoScopeEditor::refreshSource()
{
    using Source = AnalysisEngine::Source;
    const auto recording = processor.capture.isRecording();
    const auto source = processor.source;

    liveButton.setToggleState (source == Source::live, juce::dontSendNotification);
    recordButton.setToggleState (source == Source::recording && ! recording, juce::dontSendNotification);
    fileButton.setToggleState (source == Source::file, juce::dontSendNotification);
    recordButton.setButtonText (recording ? ja ("■ 停止") : ja ("● 録音"));
    recordButton.setColour (juce::TextButton::buttonColourId, recording ? theme::critical.withMultipliedBrightness (0.65f) : theme::control);
    liveButton.setEnabled (! recording);
    fileButton.setEnabled (! recording);

    const auto seconds = [] (double s) { return juce::String (s, 1) + ja (" 秒"); };
    juce::String text;

    if (notice.isNotEmpty() && (juce::int32) (noticeUntil - juce::Time::getMillisecondCounter()) > 0)
        text = notice;
    else if (recording)
        text = ja ("録音中 ") + seconds (processor.capture.getRecordedSeconds());
    else if (source == Source::recording)
        text = ja ("対象: 録音した音声 ") + seconds (processor.capture.getRecordedSeconds());
    else if (source == Source::file)
        text = ja ("対象: ") + processor.selectedFile.getFileName();
    else if (const auto available = processor.capture.getAvailableSeconds(); available < 0.05)
        text = ja ("音声の入力を待っています");
    else
        text = ja ("対象: 直近 ") + seconds (juce::jmin (available, (double) processor.getCaptureSeconds()));

    sourceLabel.setText (text, juce::dontSendNotification);
    sourceLabel.setTooltip (text);
}

void PythoScopeEditor::analyse (const juce::String& type)
{
    updatePlotSize();
    auto& engine = processor.engine;

    switch (processor.source)
    {
        case AnalysisEngine::Source::live:
            engine.analyseLive (type, processor.getCaptureSeconds());
            break;
        case AnalysisEngine::Source::recording:
            engine.analyseFile (type, processor.getRecordingFile(), ja ("録音した音声"));
            break;
        case AnalysisEngine::Source::file:
            engine.analyseFile (type, processor.selectedFile, processor.selectedFile.getFileName());
            break;
    }

    refreshStatus();
}

void PythoScopeEditor::toggleRecording()
{
    if (processor.capture.isRecording())
        processor.stopRecording();
    else if (const auto result = processor.startRecording(); result.failed())
        showNotice (result.getErrorMessage());

    refreshSource();
    refreshStatus();
}

void PythoScopeEditor::chooseFile()
{
    chooser = std::make_unique<juce::FileChooser> (ja ("解析する音声ファイルを選択"),
                                                   processor.selectedFile.getParentDirectory(), audioPatterns);
    chooser->launchAsync (juce::FileBrowserComponent::openMode | juce::FileBrowserComponent::canSelectFiles,
                          [safe = juce::Component::SafePointer (this)] (const juce::FileChooser& fc)
                          {
                              if (safe != nullptr && fc.getResult().existsAsFile())
                                  safe->selectFile (fc.getResult());
                          });
}

void PythoScopeEditor::selectFile (const juce::File& file)
{
    processor.selectedFile = file;
    processor.source = AnalysisEngine::Source::file;
    refreshSource();
}

void PythoScopeEditor::showNotice (const juce::String& text)
{
    notice = text;
    noticeUntil = juce::Time::getMillisecondCounter() + 6000;
}

bool PythoScopeEditor::isInterestedInFileDrag (const juce::StringArray& files)
{
    return files.size() == 1 && ! processor.capture.isRecording()
        && juce::WildcardFileFilter (audioPatterns, {}, {}).isFileSuitable (juce::File (files[0]));
}

void PythoScopeEditor::filesDropped (const juce::StringArray& files, int, int)
{
    setDragging (false);
    selectFile (juce::File (files[0]));
}

void PythoScopeEditor::setDragging (bool shouldShow)
{
    dragging = shouldShow;
    repaint();
}

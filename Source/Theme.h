#pragma once

#include <juce_gui_basics/juce_gui_basics.h>

/** 配色と寸法。グラフの配色は backend/plotting/theme.json にある。 */
namespace theme
{
    const juce::Colour window      { 0xff101010 };
    const juce::Colour panel       { 0xff191919 };
    const juce::Colour control     { 0xff2a2a2a };
    const juce::Colour outline     { 0xff363636 };
    const juce::Colour text        { 0xffefefef };
    const juce::Colour textMuted   { 0xff9c9c9c };
    const juce::Colour accent      { 0xff338ced };
    const juce::Colour critical    { 0xffeb6263 };
    const juce::Colour warn        { 0xffd28e05 };
    const juce::Colour info        { 0xff338ced };
    const juce::Colour ok          { 0xff0aac23 };

    constexpr float corner = 6.0f;
    constexpr int gap = 10;

    /** 日本語を確実に表示できる OS 標準フォント。

        書体名とスタイル名を直接指定する。LookAndFeel の既定書体は、既定の LookAndFeel に
        設定したものしか文字の描画に使われない。また Hiragino Sans には "Regular" / "Bold" が
        なく W0〜W9 なので、juce::Font::bold では意図した太さにならない。
    */
    inline juce::Font font (float height, bool bold = false)
    {
       #if JUCE_MAC
        return juce::Font { juce::FontOptions { "Hiragino Sans", bold ? "W6" : "W3", height } };
       #elif JUCE_WINDOWS
        return juce::Font { juce::FontOptions { "Yu Gothic UI", bold ? "Bold" : "Regular", height } };
       #else
        return juce::Font { juce::FontOptions { "Noto Sans CJK JP", bold ? "Bold" : "Regular", height } };
       #endif
    }
}

/** ソース中の日本語リテラル（UTF-8）を juce::String にする。 */
inline juce::String ja (const char* utf8) { return juce::String::fromUTF8 (utf8); }

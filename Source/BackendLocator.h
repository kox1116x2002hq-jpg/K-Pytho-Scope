#pragma once

#include <juce_core/juce_core.h>

/** Python バックエンドの起動コマンドを探す。

    優先順位:
      1. 環境変数 PYTHOSCOPE_BACKEND / PYTHOSCOPE_PYTHON（開発用）
      2. 設定ファイル settings.json の backend_path / python_path
      3. K-Pytho Scope.vst3 の中の Contents/Resources/backend、または K-Pytho Scope.vst3 と同じ階層の backend
      4. ユーザーのアプリケーションデータ内の K-Pytho Scope/backend
*/
namespace BackendLocator
{
    struct Backend
    {
        juce::StringArray command;
        juce::String error;
    };

    Backend find();

    /** settings.json などを置くフォルダー。 */
    juce::File getUserDataFolder();
}

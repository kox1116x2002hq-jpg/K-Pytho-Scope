#!/bin/bash
# 配布用 zip を展開し、利用者と同じ状態で検証する（Windows は Git Bash で動かす）
# 使い方: scripts/test_package.sh <zip> <PythoScopeTests> [テストを起動するコマンド…]
#   スクリーンショットは PYTHOSCOPE_SCREENSHOT_DIR に保存される。
set -euo pipefail

zip="$1"; tests="$2"; shift 2
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

extract() {
  mkdir "$2"
  if [ "$(uname)" = Darwin ]; then ditto -xk "$1" "$2"; else 7z x -y "-o$(cygpath -w "$2")" "$1" > /dev/null; fi
}

# テストをプラグイン本体の隣に置き、中の解析プログラムを自分で見つけさせる
extract "$zip" "$work/tests"
binary="$(find "$work/tests/K-Pytho Scope/K-Pytho Scope.vst3/Contents" -maxdepth 2 -type f \( -path '*/MacOS/K-Pytho Scope' -o -name 'K-Pytho Scope.vst3' \))"
cp "$tests" "$(dirname "$binary")/"
unset PYTHOSCOPE_BACKEND PYTHOSCOPE_PYTHON PYTHOSCOPE_FFMPEG_DIR
# 同梱の FFmpeg が、LGPL の構成で動くこと
"$@" "$(dirname "$binary")/../Resources/third_party_bin/ffmpeg/ffmpeg" -hide_banner -L 2>&1 | grep 'GNU Lesser General Public'
media="$(cd "$(dirname "$0")/.." && pwd)/backend/tests/data/tone.m4a"
[ -f "$media" ]
export PYTHOSCOPE_TEST_MEDIA="$([ "$(uname)" = Darwin ] && echo "$media" || cygpath -w "$media")"
"$@" "$(dirname "$binary")/$(basename "$tests")"

# 手を加えていない方で、署名と DAW からの読み込みを確かめる
extract "$zip" "$work/plugin"
vst3="$work/plugin/K-Pytho Scope/K-Pytho Scope.vst3"
diff -r "$(dirname "$0")/../license" "$work/plugin/K-Pytho Scope/license"
curl -fsSL -o "$work/pluginval.zip" "https://github.com/Tracktion/pluginval/releases/latest/download/pluginval_$([ "$(uname)" = Darwin ] && echo macOS || echo Windows).zip"
extract "$work/pluginval.zip" "$work/pluginval"
if [ "$(uname)" = Darwin ]; then
  pluginval="$work/pluginval/pluginval.app/Contents/MacOS/pluginval"
else
  pluginval="$work/pluginval/pluginval.exe"; vst3="$(cygpath -w "$vst3")"
fi
"$@" "$pluginval" --strictness-level 10 --timeout-ms 120000 --validate-in-process --validate "$vst3"
if [ "$(uname)" = Darwin ]; then codesign --verify --deep --strict "$vst3"; fi

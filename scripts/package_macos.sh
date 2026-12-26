#!/bin/bash
# macOS の配布用 zip を作る。解析プログラムをプラグインの中へ入れ、全体を ad-hoc 署名する。
# 使い方: scripts/package_macos.sh <K-Pytho Scope.vst3> <backend> <ffmpeg> <出力する zip>
#   backend には arm64/pythoscope-worker と x86_64/pythoscope-worker を、
#   ffmpeg には scripts/build_ffmpeg.sh macos の出力を入れておく。
set -euo pipefail

min_os=12.3
root="$(cd "$(dirname "$0")/.." && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

package="$work/K-Pytho Scope"
vst3="$package/K-Pytho Scope.vst3"
mkdir "$package"
ditto "$1" "$vst3"
ditto "$2" "$vst3/Contents/Resources/backend"
ditto "$3" "$vst3/Contents/Resources/third_party_bin/ffmpeg"
cp -R "$root/packaging/README.txt" "$root/packaging/EULA.txt" "$root/packaging/VST_Compatible_Logo.png" "$root/license" "$package/"

list_binaries() { find "$1" -type f -print0 | xargs -0 file | grep Mach-O | grep -v 'for architecture' | cut -d: -f1; }

# 最低バージョンと CPU が想定どおりか確かめる（ライブラリの更新で変わることがある）
for cpu in arm64 x86_64; do
  list_binaries "$vst3/Contents/Resources/backend/$cpu" > "$work/$cpu.txt"
  [ -s "$work/$cpu.txt" ]
done
{
  list_binaries "$vst3/Contents/MacOS"
  list_binaries "$vst3/Contents/Resources/third_party_bin"
} > "$work/plugin.txt"
[ "$(wc -l < "$work/plugin.txt")" -eq 3 ]
failed=0
for list in arm64 x86_64 plugin; do
  while read -r file; do
    for cpu in $([ "$list" = plugin ] && echo arm64 x86_64 || echo "$list"); do
      if ! lipo -archs "$file" | grep -qw "$cpu"; then
        echo "CPU が違います: $file ($(lipo -archs "$file"))"; failed=1
      fi
    done
    while read -r version; do
      if [ "$(printf '%s\n' "$version" "$min_os" | sort -V | tail -1)" != "$min_os" ]; then
        echo "macOS $version 以降が必要です: $file"; failed=1
      fi
    done < <(otool -l "$file" | awk '/LC_BUILD_VERSION/{k="minos"} /LC_VERSION_MIN_MACOSX/{k="version"} k!="" && $1==k {print $2; k=""}')
  done < "$work/$list.txt"
done
[ "$failed" = 0 ]

# 中のファイルを先に、最後に全体を署名する
cat "$work/arm64.txt" "$work/x86_64.txt" | while read -r file; do
  codesign --force --sign - "$file" 2>&1 | grep -v 'replacing existing signature' || true
done
codesign --force --sign - "$vst3"
codesign --verify --deep --strict "$vst3"

# zip -r ではシンボリックリンクが失われて署名が壊れるため、ditto を使う
rm -f "$4"
ditto -c -k --keepParent "$package" "$4"

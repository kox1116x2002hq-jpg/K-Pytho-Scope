#!/bin/bash
# FFmpeg のソースから ffmpeg と ffprobe を作る。LGPL v2.1 の範囲だけを使い、
# --enable-gpl / --enable-nonfree / --enable-version3 は指定しない。
#
# 使い方: scripts/build_ffmpeg.sh <windows|macos|linux> <出力フォルダー> [FFmpeg のソース]
#   windows … Linux 上で MinGW-w64 を使って作る（apt install gcc-mingw-w64-x86-64）
#   macos   … Xcode の clang で、Apple Silicon / Intel 両対応を作る
#   linux   … 開発機でのテスト用
#   ソースを指定しないと、下のタグを GitHub の公式ミラーから取得する。
set -euo pipefail

tag=n9.1
commit=74e4393595cf2b5857f0da925c4e0dd74ea306e5

target="$1"
mkdir -p "$2"; out="$(cd "$2" && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

if [ $# -ge 3 ]; then
  cp -R "$3" "$work/FFmpeg"
else
  git -c advice.detachedHead=false clone -q --depth 1 -b "$tag" https://github.com/FFmpeg/FFmpeg "$work/FFmpeg"
  [ "$(git -C "$work/FFmpeg" rev-parse HEAD)" = "$commit" ]
fi

# 音声の読み込みに使うものだけを有効にする。映像の処理や通信の機能は入れない
decoders=aac,aac_latm,ac3,eac3,alac,als,amrnb,amrwb,ape,atrac1,atrac3,atrac3al,atrac3p,atrac3pal,cook,dca,dsd_lsbf,dsd_lsbf_planar,dsd_msbf,dsd_msbf_planar,flac,g722,g726,gsm,gsm_ms,mlp,mp1float,mp2float,mp3float,mp3adufloat,mpc7,mpc8,opus,shorten,speex,tak,truehd,tta,vorbis,wavpack,wmalossless,wmapro,wmav1,wmav2,wmavoice,'pcm_*','adpcm_*'
demuxers=aac,ac3,eac3,aiff,amr,ape,asf,au,avi,caf,dsf,dts,dtshd,flac,flv,iff,loas,matroska,mlp,mov,mp3,mpc,mpc8,mpegps,mpegts,ogg,shorten,tak,truehd,tta,w64,wav,wv
parsers=aac,aac_latm,ac3,amr,dca,flac,gsm,mlp,mpegaudio,opus,tak,vorbis
options=(
  --prefix=/usr/local
  --disable-everything --disable-autodetect --disable-network --disable-doc --disable-debug
  --disable-ffplay --disable-avdevice --disable-swscale --disable-x86asm
  --enable-static --disable-shared
  "--enable-decoder=$decoders" "--enable-demuxer=$demuxers" "--enable-parser=$parsers"
  --enable-encoder=pcm_f32le --enable-muxer=wav --enable-protocol=file
  --enable-filter=aresample,aformat,anull,atrim
)

build() { # <名前> <configure への追加の指定…>
  mkdir "$work/$1"
  (cd "$work/$1" && ../FFmpeg/configure "${options[@]}" "${@:2}" > configure.log \
    || { tail -30 configure.log ffbuild/config.log; exit 1; }
   grep -q '^License: LGPL version 2.1 or later$' configure.log
   make -j"$(getconf _NPROCESSORS_ONLN)" > make.log 2>&1 || { tail -30 make.log; exit 1; }
   grep '^#define FFMPEG_CONFIGURATION' config.h | cut -d'"' -f2 > configuration.txt)
}

case "$target" in
  windows)
    build windows --target-os=mingw32 --arch=x86_64 --cross-prefix=x86_64-w64-mingw32- --enable-w32threads --disable-pthreads --extra-ldflags=-static
    x86_64-w64-mingw32-strip -o "$out/ffmpeg.exe" "$work/windows/ffmpeg.exe"
    x86_64-w64-mingw32-strip -o "$out/ffprobe.exe" "$work/windows/ffprobe.exe"
    compiler="$(x86_64-w64-mingw32-gcc --version | head -1)" ;;
  macos)
    for cpu in arm64 x86_64; do
      build "$cpu" --enable-cross-compile --target-os=darwin "--arch=$cpu" "--cc=clang -arch $cpu" \
        --extra-cflags=-mmacosx-version-min=12.3 --extra-ldflags=-mmacosx-version-min=12.3
    done
    for name in ffmpeg ffprobe; do
      lipo -create "$work/arm64/$name" "$work/x86_64/$name" -output "$out/$name"
      strip -x "$out/$name" 2> /dev/null
      codesign --force --sign - "$out/$name"
    done
    compiler="$(clang --version | head -1)" ;;
  linux)
    build linux
    for name in ffmpeg ffprobe; do strip -o "$out/$name" "$work/linux/$name"; done
    compiler="$(gcc --version | head -1)" ;;
  *) echo "対象は windows / macos / linux のいずれかです"; exit 1 ;;
esac

{
  echo "FFmpeg $tag (commit $commit)"
  echo "https://github.com/FFmpeg/FFmpeg/tree/$tag"
  echo "License: LGPL version 2.1 or later (no --enable-gpl, --enable-nonfree or --enable-version3)"
  echo "Modifications: none"
  echo "Built with: scripts/build_ffmpeg.sh $target"
  echo "Compiler: $compiler"
  for file in "$work"/*/configuration.txt; do
    printf '\nconfigure options (%s):\n' "$(basename "$(dirname "$file")")"
    cat "$file"
  done
} > "$out/FFMPEG_BUILD_CONFIG.txt"

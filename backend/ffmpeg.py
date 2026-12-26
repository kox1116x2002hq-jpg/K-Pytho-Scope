"""外部の FFmpeg（ffmpeg / ffprobe）の呼び出し。

同梱品は LGPL v2.1 の構成で、利用者が別のものに差し替えられる。探す順番:
  1. 環境変数 PYTHOSCOPE_FFMPEG_DIR（プラグインが settings.json の ffmpeg_dir から設定する）
  2. このプログラムより上の階層にある third_party_bin/ffmpeg
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SUFFIX = ".exe" if os.name == "nt" else ""
PROBE_TIMEOUT_SEC = 20
NOT_FOUND = ("この形式の読み込みには FFmpeg が必要ですが、見つかりません。K-Pytho Scope.vst3 を入れ直すか、"
             "settings.json の ffmpeg_dir を確認してください。")


def find(name):
    folders = []
    if os.environ.get("PYTHOSCOPE_FFMPEG_DIR"):
        folders.append(Path(os.environ["PYTHOSCOPE_FFMPEG_DIR"]))
    here = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve()
    folders += [parent / "third_party_bin" / "ffmpeg" for parent in here.parents]
    return next((str(folder / (name + SUFFIX)) for folder in folders if (folder / (name + SUFFIX)).is_file()), None)


def _run(name, arguments, check=lambda: None, timeout=None):
    """実行して標準出力を返す。待っている間も check() を呼び、取り消されたらすぐに止める。"""
    program = find(name)
    if program is None:
        raise ValueError(NOT_FOUND)
    # 引数は配列で渡すので、ファイル名に記号があってもコマンドとして解釈されない
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
        try:
            process = subprocess.Popen([program, "-hide_banner", "-loglevel", "error", *arguments],
                                       stdin=subprocess.DEVNULL, stdout=output, stderr=errors,
                                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as e:
            raise ValueError(f"FFmpeg を起動できませんでした（{e.strerror}）。") from e
        deadline = None if timeout is None else time.monotonic() + timeout
        try:
            while True:
                try:
                    process.wait(0.1)
                    break
                except subprocess.TimeoutExpired:
                    check()
                    if deadline is not None and time.monotonic() > deadline:
                        raise ValueError("FFmpeg の応答がありません。別のファイルで試してください。") from None
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
        if process.returncode != 0:
            errors.seek(0)
            print(f"{name}: {errors.read(4000).decode('utf-8', 'replace')}", file=sys.stderr)
            return None
        output.seek(0)
        return output.read()


def _input(path):
    # file: を付けて、ファイル名が URL として解釈されるのを防ぐ
    return ["-protocol_whitelist", "file", "-i", "file:" + str(path)]


def probe(path, check=lambda: None):
    """ファイルの形式やタグ。読めないファイルなら None。"""
    output = _run("ffprobe", ["-print_format", "json", "-show_format", "-show_streams", *_input(path)],
                  check, PROBE_TIMEOUT_SEC)
    return None if output is None else json.loads(output)


def decode(path, destination, max_seconds, check=lambda: None):
    """最初の音声トラックを 32bit float の WAV に変換する。できたら True。"""
    return _run("ffmpeg", ["-nostdin", "-y", *_input(path), "-map", "0:a:0", "-vn", "-sn", "-dn",
                           "-t", f"{max_seconds:.0f}", "-c:a", "pcm_f32le", "-f", "wav", "file:" + str(destination)],
                check) is not None

# K-Pytho Scope

リポジトリとソースコードの中では、開発時の名前 PythoScope を使っています。

音声を加工せずに通し、キャプチャした音声や音声ファイルを Python で解析して、グラフ・数値・改善案を表示する VST3 プラグインです。
「位相・ステレオ」「ラウドネス」「周波数バランス」「テンポ・キー」「ファイル情報」の 5 種類を解析できます。

## 使い始める（開発版）

Python 3.10 以降、CMake 3.22 以降、C++20 対応コンパイラ（Windows: Visual Studio 2022 / macOS: Xcode）が必要です。

1. Python 環境を作る: Windows は `scripts\setup_backend.bat`、macOS は `scripts/setup_backend.command` を実行する。
2. ビルドする（JUCE 9.0.7 は自動で取得されます）。

   ```
   cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
   cmake --build build --config Release --parallel
   ```

3. `build/PythoScope_artefacts/Release/VST3/K-Pytho Scope.vst3` と `backend` フォルダーを、同じ `K-Pytho Scope` フォルダーに入れて VST3 フォルダーに置く。
   - Windows: `C:\Program Files\Common Files\VST3\K-Pytho Scope\`
   - macOS: `~/Library/Audio/Plug-Ins/VST3/K-Pytho Scope/`

別の場所に置く場合は、`settings.json` に絶対パスを書きます。
置き場所は Windows が `%APPDATA%\K-Pytho Scope\`、macOS が `~/Library/Application Support/K-Pytho Scope/` です。

```json
{ "backend_path": "/path/to/backend", "python_path": "/path/to/python" }
```

## 配布用のビルド

`main` に push すると、GitHub Actions が配布用の zip を作って検証します（`.github/workflows/build.yml`）。
利用者は Python を入れずに、`K-Pytho Scope.vst3` を 1 つコピーするだけで使えます。

- 解析プログラムは PyInstaller でまとめ（`scripts/build_worker.py`）、`K-Pytho Scope.vst3/Contents/Resources/backend` に入れる。
- macOS 版は Apple Silicon 用と Intel 用の解析プログラムを両方入れ、起動時に Mac の CPU に合う方を使う。対応は macOS 12.3 以降。
- macOS 版の署名（ad-hoc）と圧縮は `scripts/package_macos.sh` が行う。最低バージョンを超えるライブラリが混ざると失敗する。
- `scripts/test_package.sh` は、できた zip を展開して結合テストと pluginval を実行する。
- 第三者ソフトウェアのライセンス文書は `license/` にあり、zip に同梱する。Python パッケージの版は `packaging/constraints.txt` で固定し、`license/THIRD-PARTY-NOTICES.txt` と食い違うとビルドが失敗する。

- FFmpeg は `scripts/build_ffmpeg.sh` がソースから LGPL v2.1 の構成で作り、`K-Pytho Scope.vst3/Contents/Resources/third_party_bin/ffmpeg` に別ファイルのまま入れる。
- FFmpeg などの LGPL のソースコードは `K-Pytho-Scope-LGPL-sources.zip` にまとめ、BOOTH の同じ商品に置く。版を上げたら zip も作り直す。

`settings.json` の `backend_path` は同梱の解析プログラムより優先されるので、差し替えて試すときに使えます。

開発中に FFmpeg を使うには、`scripts/build_ffmpeg.sh linux`（macOS では `macos`）の出力を `third_party_bin/ffmpeg` に置くか、
環境変数 `PYTHOSCOPE_FFMPEG_DIR` か `settings.json` の `ffmpeg_dir` で場所を指定します。ない場合も、libsndfile が対応する WAV などは解析できます。

「テンポ・キー」は librosa と同じ考え方の計算を NumPy / SciPy で実装しています。librosa が必要とする Numba に Intel Mac 用の配布がないためです。

## 仕組み

| 場所 | 役割 |
| :-- | :-- |
| `Source/CaptureManager` | オーディオスレッドはロックフリー FIFO へのコピーだけを行い、別スレッドが直近の履歴（30 秒。長い時間を選ぶと最大 300 秒）と録音 WAV を作る |
| `Source/AnalysisEngine` | 解析の実行、キャンセル、タイムアウト、エラー表示、一時ファイルの管理 |
| `Source/WorkerClient` | Python ワーカーの起動・通信・終了 |
| `Source/PluginEditor`, `Widgets`, `Theme.h` | 画面。配色は `Theme.h` にまとめてある |
| `backend/server.py` | 常駐ワーカー。127.0.0.1 の TCP で 1 行 1 JSON をやり取りする |
| `backend/analyzers/` | 解析モジュール。追加方法は `__init__.py` に記載 |
| `backend/ffmpeg.py` | FFmpeg / ffprobe の呼び出し（形式の変換とファイル情報） |
| `backend/diagnostics/rules.json` | 診断のしきい値と文言。保存すると次の解析から反映される |
| `backend/plotting/theme.json` | グラフの配色 |

通信内容は仕様書 5 章の JSON に、画面表示用の `metrics_display`（表示名・整形済みの値・単位）を加えたものです。
計算できない指標は `null` になります。

一時ファイルはプラグインごとのフォルダーに置き、プラグインの破棄時に消します。
DAW がクラッシュした場合は、接続が切れたことに気付いたワーカーが消して終了します。

## テスト

```
python -m pytest backend/tests
ctest --test-dir build -C Release --output-on-failure
```

## 配布前に決めること

- メーカー名、バンドル ID、4 文字コードは `CMakeLists.txt` の冒頭にある。公開後は変えない。
- JUCE は無料の Starter ライセンスで使う。年間の収益と資金調達の合計が上限（2 万ドル）を超えたら、有料のライセンスに切り替える。
- `packaging/README.txt` の版の表記を、`CMakeLists.txt` の版に合わせる。
- 商品ページなど VST に触れるところには、Steinberg の VST Compatible Logo（`packaging/VST_Compatible_Logo.png`）を載せる。
- macOS の公証。今は ad-hoc 署名だけなので、利用者は `packaging/README.txt` の解除手順が必要。

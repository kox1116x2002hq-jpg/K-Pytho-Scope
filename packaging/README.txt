K-Pytho Scope 1.0.0

再生中の音声や音声ファイルを解析し、グラフ・数値・改善案を表示する VST® 3 プラグインです。
音声は加工せずにそのまま通します。解析はお使いのパソコンの中だけで行い、外部には送信しません。

Python や FFmpeg のインストールは不要です。必要なものは K-Pytho Scope.vst3 の中に入っています。
ご利用の前に、EULA.txt（利用規約）をお読みください。

■ 動作環境
  Windows 10 / 11（64bit）、または macOS 12.3 以降（Apple Silicon / Intel）
  VST3 に対応した 64bit の DAW
  （VST3 専用です。Logic Pro や GarageBand では使えません）

■ インストール（Windows 10 / 11、64bit）
  1. K-Pytho Scope.vst3 を次の場所へコピーします。
     C:\Program Files\Common Files\VST3\
  2. DAW でプラグインを再スキャンします。

■ インストール（macOS 12.3 以降、Apple Silicon / Intel）
  1. DAW を終了し、K-Pytho Scope.vst3 を次の場所へコピーします。
     ~/Library/Audio/Plug-Ins/VST3/
     （Finder の「移動」→「フォルダへ移動」に貼り付けると開けます）
  2. 「ターミナル」（アプリケーション → ユーティリティ）を開き、次の1行をそのまま
     貼り付けて Enter を押します。
     sudo find /Library/Audio/Plug-Ins/VST3 ~/Library/Audio/Plug-Ins/VST3 -maxdepth 3 -name "K-Pytho Scope.vst3" -exec xattr -dr com.apple.quarantine {} \; -print
  3. Mac のパスワードを入力して Enter を押します。入力中は画面に何も表示されませんが、
     そのまま入力してください。
     K-Pytho Scope.vst3 の場所が表示されれば成功です。
     「No such file or directory」と出ることがありますが、2 か所ある VST3 フォルダーの
     片方がないだけなので、場所も表示されていれば問題ありません。
  4. DAW を起動し、プラグインを再スキャンします。

  このプラグインは Apple の公証を受けていないため、2 と 3 を行わないと macOS に
  止められます。ダウンロードし直したときも、もう一度必要です。

  場所が何も表示されなかったとき
     K-Pytho Scope.vst3 が VST3 フォルダーに入っているか確認してください。別の場所に
     入れた場合は、ターミナルに「sudo xattr -dr com.apple.quarantine 」（最後に半角の
     空白）と入力し、K-Pytho Scope.vst3 を Finder からターミナルの画面へドラッグして
     Enter を押します。この方法では、何も表示されなければ成功です。

  「"K-Pytho Scope.vst3"は開いていません」と表示されたとき
     「ゴミ箱に入れる」ではなく「完了」を押し、DAW を終了してから、2 から 4 を行って
     ください。それでも DAW に表示されないときは、DAW の設定で、除外されたプラグインの
     リストをリセットしてから再スキャンしてください。

■ 使い方
  1. マスターや調べたいトラックに K-Pytho Scope を挿し、DAW を再生します。
  2. 左のボタンを押すと、直近の音声を解析します。
       位相・ステレオ … 左右の位相、音量の左右差、モノラル再生時の打ち消し合い
       ラウドネス     … LUFS、トゥルーピーク、音割れ、音量の変化
       周波数バランス … 帯域ごとの量、共振、不要な低音、高域の途切れ
       テンポ・キー   … BPM とキーの推定、メルスペクトログラム
       ファイル情報   … ファイルの形式、コーデック、ビットレート、タグ
  3. 「録音」で区間を決めて録ったり、「ファイルを開く」で音声や動画のファイルを
     解析したりすることもできます。WAV、AIFF、FLAC、MP3、M4A、WMA、Opus、MP4、
     MOV などに対応しています。著作権保護（DRM）のかかったファイルは開けません。
  「ファイル情報」は、ファイルを開いているときに使えます。
  テンポとキーは推定値です。改善案は目安なので、最後は耳で判断してください。
  一度に解析できる長さには上限があり、サンプルレートが高いほど短くなります。
     48 kHz … 約 10.4 分 ／ 96 kHz … 約 5.2 分 ／ 192 kHz … 約 2.6 分
     これより長いファイルや録音は、先頭からこの長さまでを解析します。
     192 kHz で「直近 300 秒」を選んだときは、最新の約 156 秒を解析します。

■ 以前の版から入れ替えるとき
  DAW を終了し、VST3 フォルダーにある古い K-Pytho Scope.vst3 を
  削除してから、新しいものをコピーしてください。

■ アンインストール
  コピーした K-Pytho Scope.vst3 を削除します。
  次のフォルダーがあれば、それも削除します。
     Windows: %APPDATA%\K-Pytho Scope
     macOS:   ~/Library/Application Support/K-Pytho Scope

■ 解析プログラムやライブラリを差し替えたいとき
  K-Pytho Scope.vst3/Contents/Resources の中の backend（解析プログラム）と
  third_party_bin/ffmpeg（FFmpeg）のファイルは、変更した版に差し替えられます。
  FFmpeg は、上の設定フォルダーに settings.json を作り、次のように書くと、
  別の場所のものも使えます（Windows では \ を \\ と書きます）。
     { "ffmpeg_dir": "/path/to/folder" }
  macOS では中のファイルを替えると署名が無効になるため、続けて次を実行してください。
  ライブラリを替えたときは、そのファイルを先に同じコマンドで署名します。
     codesign --force --sign - ~/"Library/Audio/Plug-Ins/VST3/K-Pytho Scope.vst3"

■ ライセンス
  使用しているソフトウェアの一覧は license/THIRD-PARTY-NOTICES.txt にあります。
  This software uses software from the FFmpeg project (https://ffmpeg.org) under
  the LGPL version 2.1 or later. FFmpeg などの LGPL のソフトウェアのソースコードは、
  K-Pytho Scope と同じ配布ページからダウンロードできます。

■ お問い合わせ
  gaoqiaojian753@gmail.com

VST is a registered trademark of Steinberg Media Technologies GmbH.
（VST は Steinberg Media Technologies GmbH の登録商標です。VST Compatible Logo は、
同じフォルダーの VST_Compatible_Logo.png にあります）

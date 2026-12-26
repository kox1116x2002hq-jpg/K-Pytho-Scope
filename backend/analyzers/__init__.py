"""解析モジュールの登録簿。

新しい解析を足すときは `run(audio, ctx) -> AnalysisResult` を持つモジュールを作り、
ANALYZERS に「analysis_type 名: モジュール名」を追加する。
import は初回利用時（またはウォームアップ時）まで遅延する。
"""

import importlib

ANALYZERS = {
    "phase": "analyzers.phase",
    "loudness": "analyzers.loudness",
    "spectrum": "analyzers.spectrum",
    "musical": "analyzers.musical",
    "media": "analyzers.media",
}


def get_analyzer(analysis_type):
    module_name = ANALYZERS.get(analysis_type)
    if module_name is None:
        raise ValueError(f"未対応の解析タイプです: {analysis_type}")
    return importlib.import_module(module_name)


def warm_up():
    """重いライブラリを先に読み込み、最初の解析の待ち時間を減らす。"""
    for name in ANALYZERS.values():
        importlib.import_module(name)
    importlib.import_module("diagnostics.engine")

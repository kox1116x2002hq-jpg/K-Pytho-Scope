"""Python を入れなくても動くワーカーを PyInstaller で作る。

出力: <--out>/pythoscope-worker/（この中の共有ライブラリは差し替え可能な個別ファイルのまま）
使い方: pip install -r backend/requirements.txt pyinstaller && python scripts/build_worker.py --out dist/backend

macOS では、実行した Python と同じ CPU 用になる。配布版は両方の CPU 用を作り、
backend/arm64 と backend/x86_64 に分けて入れる（.github/workflows/build.yml を参照）。
"""

import argparse
import os
import re
import sys
import tempfile
from importlib.metadata import packages_distributions, version
from pathlib import Path

import PyInstaller.__main__
from PyInstaller.archive.readers import CArchiveReader

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from analyzers import ANALYZERS  # noqa: E402

# 解析では使わないのに、ビルド環境に入っていると NumPy などをたどって同梱されるもの
UNUSED = ["tkinter", "pytest", "_pytest", "pluggy", "iniconfig", "pygments", "argcomplete", "colorama",
          "setuptools", "pkg_resources", "certifi"]


def check_notices(executable):
    """同梱した Python パッケージの名前と版が、ライセンス一覧と一致するか確かめる。"""
    text = (ROOT / "license" / "THIRD-PARTY-NOTICES.txt").read_text(encoding="utf-8")
    normalize = lambda name: re.sub(r"[^a-z0-9]", "", name.lower())
    listed = {normalize(name.split(" (")[0]).removeprefix("python"): listed_version
              for name, listed_version in re.findall(r"^(\S.*)\n  Version: (.*)$", text, re.MULTILINE)}

    archive = CArchiveReader(str(executable))
    modules = {module.split(".")[0] for name, entry in archive.toc.items() if entry[-1] == "z"
               for module in archive.open_embedded_archive(name).toc}
    # tzdata のようにデータとして入るものは、フォルダー名で見つける
    modules |= {path.name for path in (executable.parent / "_internal").iterdir() if path.is_dir()}

    owners = packages_distributions()
    bundled = {name: version(name) for module in modules for name in owners.get(module, [])}
    print("同梱したパッケージ:", ", ".join(f"{name} {v}" for name, v in sorted(bundled.items())))
    wrong = [f"{name} {v}（一覧: {listed.get(normalize(name).removeprefix('python'), 'なし')}）"
             for name, v in sorted(bundled.items()) if listed.get(normalize(name).removeprefix("python")) != v]
    if wrong:
        sys.exit("license/ を同梱物に合わせて更新してください: " + ", ".join(wrong))


# Windows の既定の文字コードでは、日本語を表示できずに止まることがある
sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

parser = argparse.ArgumentParser()
parser.add_argument("--out", required=True, type=Path)
args = parser.parse_args()

with tempfile.TemporaryDirectory() as work:
    PyInstaller.__main__.run([
        str(BACKEND / "server.py"),
        "--name", "pythoscope-worker", "--onedir", "--noconfirm", "--noconsole" if os.name == "nt" else "--console",
        "--distpath", str(args.out.resolve()), "--workpath", work, "--specpath", work,
        "--paths", str(BACKEND),
        # 解析モジュールは実行時に名前で読み込むため、自動検出されない
        *(f"--hidden-import={name}" for name in [*ANALYZERS.values(), "diagnostics.engine"]),
        "--add-data", f"{BACKEND / 'diagnostics' / 'rules.json'}{os.pathsep}diagnostics",
        "--add-data", f"{BACKEND / 'plotting' / 'theme.json'}{os.pathsep}plotting",
        *(f"--exclude-module={name}" for name in UNUSED),
    ])

check_notices(args.out.resolve() / "pythoscope-worker" / ("pythoscope-worker.exe" if os.name == "nt" else "pythoscope-worker"))

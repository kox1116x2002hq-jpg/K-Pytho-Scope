#!/bin/bash
# 解析バックエンド用の Python 環境を backend/.venv に作る（macOS / Linux）
set -e
cd "$(dirname "$0")/../backend"
PYTHON="${PYTHON:-python3}"
if ! "$PYTHON" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
  echo "Python 3.10 以降が必要です。https://www.python.org/downloads/ から入れてください。"
  exit 1
fi
"$PYTHON" -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
echo "準備ができました。DAW で K-Pytho Scope を開いてください。"

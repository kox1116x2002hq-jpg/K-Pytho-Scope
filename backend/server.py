"""PythoScope 解析ワーカー（常駐プロセス）。

プラグインとの通信は 127.0.0.1 の TCP で、1 行に 1 つの JSON を送り合う。
起動するとセッションフォルダーに worker.json（ポート番号と合言葉）を書き、
プラグインはそれを読んで接続する。終了を指示されたらセッションフォルダーを消して終了する。
指示なしに接続が切れたとき（DAW のクラッシュなど）は、キャプチャ音声を含む
インスタンスフォルダーごと消して終了する。
"""

from __future__ import annotations

import argparse
import hmac
import json
import os
import queue
import secrets
import shutil
import socket
import sys
import threading
import time
import traceback
from pathlib import Path

VERSION = "0.1.0"
PROTOCOL = 1
CONNECT_TIMEOUT_SEC = 60
MAX_LINE_BYTES = 1 << 20

sys.path.insert(0, str(Path(__file__).resolve().parent))


def log(message):
    print(time.strftime("%H:%M:%S"), message, file=sys.stderr, flush=True)


class Worker:
    def __init__(self, session_dir):
        self.session_dir = Path(session_dir)
        self.jobs = queue.Queue()
        self.cancel_events = {}
        self.lock = threading.Lock()
        self.connection = None
        self.shutdown_requested = False

    # ---- 送信 -------------------------------------------------------------
    def send(self, message):
        data = json.dumps(message, ensure_ascii=True, allow_nan=False).encode("ascii") + b"\n"
        with self.lock:
            if self.connection is not None:
                try:
                    self.connection.sendall(data)
                except OSError:
                    pass  # 切断は受信側が検知して終了する

    # ---- 解析 -------------------------------------------------------------
    def analysis_loop(self):
        try:
            import analyzers
            started = time.monotonic()
            analyzers.warm_up()
            log(f"warm-up finished in {time.monotonic() - started:.1f}s")
            self.send({"type": "ready"})
        except Exception:
            # 原因は最初の解析要求への応答でユーザーに伝える
            log("warm-up failed\n" + traceback.format_exc())

        while True:
            request, cancel_event = self.jobs.get()
            response = self.analyze(request, cancel_event)
            with self.lock:
                self.cancel_events.pop(request["request_id"], None)
            self.send(response)

    def analyze(self, request, cancel_event):
        request_id = request["request_id"]
        plot_path = None

        def discard_plot():
            if plot_path is not None:
                plot_path.unlink(missing_ok=True)

        try:
            from analyzers import get_analyzer
            from analyzers.common import Cancelled, Context, load_audio
            from diagnostics.engine import diagnose
        except Exception as e:
            log(traceback.format_exc())
            return self.error(request_id, f"解析ライブラリを読み込めませんでした（{e}）。"
                                          "READMEの手順でPython環境を準備してください。")
        try:
            if cancel_event.is_set():
                raise Cancelled()
            started = time.monotonic()
            analysis_type = str(request.get("analysis_type", ""))
            analyzer = get_analyzer(analysis_type)
            options = request.get("options") or {}
            plot_path = self.session_dir / f"plot_{secrets.token_hex(6)}.png"
            context = Context(options, str(plot_path), cancel_event)
            audio = load_audio(str(request.get("audio_path", "")), str(self.session_dir), context.check)
            context.check()
            result = analyzer.run(audio, context)
            issues = diagnose(analysis_type, result.metrics)
            if audio.truncated:
                issues.append({
                    "severity": "info", "category": analysis_type, "rule_id": "truncated",
                    "title": "ファイルの先頭部分だけを解析しました",
                    "detail": f"長いファイルのため、先頭の {audio.duration / 60:.0f} 分だけを使っています。",
                    "advice": "後半を確認したい場合は、必要な部分を書き出してから読み込んでください。"})
            if audio.source_channels > 2:
                issues.append({
                    "severity": "info", "category": analysis_type, "rule_id": "multichannel",
                    "title": "最初の2チャンネルだけを解析しました",
                    "detail": f"このファイルは {audio.source_channels} チャンネルです。",
                    "advice": "サラウンド音声は、ステレオに変換してから解析してください。"})
            log(f"{analysis_type}: {audio.duration:.1f}s of audio in {time.monotonic() - started:.2f}s")
            return {
                "request_id": request_id,
                "status": "ok",
                "analysis_type": analysis_type,
                "metrics": result.metrics,
                "metrics_display": [
                    {"key": key, "label": label, "text": self.format_metric(result.metrics[key], digits), "unit": unit}
                    for key, label, unit, digits in result.display
                ],
                "image_path": str(plot_path),
                "issues": issues,
            }
        except Cancelled:
            discard_plot()
            return {"request_id": request_id, "status": "cancelled"}
        except (ValueError, FileNotFoundError) as e:
            discard_plot()
            return self.error(request_id, str(e))
        except MemoryError:
            discard_plot()
            return self.error(request_id, "メモリが足りません。短い音声で試してください。")
        except Exception as e:
            discard_plot()
            log(traceback.format_exc())
            return self.error(request_id, f"解析中にエラーが発生しました: {type(e).__name__}: {e}")

    @staticmethod
    def format_metric(value, digits):
        if value is None:
            return "–"
        if isinstance(value, str):
            return value
        text = f"{value:.{digits}f}"
        # "-0.0" を "0.0" にする
        return text[1:] if text.startswith("-") and float(text) == 0 else text

    @staticmethod
    def error(request_id, message):
        return {"request_id": request_id, "status": "error", "error_message": message}

    # ---- 受信 -------------------------------------------------------------
    def handle(self, message):
        kind = message.get("type", "analyze")
        if kind == "analyze":
            request_id = message.get("request_id")
            if not isinstance(request_id, str) or not request_id:
                self.send(self.error(None, "request_id がありません。"))
                return True
            event = threading.Event()
            with self.lock:
                self.cancel_events[request_id] = event
            self.jobs.put((message, event))
        elif kind == "cancel":
            with self.lock:
                event = self.cancel_events.get(message.get("request_id"))
            if event:
                event.set()
        elif kind == "ping":
            self.send({"type": "pong"})
        elif kind == "shutdown":
            self.shutdown_requested = True
            return False
        return True

    def serve(self):
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.bind(("127.0.0.1", 0))
        listener.listen(4)
        token = secrets.token_hex(16)
        self.write_handshake(listener.getsockname()[1], token)
        threading.Thread(target=self.analysis_loop, daemon=True).start()

        deadline = time.monotonic() + CONNECT_TIMEOUT_SEC
        while time.monotonic() < deadline:
            listener.settimeout(max(deadline - time.monotonic(), 0.1))
            try:
                connection, _ = listener.accept()
            except TimeoutError:
                break
            with connection, connection.makefile("rb") as lines:
                connection.settimeout(5)
                if not self.authenticate(lines, token):
                    continue
                connection.settimeout(None)
                listener.close()
                with self.lock:
                    self.connection = connection
                self.send({"type": "hello", "status": "ok", "version": VERSION, "protocol": PROTOCOL})
                self.receive(lines)
                return
        log("no client connected")

    @staticmethod
    def authenticate(lines, token):
        """同じ PC の別プログラムから操作されないよう、合言葉が合う接続だけを受け付ける。"""
        try:
            hello = json.loads(lines.readline(4096))
            return hello.get("type") == "hello" and hmac.compare_digest(str(hello.get("token")), token)
        except (OSError, ValueError, AttributeError, TypeError):
            return False

    def receive(self, lines):
        while True:
            try:
                line = lines.readline(MAX_LINE_BYTES)
            except OSError:
                return
            if not line:
                return
            try:
                message = json.loads(line)
                if not isinstance(message, dict):
                    raise ValueError("not an object")
            except ValueError:
                self.send(self.error(None, "JSONを解釈できませんでした。"))
                continue
            if not self.handle(message):
                return

    def write_handshake(self, port, token):
        path = self.session_dir / "worker.json"
        tmp = self.session_dir / "worker.json.part"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as f:
            json.dump({"port": port, "token": token, "protocol": PROTOCOL}, f)
        os.replace(tmp, path)


def main():
    parser = argparse.ArgumentParser(description="PythoScope analysis worker")
    parser.add_argument("--session-dir", required=True)
    parser.add_argument("--instance-dir", help="プラグインが異常終了したときに消すフォルダー")
    parser.add_argument("--ffmpeg-dir", help="同梱品の代わりに使う FFmpeg のフォルダー")
    args = parser.parse_args()
    if args.ffmpeg_dir:
        os.environ["PYTHOSCOPE_FFMPEG_DIR"] = args.ffmpeg_dir
    session_dir = Path(args.session_dir).resolve()
    session_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.environ.setdefault("MPLBACKEND", "Agg")

    # 標準入出力は DAW から引き継がない（Windows では存在しないこともある）
    log_file = open(session_dir / "worker.log", "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = log_file
    sys.stdin = open(os.devnull, encoding="utf-8")

    worker = Worker(session_dir)
    try:
        worker.serve()
    except Exception:
        log(traceback.format_exc())
    finally:
        log("worker exiting")
        sys.stdout = sys.stderr = None
        log_file.close()
        # 指定の誤りで無関係なフォルダーを消さないよう、名前と親子関係を確かめる
        if session_dir.name.startswith("session_"):
            shutil.rmtree(session_dir, ignore_errors=True)
        if args.instance_dir and not worker.shutdown_requested:
            instance_dir = Path(args.instance_dir).resolve()
            if instance_dir.name.startswith("instance_") and session_dir.parent == instance_dir:
                shutil.rmtree(instance_dir, ignore_errors=True)
        # 計算中のスレッドを待たずに終了する
        os._exit(0)


if __name__ == "__main__":
    main()

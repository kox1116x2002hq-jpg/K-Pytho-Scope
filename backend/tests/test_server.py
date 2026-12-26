import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

SERVER = Path(__file__).resolve().parents[1] / "server.py"


class Client:
    def __init__(self, session, token=None):
        deadline = time.monotonic() + 20
        while not (session / "worker.json").exists():
            assert time.monotonic() < deadline, "worker did not start"
            time.sleep(0.02)
        info = json.loads((session / "worker.json").read_text())
        self.sock = socket.create_connection(("127.0.0.1", info["port"]), timeout=60)
        self.lines = self.sock.makefile("rb")
        self.send({"type": "hello", "token": token or info["token"]})

    def send(self, message):
        self.sock.sendall(json.dumps(message).encode() + b"\n")

    def read(self):
        line = self.lines.readline()
        return json.loads(line) if line else None

    def response(self, request_id):
        while True:
            message = self.read()
            assert message is not None, "connection closed"
            if message.get("request_id") == request_id:
                return message

    def close(self):
        self.lines.close()
        self.sock.close()


@pytest.fixture
def worker(tmp_path):
    session = tmp_path / "instance_test" / "session_test"
    process = subprocess.Popen([sys.executable, "-E", "-B", str(SERVER), "--session-dir", str(session),
                                "--instance-dir", str(session.parent)])
    yield process, session
    if process.poll() is None:
        process.kill()
    process.wait()


def write_wav(path, seconds=3):
    t = np.arange(48000 * seconds) / 48000
    left = 0.3 * np.sin(2 * np.pi * 80 * t)
    sf.write(path, np.stack([left, -left], axis=1), 48000)
    return str(path)


def test_round_trip_and_cleanup(worker, tmp_path):
    process, session = worker
    wav = write_wav(tmp_path / "入力.wav")
    client = Client(session)
    assert client.read()["status"] == "ok"
    for kind in ("phase", "loudness"):
        client.send({"request_id": f"r_{kind}", "audio_path": wav, "sample_rate": 48000, "channels": 2,
                     "analysis_type": kind, "options": {"low_band_cutoff_hz": 150, "theme": "dark"}})
        reply = client.response(f"r_{kind}")
        assert reply["status"] == "ok", reply
        assert Path(reply["image_path"]).read_bytes().startswith(b"\x89PNG")
        assert reply["issues"] and reply["metrics_display"]
    client.send({"request_id": "bad", "audio_path": wav, "analysis_type": "nope"})
    assert client.response("bad")["status"] == "error"
    client.send({"request_id": "gone", "audio_path": wav + "x", "analysis_type": "phase"})
    assert client.response("gone")["status"] == "error"
    client.sock.sendall(b"garbage\n")
    assert client.read()["status"] == "error"
    # 切断（DAW のクラッシュに相当）したら一時ファイルごと消えて終了する
    client.close()
    assert process.wait(10) == 0
    assert not session.parent.exists()
    assert os.path.exists(wav)


def test_plot_is_removed_when_diagnosis_fails(tmp_path, monkeypatch):
    import diagnostics.engine
    from server import Worker

    def broken(analysis_type, metrics):
        assert list(tmp_path.glob("plot_*.png"))
        raise RuntimeError("broken rules")

    monkeypatch.setattr(diagnostics.engine, "diagnose", broken)
    request = {"request_id": "x", "audio_path": write_wav(tmp_path / "a.wav"), "analysis_type": "phase"}
    assert Worker(tmp_path).analyze(request, threading.Event())["status"] == "error"
    assert not list(tmp_path.glob("plot_*"))


def test_cancel(worker, tmp_path):
    _, session = worker
    client = Client(session)
    client.send({"request_id": "c", "audio_path": write_wav(tmp_path / "a.wav"), "analysis_type": "phase"})
    client.send({"type": "cancel", "request_id": "c"})
    assert client.response("c")["status"] == "cancelled"


def test_wrong_token_is_rejected(worker):
    process, session = worker
    assert Client(session, token="wrong").read() is None
    client = Client(session)
    assert client.read()["status"] == "ok"
    client.send({"type": "shutdown"})
    assert process.wait(10) == 0
    # 正常終了ではキャプチャ音声のあるフォルダーは残す（消すのはプラグイン側）
    assert session.parent.exists() and not session.exists()

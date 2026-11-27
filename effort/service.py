"""Local command and on-demand warm service for the frozen effort detector."""
import argparse
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

RELEASE = Path(__file__).resolve().parent
HOME = Path(os.environ.get("PITCH_EFFORT_HOME", RELEASE.parent.parent))
RUN = HOME / "run"
DEFAULT_REFERENCE = Path.home() / "Library/Application Support/Pitch/calibration/normal.wav"
MAX_REQUEST = 32768
START_TIMEOUT = 30


def socket_path():
    # Version the socket so a reinstallation can finish old requests undisturbed.
    tag = hashlib.sha256(str(RELEASE).encode()).hexdigest()[:12]
    return RUN / f"effort-{tag}.sock"


def request(message, timeout=30):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as stream:
        stream.settimeout(timeout)
        try:
            stream.connect(str(socket_path()))
        except (FileNotFoundError, ConnectionRefusedError):
            return None
        stream.sendall(json.dumps(message).encode() + b"\n")
        with stream.makefile("rb") as reader:
            return json.loads(reader.readline())


def start():
    RUN.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Serialize the startup decision, including model load, across simultaneous clients.
    with (RUN / "start.lock").open("a") as start_lock:
        fcntl.flock(start_lock, fcntl.LOCK_EX)
        if request({"op": "ping"}, timeout=3) is not None:
            return
        code = "import sys; sys.path.insert(0, sys.argv[1]); from service import serve; serve()"
        env = dict(os.environ, HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
                   OMP_NUM_THREADS="2", OPENBLAS_NUM_THREADS="2", VECLIB_MAXIMUM_THREADS="2")
        log = RUN / "startup.log"
        with log.open("ab") as output:
            process = subprocess.Popen(
                [sys.executable, "-I", "-c", code, str(RELEASE)],
                stdin=subprocess.DEVNULL, stdout=output, stderr=output,
                start_new_session=True, env=env,
            )
        deadline = time.monotonic() + START_TIMEOUT
        while time.monotonic() < deadline:
            if request({"op": "ping"}, timeout=3) is not None:
                return
            if process.poll() is not None:
                raise RuntimeError(f"Effort service failed to start. See {log}")
            time.sleep(0.05)
        raise TimeoutError(f"Effort service startup exceeded {START_TIMEOUT} seconds")


def serve():
    from score import Detector
    idle = max(1, int(os.environ.get("PITCH_EFFORT_IDLE_SECONDS", "300")))
    path = socket_path()
    with (RUN / f"{path.stem}.lock").open("a") as owner:
        try:
            fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        detector = Detector(RELEASE / "head.npz")
        with contextlib.suppress(FileNotFoundError):
            path.unlink()
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
            listener.bind(str(path))
            os.chmod(path, 0o600)
            listener.listen(12)
            listener.settimeout(idle)
            try:
                while True:
                    try:
                        connection, _ = listener.accept()
                    except socket.timeout:
                        return
                    stop = False
                    with connection:
                        connection.settimeout(3)
                        try:
                            with connection.makefile("rb") as reader:
                                line = reader.readline(MAX_REQUEST+1)
                            if len(line)>MAX_REQUEST or not line.endswith(b"\n"):
                                raise ValueError("Invalid effort request")
                            message = json.loads(line)
                            if message.get("op") == "ping":
                                result = {"ready": True}
                            elif message.get("op") == "stop":
                                stop = True
                                result = {"stopped": True}
                            else:
                                result = detector.score(message["audio"], message.get("reference"))
                        except (KeyError, ValueError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
                            result = {"error": str(exc)}
                        with contextlib.suppress(OSError):
                            connection.sendall(json.dumps(result, allow_nan=False).encode()+b"\n")
                    if stop:
                        return
            finally:
                with contextlib.suppress(FileNotFoundError):
                    path.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wav", nargs="?")
    parser.add_argument("--reference", default=os.environ.get("PITCH_NEUTRAL_REFERENCE", str(DEFAULT_REFERENCE)))
    parser.add_argument("--warm", action="store_true")
    parser.add_argument("--stop", action="store_true")
    args = parser.parse_args()
    if args.stop:
        print(json.dumps(request({"op": "stop"}) or {"stopped": False}))
        return 0
    if args.warm:
        start()
        print('{"ready":true}')
        return 0
    if not args.wav:
        parser.error("provide a WAV file or --warm")
    ref = str(Path(args.reference).expanduser().resolve()) if args.reference else None
    message = {"audio": str(Path(args.wav).expanduser().resolve()), "reference": ref}
    result = request(message)
    if result is None:
        start()
        result = request(message)
    if not result or "error" in result:
        raise RuntimeError((result or {}).get("error", "Effort service stopped before replying"))
    print(json.dumps(result, allow_nan=False))
    return 0

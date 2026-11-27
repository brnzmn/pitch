"""pitch-align CLI.

  pitch-align FILE.wav        -> prints {"words":[{"word","start","end"},...]}
  pitch-align --warm          -> start the background warm daemon and return
  pitch-align --stop          -> stop the daemon
  pitch-align --serve         -> run the daemon in the foreground
  pitch-align --info          -> model id, revision, measured param count, device

A call uses the warm daemon (unix socket) when it is up, otherwise loads the
model in-process and then starts the daemon so the next call is warm. The
daemon exits after PITCH_ALIGN_IDLE_S seconds without requests (default 900).
Set PITCH_ALIGN_NO_DAEMON=1 to never use or start it.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time

HOME = os.environ.get("PITCH_ALIGN_HOME", os.path.expanduser("~/Library/Application Support/Pitch/align"))
SOCK = os.path.join(HOME, "run", "align.sock")
LOG = os.path.join(HOME, "run", "daemon.log")
MAX_REQUEST_BYTES = 64 * 1024


def code_version() -> str:
    """Hash of the installed sources; a daemon reports the one it loaded."""
    import hashlib

    h = hashlib.sha256()
    here = os.path.dirname(os.path.abspath(__file__))
    for name in ("cli.py", "engine.py"):
        with open(os.path.join(here, name), "rb") as f:
            h.update(f.read())
    return h.hexdigest()[:12]


CODE_VERSION = code_version()


def _request(msg: dict, timeout: float = 600.0) -> dict | None:
    if not os.path.exists(SOCK):
        return None
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect(SOCK)
    except OSError:
        return None
    try:
        s.sendall((json.dumps(msg) + "\n").encode())
        buf = b""
        while not buf.endswith(b"\n"):
            chunk = s.recv(1 << 16)
            if not chunk:
                break
            buf += chunk
        return json.loads(buf) if buf else None
    finally:
        s.close()


def _spawn_daemon() -> None:
    os.makedirs(os.path.dirname(SOCK), exist_ok=True)
    py = sys.executable
    lib = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    code = f"import sys;sys.path.insert(0,{lib!r});from pitch_align.cli import serve;serve()"
    with open(LOG, "ab") as log:
        subprocess.Popen([py, "-I", "-c", code], stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)


def serve() -> None:
    import signal

    from pitch_align.engine import Engine

    import fcntl

    idle = float(os.environ.get("PITCH_ALIGN_IDLE_S", "900"))
    os.makedirs(os.path.dirname(SOCK), exist_ok=True)
    lock = open(SOCK + ".lock", "w")
    # Held until process exit. Retry briefly so a restart can follow a stop
    # while the old process is still exiting.
    for attempt in range(50):
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except OSError:
            if _request({"op": "ping"}, timeout=2):
                print("daemon already running", file=sys.stderr)
                return
            time.sleep(0.2)
    else:
        print("daemon lock busy", file=sys.stderr)
        return
    eng = Engine()
    # warm kernels once
    import numpy as np

    eng.words(np.zeros(16000, dtype=np.float32))
    try:
        os.unlink(SOCK)
    except FileNotFoundError:
        pass
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(SOCK)
    os.chmod(SOCK, 0o600)
    srv.listen(4)
    srv.settimeout(idle)
    signal.signal(signal.SIGTERM, lambda *_: (_cleanup(srv), sys.exit(0)))
    print(f"{time.strftime('%F %T')} serving {SOCK} device={eng.device} load={eng.load_s:.2f}s", file=sys.stderr, flush=True)
    read_timeout = float(os.environ.get("PITCH_ALIGN_READ_TIMEOUT_S", "10"))
    try:
        while True:
            try:
                conn, _ = srv.accept()
            except socket.timeout:
                break
            # One misbehaving or vanished client must never take the daemon down:
            # a silent client hits the read timeout, an oversized one is refused,
            # and a client that left before the reply (BrokenPipe/ConnectionReset)
            # is logged and dropped.
            stop = False
            try:
                with conn:
                    conn.settimeout(read_timeout)
                    buf = b""
                    while not buf.endswith(b"\n"):
                        c = conn.recv(1 << 16)
                        if not c:
                            break
                        buf += c
                        if len(buf) > MAX_REQUEST_BYTES:
                            raise ValueError("request too large")
                    if not buf.endswith(b"\n"):
                        continue  # client closed without a full request
                    try:
                        msg = json.loads(buf)
                        op = msg.get("op")
                        if op == "ping":
                            res = {"ok": True, **_info(eng)}
                        elif op == "stop":
                            stop = True
                            res = {"ok": True}
                        else:
                            res = eng.align_file(msg["path"])
                    except Exception as e:  # report, keep serving
                        res = {"error": f"{type(e).__name__}: {e}"}
                    conn.settimeout(read_timeout)
                    conn.sendall((json.dumps(res) + "\n").encode())
            except (OSError, ValueError) as e:  # BrokenPipe, reset, timeout, oversize
                print(f"{time.strftime('%F %T')} dropped client: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
            if stop:
                break
    finally:
        _cleanup(srv)


def _cleanup(srv) -> None:
    srv.close()
    try:
        os.unlink(SOCK)
    except FileNotFoundError:
        pass


def _info(eng) -> dict:
    from pitch_align.engine import MODEL_ID, MODEL_REVISION

    return {"model": MODEL_ID, "revision": MODEL_REVISION, "params": eng.n_params, "device": eng.device,
            "load_s": round(eng.load_s, 3), "code": CODE_VERSION, "pid": os.getpid()}


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    no_daemon = os.environ.get("PITCH_ALIGN_NO_DAEMON") == "1"
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if argv else 2
    cmd = argv[0]
    if cmd == "--serve":
        serve()
        return 0
    if cmd == "--warm":
        if not _request({"op": "ping"}, timeout=2):
            _spawn_daemon()
        return 0
    if cmd == "--stop":
        _request({"op": "stop"}, timeout=5)
        return 0
    if cmd == "--refresh":
        # Restart only this tool's daemon, and only if it runs other code than
        # what is installed. Waits for an in-flight request (the daemon is serial).
        res = _request({"op": "ping"}, timeout=30)
        if res and res.get("code") != CODE_VERSION:
            _request({"op": "stop"}, timeout=30)
            for _ in range(100):
                if not os.path.exists(SOCK):
                    break
                time.sleep(0.1)
            _spawn_daemon()
            print(f"restarted daemon (was code={res.get('code')}, pid={res.get('pid')})", file=sys.stderr)
        return 0
    if cmd == "--info":
        res = _request({"op": "ping"}, timeout=5)
        if not res:
            from pitch_align.engine import Engine

            res = _info(Engine())
        print(json.dumps(res))
        return 0
    path = os.path.abspath(cmd)
    if not os.path.isfile(path):
        print(f"pitch-align: no such file: {cmd}", file=sys.stderr)
        return 2
    res = None if no_daemon else _request({"op": "align", "path": path})
    if res is None:
        from pitch_align.engine import Engine

        eng = Engine()
        res = eng.align_file(path)
        if not no_daemon:
            _spawn_daemon()
    if "error" in res:
        print(f"pitch-align: {res['error']}", file=sys.stderr)
        return 1
    sys.stdout.write(json.dumps(res) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

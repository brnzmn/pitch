"""Daemon resilience: a caller that gives up mid-request, and a caller that
connects and sends nothing, must not take down the warm daemon.

  python3 align/tests/disconnect_test.py

Uses the installed launcher and its daemon (starts it if needed). Stdlib only.
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time

HOME = os.environ.get("PITCH_ALIGN_HOME", os.path.expanduser("~/Library/Application Support/Pitch/align"))
BIN = os.path.join(HOME, "bin", "pitch-align")
SOCK = os.path.join(HOME, "run", "align.sock")
LOG = os.path.join(HOME, "run", "daemon.log")


def connect(timeout):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    s.connect(SOCK)
    return s


def call(msg, timeout=60):
    s = connect(timeout)
    try:
        s.sendall((json.dumps(msg) + "\n").encode())
        buf = b""
        while not buf.endswith(b"\n"):
            c = s.recv(1 << 16)
            if not c:
                break
            buf += c
        return json.loads(buf)
    finally:
        s.close()


def main():
    subprocess.run([BIN, "--warm"], check=True)
    for _ in range(120):
        try:
            before = call({"op": "ping"}, timeout=2)
            break
        except OSError:
            time.sleep(0.5)
    else:
        sys.exit("FAIL: daemon did not come up")
    print(f"daemon pid={before['pid']} code={before['code']}")
    log_start = os.path.getsize(LOG) if os.path.exists(LOG) else 0

    tmp = tempfile.mkdtemp(prefix="pitch-align-disc.")
    long_wav, short_wav = os.path.join(tmp, "long.wav"), os.path.join(tmp, "short.wav")
    text = "This sentence is repeated to make a long recording for the daemon test. " * 40
    for path, t in ((long_wav, text), (short_wav, "The quick brown fox jumps over the lazy dog.")):
        aiff = path[:-4] + ".aiff"
        subprocess.run(["say", "-o", aiff, t], check=True)
        subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", aiff, path], check=True)

    # 1. Impatient caller: send a long job, give up after 0.3 s, close.
    s = connect(0.3)
    s.sendall((json.dumps({"op": "align", "path": long_wav}) + "\n").encode())
    try:
        s.recv(1)
        sys.exit("FAIL: long job answered within 0.3 s; test did not exercise the disconnect")
    except socket.timeout:
        pass
    s.close()

    # 2. Silent caller: connects, never sends a request, stays open.
    silent = connect(60)

    # 3. A later caller must still be served, by the same process.
    t0 = time.time()
    after = call({"op": "ping"}, timeout=60)
    res = call({"op": "align", "path": short_wav}, timeout=60)
    dt = time.time() - t0
    silent.close()
    words = [w["word"] for w in res.get("words", [])]
    print(f"retry served in {dt:.1f}s: {' '.join(words)}")
    assert after["pid"] == before["pid"], f"daemon restarted: {before['pid']} -> {after['pid']}"
    assert {"quick", "brown", "fox", "lazy", "dog"} <= set(words), res

    with open(LOG, "rb") as f:
        f.seek(log_start)
        new_log = f.read().decode(errors="replace")
    drops = [l for l in new_log.splitlines() if "dropped client" in l]
    print("\n".join(drops))
    assert any("BrokenPipe" in l or "ConnectionReset" in l for l in drops), "disconnect not observed"
    assert any("timed out" in l or "timeout" in l.lower() for l in drops), "silent-client timeout not observed"

    for n in os.listdir(tmp):
        os.unlink(os.path.join(tmp, n))
    os.rmdir(tmp)
    print("PASS")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Program the Daylight Alarm over Wi-Fi through MicroPython's WebREPL.

Usage:
  tools/push.py                    upload everything in device/ and reset the board
  tools/push.py put FILE [FILE..]  upload files to the board's root (no reset)
  tools/push.py exec "CODE"        run one line of Python on the board, print output
  tools/push.py reset              hard-reset the board
  tools/push.py monitor            show what the running program prints (Ctrl-C to quit)

Options:
  --host HOST   board address (default daylight-alarm.local, or $DAYLIGHT_HOST)

The WebREPL password is read from device/secrets.py (WEBREPL_PASSWORD),
or from $DAYLIGHT_WEBREPL_PASSWORD if set. Standard library only.
"""

import argparse
import ast
import os
import select
import socket
import struct
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEVICE_DIR = ROOT / "device"
DEFAULT_HOST = os.environ.get("DAYLIGHT_HOST", "daylight-alarm.local")
PORT = 8266

FRAME_TXT = 0x81
FRAME_BIN = 0x82
OP_CLOSE = 0x8
PUT_FILE = 1
FILE_REC = "<2sBBQLH64s"
CHUNK = 1024


class WebREPL:
    def __init__(self, host, password, timeout=10):
        try:
            self.sock = socket.create_connection((host, PORT), timeout=timeout)
        except OSError as e:
            sys.exit(
                f"Can't reach {host}:{PORT} ({e}).\n"
                "Is the board powered and on Wi-Fi? If .local names don't resolve, "
                "pass --host with its IP address."
            )
        self.text = b""
        self.binbuf = b""
        self._handshake(host)
        self._login(password)

    # --- low level -------------------------------------------------------

    def _recv_exact(self, n):
        data = b""
        while len(data) < n:
            chunk = self.sock.recv(n - len(data))
            if not chunk:
                raise ConnectionError("connection closed by the board")
            data += chunk
        return data

    def _handshake(self, host):
        self.sock.sendall(
            b"GET / HTTP/1.1\r\nHost: " + host.encode() + b"\r\n"
            b"Connection: Upgrade\r\nUpgrade: websocket\r\n"
            b"Sec-WebSocket-Key: ZGF5bGlnaHRhbGFybTEyMw==\r\n\r\n"
        )
        resp = b""
        while not resp.endswith(b"\r\n\r\n"):
            resp += self._recv_exact(1)
        if b" 101 " not in resp.split(b"\r\n", 1)[0]:
            raise ConnectionError("WebREPL handshake failed: " + resp.decode(errors="replace"))

    def _read_frame(self):
        hdr = self._recv_exact(2)
        opcode = hdr[0] & 0x0F
        size = hdr[1] & 0x7F
        if size == 126:
            size = struct.unpack(">H", self._recv_exact(2))[0]
        elif size == 127:
            size = struct.unpack(">Q", self._recv_exact(8))[0]
        mask = self._recv_exact(4) if hdr[1] & 0x80 else None
        payload = self._recv_exact(size)
        if mask:
            payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        if opcode == OP_CLOSE:
            raise ConnectionError("board closed the connection")
        if opcode == 0x1:
            self.text += payload
        else:
            self.binbuf += payload

    def _write(self, data, frame):
        n = len(data)
        hdr = struct.pack(">BB", frame, n) if n < 126 else struct.pack(">BBH", frame, 126, n)
        self.sock.sendall(hdr + data)

    def read_text_until(self, markers, timeout=10):
        deadline = time.monotonic() + timeout
        while not any(m in self.text for m in markers):
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([self.sock], [], [], remaining)[0]:
                raise TimeoutError("no reply from the board, got: " + self.text.decode(errors="replace"))
            self._read_frame()
        out, self.text = self.text, b""
        return out

    def _read_bin(self, n):
        while len(self.binbuf) < n:
            self._read_frame()
        out, self.binbuf = self.binbuf[:n], self.binbuf[n:]
        return out

    def _expect_ok(self, what):
        sig, code = struct.unpack("<2sH", self._read_bin(4))
        if sig != b"WB" or code != 0:
            raise RuntimeError(f"{what} failed (board answered {sig!r}, code {code})")

    # --- commands --------------------------------------------------------

    def _login(self, password):
        self.read_text_until([b"Password: "])
        self._write(password.encode() + b"\r", FRAME_TXT)
        reply = self.read_text_until([b"WebREPL connected", b"Access denied"])
        if b"Access denied" in reply:
            sys.exit("WebREPL refused the password. Check WEBREPL_PASSWORD in device/secrets.py.")

    def put(self, local, remote):
        data = Path(local).read_bytes()
        name = remote.encode()
        if len(name) > 64:
            raise ValueError("remote path too long: " + remote)
        rec = struct.pack(FILE_REC, b"WA", PUT_FILE, 0, 0, len(data), len(name), name)
        self._write(rec[:10], FRAME_BIN)
        self._write(rec[10:], FRAME_BIN)
        self._expect_ok(f"starting upload of {remote}")
        for i in range(0, len(data), CHUNK):
            self._write(data[i : i + CHUNK], FRAME_BIN)
        self._expect_ok(f"upload of {remote}")
        print(f"  {local} -> {remote} ({len(data)} bytes)")

    def drain(self, seconds=0.3):
        """Read and discard whatever the board sends for a moment."""
        end = time.monotonic() + seconds
        while select.select([self.sock], [], [], max(0, end - time.monotonic()))[0]:
            self._read_frame()
        self.text = b""

    def interrupt(self):
        """Stop the running program (Ctrl-C) and get a fresh REPL prompt."""
        self._write(b"\x03", FRAME_TXT)
        time.sleep(0.2)
        self._write(b"\x03", FRAME_TXT)
        self.drain(0.5)
        self._write(b"\r", FRAME_TXT)
        self.read_text_until([b">>> "], timeout=5)
        self.drain(0.2)

    def exec(self, code):
        self.interrupt()
        self._write(code.encode() + b"\r", FRAME_TXT)
        out = self.read_text_until([b"\r\n>>> "], timeout=30)
        lines = out.decode(errors="replace").split("\r\n")
        return "\n".join(lines[1:-1])  # drop the echoed command and the prompt

    def monitor(self):
        """Print the board's output as it arrives, without interrupting it."""
        self.drain(0.3)  # skip the login banner
        self.sock.settimeout(None)  # wait as long as it takes for output
        try:
            while True:
                self._read_frame()
                if self.text:
                    sys.stdout.write(self.text.decode(errors="replace").replace("\r\n", "\n"))
                    sys.stdout.flush()
                    self.text = b""
        except KeyboardInterrupt:
            print()
        finally:
            self.sock.close()

    def reset(self):
        self.interrupt()
        self._write(b"import machine; machine.reset()\r", FRAME_TXT)
        time.sleep(0.5)
        self.sock.close()


def read_password():
    env = os.environ.get("DAYLIGHT_WEBREPL_PASSWORD")
    if env:
        return env
    secrets = DEVICE_DIR / "secrets.py"
    try:
        tree = ast.parse(secrets.read_text())
    except FileNotFoundError:
        sys.exit(f"{secrets} is missing; set WEBREPL_PASSWORD there.")
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "WEBREPL_PASSWORD" for t in node.targets
        ):
            return ast.literal_eval(node.value)
    sys.exit(f"WEBREPL_PASSWORD not found in {secrets}.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default=DEFAULT_HOST)
    sub = ap.add_subparsers(dest="cmd")
    p_put = sub.add_parser("put")
    p_put.add_argument("files", nargs="+")
    p_exec = sub.add_parser("exec")
    p_exec.add_argument("code")
    sub.add_parser("reset")
    sub.add_parser("sync")
    sub.add_parser("monitor")
    args = ap.parse_args()
    cmd = args.cmd or "sync"

    repl = WebREPL(args.host, read_password())
    if cmd == "sync":
        files = sorted(p for p in DEVICE_DIR.glob("*.py") if p.is_file())
        print(f"Uploading {len(files)} files to {args.host}:")
        for f in files:
            repl.put(f, "/" + f.name)
        print("Resetting the board...")
        repl.reset()
    elif cmd == "put":
        for f in args.files:
            repl.put(f, "/" + Path(f).name)
    elif cmd == "exec":
        print(repl.exec(args.code))
    elif cmd == "monitor":
        print(f"Watching {args.host}, Ctrl-C to stop.")
        repl.monitor()
    elif cmd == "reset":
        repl.reset()
        print("Board is resetting.")


if __name__ == "__main__":
    main()

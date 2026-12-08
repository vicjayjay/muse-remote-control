#!/usr/bin/env python3
"""muse-remote bridge — the hub every Muse Remote client talks to.

One process, zero dependencies (Python 3.10+ standard library only):

- Serves the laptop client page at  GET /
- WebSocket endpoint at /ws speaking protocol/PROTOCOL.md
- HTTP JSON at /state (GET/POST) and /healthz

The bridge is the single source of truth for the session: it holds Muse's
current state, the latest display line, and a bounded event history (last 50)
server-side, and broadcasts every change to every connected client — the
StickS3, the laptop page, a phone, a simulator are all just views.

The bridge is a mailbox, not a brain. In its home directory
(~/.muse-remote/ unless MUSE_REMOTE_HOME is set) it keeps:

  state.json   current Muse state (write it, or POST /state, to update)
  inbox.jsonl  one record per device command / voice capture / action
  audio/       saved push-to-talk captures

Configuration (environment):
  MUSE_REMOTE_HOME           data directory (default ~/.muse-remote)
  MUSE_REMOTE_PORT           listen port (default 8765)
  MUSE_REMOTE_BIND           bind address (default 0.0.0.0)
  MUSE_REMOTE_TOKEN          optional shared secret required in `hello`
  MUSE_REMOTE_TRANSCRIBE_CMD command run on each saved capture, with {file}
                             substituted; its stdout becomes the transcript,
                             e.g.  whisper {file} --model tiny -f txt
                             Unset: captures are stored, not transcribed.
"""

import asyncio
import base64
import json
import os
import sys
import time
import uuid
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wsproto  # noqa: E402

VERSION = "muse-remote-bridge/0.1.0"
STATES = ("idle", "working", "waiting", "done", "error")
HISTORY_MAX = 50
MAX_CAPTURE_BYTES = 25 * 1024 * 1024
EXT_BY_FORMAT = {
    "pcm16": ".pcm", "wav": ".wav", "webm-opus": ".webm",
    "mp3": ".mp3", "m4a": ".m4a",
}

HOME = Path(os.environ.get(
    "MUSE_REMOTE_HOME", Path.home() / ".muse-remote")).expanduser()
PORT = int(os.environ.get("MUSE_REMOTE_PORT", "8765"))
BIND = os.environ.get("MUSE_REMOTE_BIND", "0.0.0.0")
TOKEN = os.environ.get("MUSE_REMOTE_TOKEN", "")
TRANSCRIBE_CMD = os.environ.get("MUSE_REMOTE_TRANSCRIBE_CMD", "")
WEB_PAGE = Path(__file__).resolve().parent / "web" / "index.html"


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Session:
    """The shared session state — the one thing every client renders."""

    def __init__(self):
        self.state = "idle"
        self.text = ""
        self.display = None  # {"line1": ..., "line2": ...} or None
        self.history = deque(maxlen=HISTORY_MAX)
        self._seq = 0
        self.load_state_file()

    # -- state file ------------------------------------------------------
    def state_file(self) -> Path:
        return HOME / "state.json"

    def load_state_file(self):
        try:
            data = json.loads(self.state_file().read_text())
            if data.get("state") in STATES:
                self.state = data["state"]
                self.text = str(data.get("text", ""))[:200]
        except (OSError, ValueError):
            pass

    def save_state_file(self):
        HOME.mkdir(parents=True, exist_ok=True)
        tmp = self.state_file().with_suffix(".tmp")
        tmp.write_text(json.dumps(
            {"state": self.state, "text": self.text, "ts": now_iso()}))
        tmp.replace(self.state_file())

    # -- mutations (each returns the messages to broadcast) ---------------
    def set_state(self, state: str, text: str):
        self.state, self.text = state, text
        self.save_state_file()
        event = self.add_event("state", "bridge", text or state)
        return [{"v": 1, "type": "state", "state": state, "text": text,
                 "ts": now_iso()},
                {"v": 1, "type": "event", "event": event}]

    def set_display(self, line1: str, line2: str = ""):
        self.display = {"line1": line1, "line2": line2}
        return [{"v": 1, "type": "display", "line1": line1, "line2": line2,
                 "ts": now_iso()}]

    def add_event(self, kind: str, device: str, summary: str) -> dict:
        self._seq += 1
        event = {"seq": self._seq, "ts": now_iso(), "kind": kind,
                 "device": device, "summary": summary[:200]}
        self.history.append(event)
        return event

    def snapshot(self) -> dict:
        return {"v": 1, "type": "state_snapshot", "state": self.state,
                "text": self.text, "display": self.display,
                "history": list(self.history), "ts": now_iso()}


class Device:
    """One connected client."""

    def __init__(self, writer):
        self.writer = writer
        self.device_id = "unknown"
        self.name = "unknown"
        self.kind = "unknown"
        self.capture = None  # {"id", "format", "chunks", "bytes"}
        self._send_lock = asyncio.Lock()

    async def send_json(self, msg: dict):
        data = json.dumps(msg).encode()
        async with self._send_lock:
            self.writer.write(wsproto.encode_frame(data, wsproto.OP_TEXT))
            await self.writer.drain()

    async def send_frame(self, frame: bytes):
        async with self._send_lock:
            self.writer.write(frame)
            await self.writer.drain()


class Bridge:
    def __init__(self):
        self.session = Session()
        self.devices = set()
        self._state_mtime = None

    # -- plumbing ---------------------------------------------------------
    def log(self, msg: str):
        print(f"[bridge {now_iso()}] {msg}", flush=True)

    def inbox(self, record: dict):
        HOME.mkdir(parents=True, exist_ok=True)
        with open(HOME / "inbox.jsonl", "a") as fh:
            fh.write(json.dumps(record) + "\n")

    async def broadcast(self, msgs):
        for msg in msgs:
            for dev in list(self.devices):
                try:
                    await dev.send_json(msg)
                except (ConnectionError, OSError):
                    self.devices.discard(dev)

    # -- state file watcher (Muse side can just write the file) ---------
    async def watch_state_file(self):
        path = self.session.state_file()
        while True:
            await asyncio.sleep(0.25)
            try:
                mtime = path.stat().st_mtime
            except OSError:
                continue
            if self._state_mtime is None:
                # First sight of the file (it may have been created after we
                # started): adopt it as the baseline AND apply it if it
                # differs from what we hold.
                self._state_mtime = mtime
                before = (self.session.state, self.session.text)
                self.session.load_state_file()
                after = (self.session.state, self.session.text)
                if after != before:
                    self.log(f"state.json appeared -> {after[0]}: {after[1]}")
                    await self.broadcast([
                        {"v": 1, "type": "state", "state": after[0],
                         "text": after[1], "ts": now_iso()},
                        {"v": 1, "type": "event",
                         "event": self.session.add_event(
                             "state", "bridge", after[1] or after[0])}])
                continue
            if mtime != self._state_mtime:
                self._state_mtime = mtime
                before = (self.session.state, self.session.text)
                self.session.load_state_file()
                after = (self.session.state, self.session.text)
                if after != before:
                    self.log(f"state.json changed -> {after[0]}: {after[1]}")
                    await self.broadcast([
                        {"v": 1, "type": "state", "state": after[0],
                         "text": after[1], "ts": now_iso()},
                        {"v": 1, "type": "event",
                         "event": self.session.add_event(
                             "state", "bridge", after[1] or after[0])}])

    # -- transcription ------------------------------------------------------
    async def transcribe(self, path: Path):
        if not TRANSCRIBE_CMD:
            return None
        cmd = TRANSCRIBE_CMD.replace("{file}", str(path))
        try:
            proc = await asyncio.create_subprocess_shell(
                cmd, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL)
            out, _ = await asyncio.wait_for(proc.communicate(), timeout=120)
            text = out.decode(errors="replace").strip()
            return text or None
        except (OSError, asyncio.TimeoutError) as exc:
            self.log(f"transcriber failed: {exc}")
            return None

    # -- device message handling -------------------------------------------
    async def on_hello(self, dev: Device, msg: dict):
        if TOKEN and msg.get("token") != TOKEN:
            await dev.send_json({"v": 1, "type": "ack", "id": "hello",
                                 "ok": False, "detail": "bad token"})
            self.log(f"rejected hello from {msg.get('device_id')} (bad token)")
            return
        dev.device_id = str(msg.get("device_id", "unknown"))[:64]
        dev.name = str(msg.get("name", dev.device_id))[:64]
        dev.kind = str(msg.get("kind", "unknown"))[:32]
        self.devices.add(dev)
        self.log(f"hello: {dev.name} ({dev.kind}, {dev.device_id})")
        await dev.send_json({"v": 1, "type": "welcome",
                             "session": uuid.uuid4().hex[:12],
                             "server": VERSION})
        await dev.send_json(self.session.snapshot())

    async def on_ptt_end(self, dev: Device, msg: dict):
        cap, dev.capture = dev.capture, None
        if cap is None or cap["id"] != msg.get("id"):
            await dev.send_json({"v": 1, "type": "ack", "id": msg.get("id"),
                                 "ok": False, "detail": "no open capture"})
            return
        audio_dir = HOME / "audio"
        audio_dir.mkdir(parents=True, exist_ok=True)
        ext = EXT_BY_FORMAT.get(cap["format"], ".bin")
        path = audio_dir / f"{cap['id']}{ext}"
        data = b"".join(cap["chunks"])
        truncated = len(data) > MAX_CAPTURE_BYTES
        path.write_bytes(data[:MAX_CAPTURE_BYTES])
        transcript = await self.transcribe(path)
        record = {"kind": "voice", "device": dev.device_id,
                  "ts": now_iso(), "id": cap["id"], "file": str(path),
                  "format": cap["format"], "bytes": len(data),
                  "transcript": transcript, "truncated": truncated}
        self.inbox(record)
        event = self.session.add_event(
            "voice", dev.device_id, transcript or "voice note")
        await self.broadcast([{"v": 1, "type": "event", "event": event}])
        detail = (f"heard: {transcript}" if transcript
                  else "stored (no transcriber configured)")
        await dev.send_json({"v": 1, "type": "ack", "id": cap["id"],
                             "ok": True, "detail": detail})
        self.log(f"voice from {dev.name}: {len(data)} B -> {detail}")

    async def on_message(self, dev: Device, msg: dict):
        mtype = msg.get("type")
        if mtype == "hello":
            await self.on_hello(dev, msg)
        elif mtype == "ptt_start":
            dev.capture = {"id": str(msg.get("id", "")),
                           "format": str(msg.get("format", "pcm16")),
                           "chunks": [], "bytes": 0}
        elif mtype == "audio_chunk":
            if dev.capture is not None:
                try:
                    chunk = base64.b64decode(msg.get("data_b64", ""))
                except ValueError:
                    chunk = b""
                dev.capture["chunks"].append(chunk)
                dev.capture["bytes"] += len(chunk)
        elif mtype == "ptt_end":
            await self.on_ptt_end(dev, msg)
        elif mtype == "command":
            text = str(msg.get("text", "")).strip()
            if text:
                self.inbox({"kind": "command", "device": dev.device_id,
                            "ts": now_iso(), "id": msg.get("id"),
                            "text": text})
                event = self.session.add_event("command", dev.device_id, text)
                await self.broadcast(
                    [{"v": 1, "type": "event", "event": event}])
                self.log(f"command from {dev.name}: {text}")
            await dev.send_json({"v": 1, "type": "ack", "id": msg.get("id"),
                                 "ok": bool(text),
                                 "detail": "queued" if text else "empty"})
        elif mtype == "action":
            action = str(msg.get("action", ""))[:32]
            self.inbox({"kind": "action", "device": dev.device_id,
                        "ts": now_iso(), "id": msg.get("id"),
                        "action": action})
            event = self.session.add_event("action", dev.device_id, action)
            msgs = [{"v": 1, "type": "event", "event": event}]
            if action == "stop":
                msgs += self.session.set_display(
                    "Stop requested", f"by {dev.name}")
            await self.broadcast(msgs)
            if action == "status":
                await dev.send_json(
                    {"v": 1, "type": "state", "state": self.session.state,
                     "text": self.session.text, "ts": now_iso()})
            await dev.send_json({"v": 1, "type": "ack", "id": msg.get("id"),
                                 "ok": True, "detail": f"action: {action}"})
            self.log(f"action from {dev.name}: {action}")
        # unknown types are ignored by design (protocol v1)

    # -- connection handling -------------------------------------------------
    async def handle(self, reader, writer):
        peer = writer.get_extra_info("peername")
        try:
            request = await self._read_http_request(reader)
            if request is None:
                writer.close()
                return
            method, path, headers, body = request
            upgrade = headers.get("upgrade", "").lower() == "websocket"
            if upgrade and path.startswith("/ws"):
                await self._upgrade(reader, writer, headers)
                await self._ws_loop(reader, writer)
            else:
                await self._http(method, path, body, writer)
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            self.devices = {d for d in self.devices if d.writer is not writer}
            try:
                writer.close()
            except OSError:
                pass
        self.log(f"closed connection from {peer}")

    async def _read_http_request(self, reader):
        try:
            line = await asyncio.wait_for(reader.readline(), timeout=15)
        except asyncio.TimeoutError:
            return None
        if not line:
            return None
        parts = line.decode("latin-1").split()
        if len(parts) < 2:
            return None
        method, path = parts[0], parts[1]
        headers = {}
        while True:
            line = await reader.readline()
            if line in (b"\r\n", b"\n", b""):
                break
            if b":" in line:
                key, value = line.decode("latin-1").split(":", 1)
                headers[key.strip().lower()] = value.strip()
        body = b""
        length = int(headers.get("content-length", "0") or "0")
        if length:
            body = await reader.readexactly(length)
        return method, path, headers, body

    async def _upgrade(self, reader, writer, headers):
        key = headers.get("sec-websocket-key", "")
        accept = wsproto.accept_key(key)
        writer.write((
            "HTTP/1.1 101 Switching Protocols\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Accept: {accept}\r\n\r\n").encode())
        await writer.drain()

    async def _http(self, method, path, body, writer):
        if method == "GET" and path in ("/", "/index.html"):
            payload = WEB_PAGE.read_bytes()
            ctype = "text/html; charset=utf-8"
        elif method == "GET" and path == "/healthz":
            payload = json.dumps({"ok": True}).encode()
            ctype = "application/json"
        elif method == "GET" and path == "/state":
            payload = json.dumps(
                {"state": self.session.state,
                 "text": self.session.text}).encode()
            ctype = "application/json"
        elif method == "POST" and path == "/state":
            try:
                data = json.loads(body or b"{}")
            except ValueError:
                data = {}
            state = data.get("state")
            if state not in STATES:
                return await self._http_reply(
                    writer, 400, b'{"ok": false, "error": "bad state"}',
                    "application/json")
            msgs = self.session.set_state(state, str(data.get("text", "")))
            if isinstance(data.get("display"), dict):
                msgs += self.session.set_display(
                    str(data["display"].get("line1", "")),
                    str(data["display"].get("line2", "")))
            await self.broadcast(msgs)
            self.log(f"state set via HTTP: {state}")
            payload = json.dumps({"ok": True}).encode()
            ctype = "application/json"
        else:
            return await self._http_reply(writer, 404, b"not found",
                                          "text/plain")
        await self._http_reply(writer, 200, payload, ctype)

    async def _http_reply(self, writer, status, payload, ctype):
        reason = {200: "OK", 400: "Bad Request", 404: "Not Found"}[status]
        writer.write((
            f"HTTP/1.1 {status} {reason}\r\n"
            f"Content-Type: {ctype}\r\n"
            f"Content-Length: {len(payload)}\r\n"
            "Connection: close\r\n\r\n").encode() + payload)
        await writer.drain()

    async def _ws_loop(self, reader, writer):
        dev = Device(writer)
        decoder = wsproto.FrameDecoder()
        reassembler = wsproto.MessageReassembler()
        last_pong = time.monotonic()
        while True:
            try:
                data = await asyncio.wait_for(reader.read(65536), timeout=30)
            except asyncio.TimeoutError:
                if time.monotonic() - last_pong > 40:
                    break
                await dev.send_frame(wsproto.encode_frame(
                    b"", wsproto.OP_PING))
                continue
            if not data:
                break
            stop = False
            for frame in decoder.feed(data):
                for kind, *rest in reassembler.feed(frame):
                    if kind == "ping":
                        await dev.send_frame(wsproto.encode_frame(
                            rest[0], wsproto.OP_PONG))
                    elif kind == "pong":
                        last_pong = time.monotonic()
                    elif kind == "close":
                        stop = True
                    elif kind == "message":
                        opcode, payload = rest
                        if opcode == wsproto.OP_BINARY:
                            if dev.capture is not None:
                                dev.capture["chunks"].append(payload)
                                dev.capture["bytes"] += len(payload)
                        else:
                            try:
                                msg = json.loads(payload)
                            except ValueError:
                                continue
                            await self.on_message(dev, msg)
                if stop:
                    break
            if stop:
                break


async def main():
    HOME.mkdir(parents=True, exist_ok=True)
    bridge = Bridge()
    server = await asyncio.start_server(bridge.handle, BIND, PORT)
    bridge.log(f"{VERSION} listening on {BIND}:{PORT}, home={HOME}")
    if TOKEN:
        bridge.log("token auth enabled")
    if not TRANSCRIBE_CMD:
        bridge.log("no transcriber configured — captures stored only "
                   "(set MUSE_REMOTE_TRANSCRIBE_CMD to enable)")
    async with server:
        await asyncio.gather(server.serve_forever(),
                             bridge.watch_state_file())


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass

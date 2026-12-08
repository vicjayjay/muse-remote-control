#!/usr/bin/env python3
"""simulator — a software Muse Remote device.

Speaks the exact protocol in protocol/PROTOCOL.md, so it proves the loop for
every client type (hardware, laptop, phone) without any hardware:

    python3 simulator.py [--host 127.0.0.1] [--port 8765] [--name sim-1]

The scripted run: connect + hello, take the snapshot, ask for status, send a
typed command, push-to-talk a short generated WAV, press "approve" — printing
everything the bridge sends back (welcome, snapshot, states, events, acks).

The SimClient class is also imported by demo.py for the multi-client sync
test.
"""

import argparse
import asyncio
import base64
import io
import json
import math
import os
import struct
import sys
import uuid
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wsproto  # noqa: E402


def make_wav(seconds: float = 0.5, freq: float = 440.0,
             rate: int = 16000) -> bytes:
    """A tiny valid WAV (a sine blip) — stand-in microphone audio."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        frames = b"".join(
            struct.pack("<h", int(12000 * math.sin(2 * math.pi * freq * i / rate)))
            for i in range(int(seconds * rate)))
        wav.writeframes(frames)
    return buf.getvalue()


class SimClient:
    """A minimal protocol client over a raw asyncio TCP connection."""

    def __init__(self, host: str, port: int, name: str, kind: str = "simulator",
                 token: str = "", verbose: bool = True):
        self.host, self.port = host, port
        self.name = name
        self.kind = kind
        self.token = token
        self.verbose = verbose
        self.received = []          # every JSON message, in order
        self._waiters = []          # (predicate, Future)
        self._reader = None
        self._writer = None

    # -- output / waiting ---------------------------------------------------
    def _print(self, msg: dict):
        if self.verbose:
            print(f"[{self.name}] <- {json.dumps(msg)}", flush=True)

    def _note(self, text: str):
        if self.verbose:
            print(f"[{self.name}] {text}", flush=True)

    async def wait_for(self, predicate, timeout: float = 10.0):
        """Wait until a received message satisfies predicate(msg)."""
        for msg in self.received:
            if predicate(msg):
                return msg
        fut = asyncio.get_running_loop().create_future()
        self._waiters.append((predicate, fut))
        try:
            return await asyncio.wait_for(fut, timeout)
        finally:
            self._waiters = [(p, f) for p, f in self._waiters if f is not fut]

    def saw(self, predicate) -> bool:
        return any(predicate(m) for m in self.received)

    # -- connection -----------------------------------------------------------
    async def connect(self):
        self._reader, self._writer = await asyncio.open_connection(
            self.host, self.port)
        key = base64.b64encode(os.urandom(16)).decode()
        self._writer.write((
            "GET /ws HTTP/1.1\r\n"
            f"Host: {self.host}:{self.port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n").encode())
        await self._writer.drain()
        # Read the handshake response headers.
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = await self._reader.read(1024)
            if not chunk:
                raise ConnectionError("bridge closed during handshake")
            buf += chunk
        status = buf.split(b"\r\n", 1)[0]
        if b"101" not in status:
            raise ConnectionError(f"handshake failed: {status!r}")
        self._task = asyncio.create_task(self._read_loop())
        await self.send_json({
            "v": 1, "type": "hello", "device_id": self.name,
            "name": self.name, "kind": self.kind,
            "caps": ["audio", "display", "actions"], "fw": "sim-0.1.0",
            **({"token": self.token} if self.token else {})})
        await self.wait_for(lambda m: m.get("type") == "state_snapshot")
        self._note("connected; snapshot received")

    async def _read_loop(self):
        decoder = wsproto.FrameDecoder()
        reassembler = wsproto.MessageReassembler()
        try:
            while True:
                data = await self._reader.read(65536)
                if not data:
                    break
                for frame in decoder.feed(data):
                    for kind, *rest in reassembler.feed(frame):
                        if kind == "ping":
                            await self._send_frame(rest[0], wsproto.OP_PONG)
                        elif kind == "message":
                            opcode, payload = rest
                            if opcode != wsproto.OP_TEXT:
                                continue
                            msg = json.loads(payload)
                            self.received.append(msg)
                            self._print(msg)
                            for pred, fut in list(self._waiters):
                                if not fut.done() and pred(msg):
                                    fut.set_result(msg)
        except (ConnectionError, asyncio.CancelledError):
            pass

    async def _send_frame(self, payload: bytes, opcode: int):
        mask = os.urandom(4)
        self._writer.write(wsproto.encode_frame(payload, opcode, mask))
        await self._writer.drain()

    async def send_json(self, msg: dict):
        if self.verbose:
            print(f"[{self.name}] -> {json.dumps(msg)}", flush=True)
        await self._send_frame(json.dumps(msg).encode(), wsproto.OP_TEXT)

    async def send_binary(self, data: bytes):
        await self._send_frame(data, wsproto.OP_BINARY)

    async def close(self):
        if self._writer is not None:
            self._writer.close()
        if getattr(self, "_task", None):
            self._task.cancel()

    # -- protocol verbs -------------------------------------------------------
    async def command(self, text: str) -> dict:
        cid = uuid.uuid4().hex[:8]
        await self.send_json({"v": 1, "type": "command", "id": cid,
                              "text": text})
        return await self.wait_for(
            lambda m: m.get("type") == "ack" and m.get("id") == cid)

    async def action(self, action: str) -> dict:
        cid = uuid.uuid4().hex[:8]
        await self.send_json({"v": 1, "type": "action", "id": cid,
                              "action": action})
        return await self.wait_for(
            lambda m: m.get("type") == "ack" and m.get("id") == cid)

    async def ptt_wav(self, wav_bytes: bytes) -> dict:
        cid = uuid.uuid4().hex[:8]
        await self.send_json({"v": 1, "type": "ptt_start", "id": cid,
                              "format": "wav", "sample_rate": 16000})
        half = len(wav_bytes) // 2
        await self.send_binary(wav_bytes[:half])
        await self.send_binary(wav_bytes[half:])
        await self.send_json({"v": 1, "type": "ptt_end", "id": cid,
                              "bytes": len(wav_bytes),
                              "duration_ms": 500})
        return await self.wait_for(
            lambda m: m.get("type") == "ack" and m.get("id") == cid)


async def scripted_run(host: str, port: int, name: str):
    client = SimClient(host, port, name)
    await client.connect()
    ack = await client.action("status")
    client._note(f"status ack: {ack.get('detail')}")
    ack = await client.command("book the ferry for Friday")
    client._note(f"command ack: {ack.get('detail')}")
    ack = await client.ptt_wav(make_wav())
    client._note(f"ptt ack: {ack.get('detail')}")
    ack = await client.action("approve")
    client._note(f"approve ack: {ack.get('detail')}")
    await asyncio.sleep(0.3)
    await client.close()
    print(f"[{name}] scripted run complete", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--name", default="sim-1")
    args = parser.parse_args()
    asyncio.run(scripted_run(args.host, args.port, args.name))


if __name__ == "__main__":
    main()

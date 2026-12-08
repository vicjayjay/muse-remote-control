"""Minimal RFC 6455 WebSocket framing, shared by the bridge and its clients.

Zero-dependency (Python standard library only). Implements just what the
muse-remote protocol needs: handshake accept key, frame encode/decode with
masking, and message reassembly across fragmented frames.
"""

import base64
import hashlib
import struct

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

OP_CONT = 0x0
OP_TEXT = 0x1
OP_BINARY = 0x2
OP_CLOSE = 0x8
OP_PING = 0x9
OP_PONG = 0xA


def accept_key(client_key: str) -> str:
    """Sec-WebSocket-Accept value for a client's Sec-WebSocket-Key."""
    digest = hashlib.sha1((client_key + WS_GUID).encode("ascii")).digest()
    return base64.b64encode(digest).decode("ascii")


def encode_frame(payload: bytes, opcode: int = OP_TEXT, mask_key: bytes = None) -> bytes:
    """Serialize one frame. Clients must pass a 4-byte mask_key; servers don't."""
    header = bytearray()
    header.append(0x80 | opcode)  # FIN set — we never fragment on send
    mask_bit = 0x80 if mask_key else 0x00
    n = len(payload)
    if n < 126:
        header.append(mask_bit | n)
    elif n < 65536:
        header.append(mask_bit | 126)
        header += struct.pack(">H", n)
    else:
        header.append(mask_bit | 127)
        header += struct.pack(">Q", n)
    if mask_key:
        header += mask_key
        payload = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))
    return bytes(header) + payload


class FrameDecoder:
    """Incremental frame parser: feed bytes, get back complete frames."""

    def __init__(self):
        self._buf = bytearray()

    def feed(self, data: bytes):
        self._buf += data
        frames = []
        while True:
            frame = self._try_parse()
            if frame is None:
                break
            frames.append(frame)
        return frames

    def _try_parse(self):
        buf = self._buf
        if len(buf) < 2:
            return None
        fin = bool(buf[0] & 0x80)
        opcode = buf[0] & 0x0F
        masked = bool(buf[1] & 0x80)
        length = buf[1] & 0x7F
        idx = 2
        if length == 126:
            if len(buf) < idx + 2:
                return None
            length = struct.unpack(">H", bytes(buf[idx:idx + 2]))[0]
            idx += 2
        elif length == 127:
            if len(buf) < idx + 8:
                return None
            length = struct.unpack(">Q", bytes(buf[idx:idx + 8]))[0]
            idx += 8
        mask = None
        if masked:
            if len(buf) < idx + 4:
                return None
            mask = bytes(buf[idx:idx + 4])
            idx += 4
        if len(buf) < idx + length:
            return None
        payload = bytes(buf[idx:idx + length])
        del buf[:idx + length]
        if mask:
            payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        return (fin, opcode, payload)


class MessageReassembler:
    """Turns frames into complete messages, handling fragmentation.

    feed(frame) returns a list of events:
      ("message", opcode, payload)  — a complete text/binary message
      ("ping", payload)             — answer with a pong
      ("pong", payload)
      ("close", payload)
    """

    def __init__(self):
        self._frag_opcode = None
        self._frag_parts = []

    def feed(self, frame):
        fin, opcode, payload = frame
        events = []
        if opcode == OP_PING:
            events.append(("ping", payload))
        elif opcode == OP_PONG:
            events.append(("pong", payload))
        elif opcode == OP_CLOSE:
            events.append(("close", payload))
        elif opcode == OP_CONT:
            if self._frag_opcode is not None:
                self._frag_parts.append(payload)
                if fin:
                    events.append(("message", self._frag_opcode,
                                   b"".join(self._frag_parts)))
                    self._frag_opcode = None
                    self._frag_parts = []
        else:  # OP_TEXT / OP_BINARY
            if fin:
                events.append(("message", opcode, payload))
            else:
                self._frag_opcode = opcode
                self._frag_parts = [payload]
        return events

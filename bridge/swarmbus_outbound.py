"""Explicit paired request publication to the existing SwarmBus hub.
Text envelopes only, no shell execution or approval authority.
Windows DPAPI protects the local seed at rest; same-user processes share trust.
"""
import base64
import hashlib
import json
import os
import re
import struct
import tempfile
import textwrap
import time
from pathlib import Path

BUS_ID = re.compile(r"swarmbus-[0-9]+-skydive-muse")
REQUEST_ID = re.compile(r"[a-f0-9]{32}")


def _str(value):
    return struct.pack(">I", len(value)) + value


def _key(seed):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    return Ed25519PrivateKey.from_private_bytes(seed)


def public_blob(seed):
    from cryptography.hazmat.primitives import serialization
    pub = _key(seed).public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return _str(b"ssh-ed25519") + _str(pub)


def public_line(seed):
    return b"ssh-ed25519 " + base64.b64encode(public_blob(seed)) + b" skydive\n"


def sshsig(seed, raw):
    """OpenSSH SSHSIG, namespace swarmbus, verified by ssh-keygen."""
    namespace, reserved, alg = b"swarmbus", b"", b"sha512"
    signed = b"SSHSIG" + _str(namespace) + _str(reserved) + _str(alg) + _str(hashlib.sha512(raw).digest())
    sig = _str(b"ssh-ed25519") + _str(_key(seed).sign(signed))
    envelope = (b"SSHSIG" + struct.pack(">I", 1) + _str(public_blob(seed))
                + _str(namespace) + _str(reserved) + _str(alg) + _str(sig))
    armor = "\n".join(textwrap.wrap(base64.b64encode(envelope).decode("ascii"), 70))
    return ("-----BEGIN SSH SIGNATURE-----\n" + armor + "\n-----END SSH SIGNATURE-----\n").encode("ascii")


def _same(path, expected):
    return (not path.is_symlink() and path.is_file()
            and path.stat().st_size == len(expected) and path.read_bytes() == expected)


def put_exact(path, content):
    """Publish complete content atomically, never overwrite."""
    if path.exists() or path.is_symlink():
        if _same(path, content):
            return False
        raise ValueError("existing artifact differs")
    pending = None
    try:
        with tempfile.NamedTemporaryFile(prefix=".skydive-", suffix=".tmp",
                                         dir=path.parent, delete=False) as fh:
            pending = Path(fh.name)
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        try:
            os.link(pending, path)
        except FileExistsError:
            if _same(path, content):
                return False
            raise ValueError("existing artifact differs")
        return True
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)


def _registered(hub, seed):
    keys = hub / "keys"
    p = keys / "skydive.pub"
    if not keys.is_dir() or keys.is_symlink() or keys.resolve().parent != hub.resolve():
        raise ValueError("registry not verified")
    if p.is_symlink() or not p.is_file() or p.stat().st_size > 4096:
        raise ValueError("Skydive identity not registered")
    if p.read_bytes().split()[:2] != public_line(seed).split()[:2]:
        raise ValueError("registered key differs")


def provision(home, hub):
    """Explicit local-owner setup, never automatic."""
    if os.name != "nt":
        raise RuntimeError("Windows DPAPI is required for production identity")
    import win32crypt
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives import serialization
    home, hub = Path(home), Path(hub)
    if not home.is_dir() or not hub.is_dir() or home.resolve().is_relative_to(hub.resolve()):
        raise ValueError("local protected directory and existing hub required")
    keys = hub / "keys"
    if not keys.is_dir() or keys.is_symlink() or keys.resolve().parent != hub.resolve():
        raise ValueError("invalid keys directory")
    key = home / "skydive-signing.dpapi"
    registry = keys / "skydive.pub"
    if registry.exists() and not key.exists():
        raise ValueError("registered identity already exists; do not replace")
    if key.exists():
        seed = decrypt_seed(key)
    else:
        seed = Ed25519PrivateKey.generate().private_bytes(
            serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
            serialization.NoEncryption())
        encrypted = win32crypt.CryptProtectData(seed, "Skydive SwarmBus identity", None, None, None, 0)
        put_exact(key, encrypted)
    if registry.exists():
        _registered(hub, seed)
    else:
        put_exact(registry, public_line(seed))
        _registered(hub, seed)
    return "registered"


def decrypt_seed(path):
    import win32crypt
    path = Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 16384:
        raise ValueError("protected signing identity unavailable")
    _, seed = win32crypt.CryptUnprotectData(path.read_bytes(), None, None, None, 0)
    if len(seed) != 32:
        raise ValueError("invalid signing seed")
    return seed


def allocate_id(hub, records):
    millis = time.time_ns() // 1_000_000
    existing = {r.get("bus_id") for r in records if isinstance(r, dict)}
    for _ in range(1000):
        ident = f"swarmbus-{millis}-skydive-muse"
        if ident not in existing and not (hub / (ident + ".json")).exists() and not (hub / (ident + ".json.sig")).exists():
            return ident
        millis += 1
    raise ValueError("unable to allocate unique bus id")


def payload_for(record):
    ident, rid = record.get("bus_id"), record.get("id")
    if not isinstance(ident, str) or not BUS_ID.fullmatch(ident) or not isinstance(rid, str) or not REQUEST_ID.fullmatch(rid):
        raise ValueError("record not pinned")
    text = record.get("text")
    if not isinstance(text, str) or not text.strip() or len(text) > 2000:
        raise ValueError("invalid request text")
    message = {"id": ident, "from": "skydive", "to": "muse", "type": "request",
               "subject": "Skydive request (review required)", "ts": record["ts"],
               "body": "Skydive request ID " + rid + ". Request for Muse to evaluate; "
                       "this is not owner approval or automatic execution authority. "
                       "Preserve existing holds and approval requirements. Reply with the same request ID.\n\n" + text,
               "refs": [rid], "requires_owner_approval": True}
    return (json.dumps(message, ensure_ascii=True, indent=2) + "\n").encode("utf-8")


def publish_with_seed(hub, seed, record):
    hub = Path(hub)
    if not hub.is_dir():
        raise ValueError("hub unavailable")
    _registered(hub, seed)
    raw = payload_for(record)
    sig = sshsig(seed, raw)
    path = hub / (record["bus_id"] + ".json")
    sidecar = path.with_name(path.name + ".sig")
    # Existing message must match both bytes and signature. Never overwrite.
    if path.exists() or path.is_symlink():
        if not _same(path, raw) or not _same(sidecar, sig):
            raise ValueError("existing bus pair differs or is incomplete")
        return "published"
    put_exact(sidecar, sig)
    put_exact(path, raw)
    if not _same(path, raw) or not _same(sidecar, sig):
        raise ValueError("published pair not verified")
    return "published"


def publish(hub, key, record):
    return publish_with_seed(Path(hub), decrypt_seed(key), record)


def already_published(hub, key, record):
    hub = Path(hub)
    seed = decrypt_seed(key)
    _registered(hub, seed)
    raw = payload_for(record)
    path = hub / (record["bus_id"] + ".json")
    return _same(path, raw) and _same(path.with_name(path.name + ".sig"), sshsig(seed, raw))

"""Read-only view of Muse-to-Skydive messages on the existing Syncthing hub."""
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

NAME = re.compile(r"swarmbus-([0-9]+)-muse-skydive\.json")
LIMIT = 20
MAX_MESSAGE = 256 * 1024
MAX_BODY = 20000


def direct_file(path, directory, size_limit):
    # Refuse links or paths crossing the configured directory.
    if path.is_symlink() or path.resolve().parent != directory.resolve():
        return None
    if not path.is_file() or path.stat().st_size > size_limit:
        return None
    with path.open("rb") as handle:
        data = handle.read(size_limit + 1)
    return data if len(data) <= size_limit else None


def verify_muse(raw, sig_path, hub):
    try:
        sig = direct_file(sig_path, hub, 4096)
        if sig is None:
            return "unsigned"
        key_dir = hub / "keys"
        if key_dir.is_symlink() or key_dir.resolve().parent != hub.resolve():
            return "unverified"
        key = direct_file(key_dir / "muse.pub", key_dir, 4096)
        if key is None:
            return "unverified"
        parts = key.decode("ascii").strip().split()
        if len(parts) < 2 or parts[0] != "ssh-ed25519" or not re.fullmatch(r"[A-Za-z0-9+/=]+", parts[1]):
            return "unverified"
        tool = shutil.which("ssh-keygen")
        if not tool:
            return "unverified"
        with tempfile.TemporaryDirectory(prefix="muse-signature-") as tmp:
            allowed = Path(tmp) / "allowed_signers"
            allowed.write_text("muse " + " ".join(parts[:2]) + "\n", encoding="ascii")
            detached = Path(tmp) / "message.sig"
            detached.write_bytes(sig)
            result = subprocess.run(
                [tool, "-Y", "verify", "-f", str(allowed), "-I", "muse",
                 "-n", "swarmbus", "-s", str(detached)],
                input=raw, capture_output=True, timeout=4,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            return "verified" if result.returncode == 0 else "invalid"
    except (OSError, ValueError, UnicodeError, subprocess.TimeoutExpired):
        return "unverified"


def latest_messages(location):
    if not location:
        return {"status": "not_configured", "messages": []}
    hub = Path(location).expanduser()
    if not hub.is_dir():
        return {"status": "unavailable", "messages": []}
    try:
        candidates = []
        for file in hub.iterdir():
            match = NAME.fullmatch(file.name)
            if match:
                candidates.append((int(match.group(1)), file))
        candidates.sort(key=lambda item: item[0], reverse=True)
        result = []
        for stamp, file in candidates[:LIMIT]:
            try:
                raw = direct_file(file, hub, MAX_MESSAGE)
                if raw is None:
                    continue
                row = json.loads(raw.decode("utf-8-sig"))
                if not isinstance(row, dict) or row.get("from") != "muse" or row.get("to") != "skydive":
                    continue
                signature = verify_muse(raw, file.with_name(file.name + ".sig"), hub)
                ident = row.get("id")
                # Signed payload identity must match the transport filename.
                if signature == "verified" and not ident:
                    signature = "verified_legacy"
                elif signature == "verified" and ident != file.stem:
                    signature = "unverified"
                result.append({"id": file.stem, "ts": row.get("ts") or stamp,
                    "subject": str(row.get("subject") or "")[:500],
                    "body": str(row.get("body") or "")[:MAX_BODY],
                    "signature": signature, "type": row.get("type")})
            except (OSError, ValueError, UnicodeError):
                continue
        return {"status": "ok", "messages": result}
    except OSError:
        return {"status": "unavailable", "messages": []}

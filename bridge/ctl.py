#!/usr/bin/env python3
"""ctl — drive the Muse side of the bridge from a shell, script, or cron job.

    python3 ctl.py state working "Rendering the Swallow film clips…"
    python3 ctl.py state waiting "QA HOLD — needs your call"
    python3 ctl.py state done "Film assembled"
    python3 ctl.py state idle
    python3 ctl.py display "New message" "from a Marketplace buyer"
    python3 ctl.py tail            # last records in Muse's inbox
    python3 ctl.py skydive-pending   # unacknowledged Skydive requests
    python3 ctl.py skydive-receipt <id> received|declined

`state` writes the bridge's state.json directly — the bridge notices within
~0.25 s and broadcasts to every connected client. No server round-trip, so it
works from anywhere the file is reachable. `display` POSTs to the running
bridge (a display line is transient, so it is not stored in a file).

Honours MUSE_REMOTE_HOME and MUSE_REMOTE_PORT like the bridge does.
"""

import json
import os
import re
from datetime import datetime, timezone
import sys
import urllib.request
from pathlib import Path

HOME = Path(os.environ.get(
    "MUSE_REMOTE_HOME", Path.home() / ".muse-remote")).expanduser()
PORT = int(os.environ.get("MUSE_REMOTE_PORT", "8765"))
STATES = ("idle", "working", "waiting", "done", "error")


def _post_state(payload: dict):
    req = urllib.request.Request(
        f"http://127.0.0.1:{PORT}/state",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", **(
            {"Authorization": "Bearer " + os.environ["MUSE_REMOTE_TOKEN"]}
            if os.environ.get("MUSE_REMOTE_TOKEN") else {})}, method="POST")
    with urllib.request.urlopen(req, timeout=5) as resp:
        return json.loads(resp.read())


def _get_state() -> dict:
    with urllib.request.urlopen(
            f"http://127.0.0.1:{PORT}/state", timeout=5) as resp:
        return json.loads(resp.read())


def cmd_state(args):
    if not args or args[0] not in STATES:
        print(f"usage: ctl.py state <{'|'.join(STATES)}> [text]")
        return 2
    HOME.mkdir(parents=True, exist_ok=True)
    data = {"state": args[0], "text": " ".join(args[1:])}
    tmp = HOME / "state.json.tmp"
    tmp.write_text(json.dumps(data))
    tmp.replace(HOME / "state.json")
    print(f"state -> {data['state']}: {data['text']}")
    return 0


def cmd_display(args):
    if not args:
        print("usage: ctl.py display <line1> [line2]")
        return 2
    try:
        current = _get_state()
        _post_state({"state": current["state"], "text": current["text"],
                     "display": {"line1": args[0],
                                 "line2": " ".join(args[1:])}})
    except OSError as exc:
        print(f"bridge not reachable on port {PORT}: {exc}")
        return 1
    print(f"display -> {args[0]}")
    return 0


def cmd_tail(_args):
    inbox = HOME / "inbox.jsonl"
    if not inbox.exists():
        print("(inbox is empty)")
        return 0
    for line in inbox.read_text().strip().splitlines()[-10:]:
        print(line)
    return 0


def _records(name):
    path = HOME / name
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def cmd_skydive_pending(_args):
    try:
        acknowledged = {r["id"] for r in _records("skydive-receipts.jsonl")
                        if r.get("status") in ("received", "declined")}
        for r in _records("inbox.jsonl"):
            if r.get("source") == "skydive" and r.get("id") not in acknowledged:
                print(json.dumps(r, ensure_ascii=True))
    except (OSError, ValueError, KeyError, AttributeError) as exc:
        print(f"Unable to verify pending requests: {exc}", file=sys.stderr)
        return 1
    return 0


def cmd_skydive_receipt(args):
    if len(args) != 2 or not re.fullmatch(r"[a-f0-9]{32}", args[0]) or args[1] not in ("received", "declined"):
        print("usage: ctl.py skydive-receipt <id> received|declined", file=sys.stderr)
        return 2
    ident, status = args
    try:
        if not any(r.get("source") == "skydive" and r.get("id") == ident
                   for r in _records("inbox.jsonl")):
            print("Unknown Skydive request id", file=sys.stderr)
            return 1
        previous = [r for r in _records("skydive-receipts.jsonl") if r.get("id") == ident]
        if previous:
            if previous[-1].get("status") != status:
                print("Existing receipt differs; do not overwrite it", file=sys.stderr)
                return 1
            print(json.dumps(previous[-1]))
            return 0
        record = {"id": ident, "status": status,
                  "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        # Local Muse-side acknowledgement only, never an approval or execution.
        with (HOME / "skydive-receipts.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        print(json.dumps(record))
    except (OSError, ValueError, AttributeError) as exc:
        print(f"Receipt not verified: {exc}", file=sys.stderr)
        return 1
    return 0


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    handler = {"state": cmd_state, "display": cmd_display,
               "tail": cmd_tail, "skydive-pending": cmd_skydive_pending,
               "skydive-receipt": cmd_skydive_receipt}.get(sys.argv[1])
    if handler is None:
        print(__doc__)
        return 2
    return handler(sys.argv[2:])


if __name__ == "__main__":
    sys.exit(main())

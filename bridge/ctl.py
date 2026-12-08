#!/usr/bin/env python3
"""ctl — drive the Muse side of the bridge from a shell, script, or cron job.

    python3 ctl.py state working "Rendering the Swallow film clips…"
    python3 ctl.py state waiting "QA HOLD — needs your call"
    python3 ctl.py state done "Film assembled"
    python3 ctl.py state idle
    python3 ctl.py display "New message" "from a Marketplace buyer"
    python3 ctl.py tail            # last records Muse received

`state` writes the bridge's state.json directly — the bridge notices within
~0.25 s and broadcasts to every connected client. No server round-trip, so it
works from anywhere the file is reachable. `display` POSTs to the running
bridge (a display line is transient, so it is not stored in a file).

Honours MUSE_REMOTE_HOME and MUSE_REMOTE_PORT like the bridge does.
"""

import json
import os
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
        headers={"Content-Type": "application/json"}, method="POST")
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


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    handler = {"state": cmd_state, "display": cmd_display,
               "tail": cmd_tail}.get(sys.argv[1])
    if handler is None:
        print(__doc__)
        return 2
    return handler(sys.argv[2:])


if __name__ == "__main__":
    sys.exit(main())

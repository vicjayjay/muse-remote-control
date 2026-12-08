#!/usr/bin/env python3
"""demo — the end-to-end proof for muse-remote-control.

Starts a real bridge on a scratch port with a scratch home directory and the
fake transcriber, then proves, in order:

  1. The laptop client page is served over HTTP (GET /).
  2. Two simulated clients (A and B) connect at once; both get the snapshot.
  3. SYNC: a state change from the Muse side appears on BOTH clients.
  4. SYNC: a command sent by A shows up in B's session feed (event broadcast),
      and A's push-to-talk capture is transcribed and lands in the inbox.
  5. SYNC: a third client (C) joining late gets a snapshot whose history
      already contains A's command and B's voice note — the same view.
  6. The Muse side inbox (inbox.jsonl) holds the command, the voice record
     (with transcript), and the actions.

Everything printed is also written to demo-output.txt next to this file.

    python3 demo.py        # exit code 0 = PASS
"""

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from simulator import SimClient, make_wav  # noqa: E402

PORT = 18765
BASE = f"http://127.0.0.1:{PORT}"
LINES = []
FAILURES = []


def out(text: str = ""):
    print(text, flush=True)
    LINES.append(text)


def check(label: str, ok: bool, detail: str = ""):
    out(f"  [{'PASS' if ok else 'FAIL'}] {label}" + (f" — {detail}" if detail else ""))
    if not ok:
        FAILURES.append(label)


def http_get(path: str) -> bytes:
    with urllib.request.urlopen(BASE + path, timeout=5) as resp:
        return resp.read()


def http_post_state(state: str, text: str):
    req = urllib.request.Request(
        BASE + "/state", data=json.dumps({"state": state, "text": text}).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=5) as resp:
        return json.loads(resp.read())


def wait_health(timeout: float = 15.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if json.loads(http_get("/healthz")).get("ok"):
                return True
        except OSError:
            time.sleep(0.2)
    return False


async def scenario(home: Path):
    out("== 1. laptop client page is served ==")
    page = http_get("/").decode()
    check("GET / returns the laptop client", "Muse Remote" in page
          and "Hold to talk" in page, f"{len(page)} bytes")

    out("== 2. two clients connect at once ==")
    a = SimClient("127.0.0.1", PORT, "sim-a", verbose=False)
    b = SimClient("127.0.0.1", PORT, "sim-b", verbose=False)
    await a.connect()
    await b.connect()
    check("A got a snapshot", a.saw(lambda m: m.get("type") == "state_snapshot"))
    check("B got a snapshot", b.saw(lambda m: m.get("type") == "state_snapshot"))

    out("== 3. state change from the Muse side reaches BOTH ==")
    http_post_state("working", "Demo: rendering clips")
    await a.wait_for(lambda m: m.get("type") == "state"
                     and m.get("state") == "working")
    await b.wait_for(lambda m: m.get("type") == "state"
                     and m.get("state") == "working")
    check("A saw state=working", True)
    check("B saw state=working", True)

    out("== 4. A's command appears in B's feed; B's voice is transcribed ==")
    ack = await a.command("book the ferry for Friday")
    check("A command acked", ack.get("ok") is True, str(ack.get("detail")))
    ev = await b.wait_for(lambda m: m.get("type") == "event"
                          and m.get("event", {}).get("kind") == "command")
    check("B received A's command as an event",
          ev["event"]["summary"] == "book the ferry for Friday",
          f"from device {ev['event']['device']}")
    ack = await b.ptt_wav(make_wav())
    check("B voice ack carries the transcript",
          "turn on the kitchen lights" in str(ack.get("detail")),
          str(ack.get("detail")))
    ev = await a.wait_for(lambda m: m.get("type") == "event"
                          and m.get("event", {}).get("kind") == "voice")
    check("A received B's voice event with transcript summary",
          ev["event"]["summary"] == "turn on the kitchen lights")

    out("== 5. a late joiner gets the same view (snapshot + history) ==")
    c = SimClient("127.0.0.1", PORT, "sim-c", verbose=False)
    await c.connect()
    snap = [m for m in c.received if m.get("type") == "state_snapshot"][-1]
    summaries = [e["summary"] for e in snap["history"]]
    check("C snapshot state is current", snap["state"] == "working",
          snap["state"])
    check("C history contains A's command",
          "book the ferry for Friday" in summaries)
    check("C history contains B's voice transcript",
          "turn on the kitchen lights" in summaries)
    http_post_state("waiting", "Demo: needs your call")
    for client, label in ((a, "A"), (b, "B"), (c, "C")):
        await client.wait_for(lambda m: m.get("type") == "state"
                              and m.get("state") == "waiting")
        check(f"{label} saw state=waiting", True)

    out("== 6. quick actions land in the shared feed ==")
    ack = await c.action("approve")
    check("C approve acked", ack.get("ok") is True)
    ev = await a.wait_for(lambda m: m.get("type") == "event"
                          and m.get("event", {}).get("kind") == "action")
    check("A received C's approve event",
          ev["event"]["summary"] == "approve")

    out("== 7. ctl.py's path: writing state.json directly also broadcasts ==")
    (home / "state.json").write_text(json.dumps(
        {"state": "done", "text": "Demo: written to state.json"}))
    await a.wait_for(lambda m: m.get("type") == "state"
                     and m.get("state") == "done", timeout=5)
    await b.wait_for(lambda m: m.get("type") == "state"
                     and m.get("state") == "done", timeout=5)
    check("A saw state=done from the file write", True)
    check("B saw state=done from the file write", True)

    out("== 8. the Muse side inbox holds everything ==")
    records = [json.loads(line)
               for line in (home / "inbox.jsonl").read_text().splitlines()]
    kinds = [r["kind"] for r in records]
    check("inbox has the command", "command" in kinds)
    voice = next((r for r in records if r["kind"] == "voice"), None)
    check("inbox has the voice record with transcript",
          bool(voice) and voice.get("transcript") == "turn on the kitchen lights")
    check("inbox voice audio file exists",
          bool(voice) and Path(voice["file"]).exists(),
          voice["file"] if voice else "")
    check("inbox has the action", "action" in kinds)

    await a.close()
    await b.close()
    await c.close()


def main() -> int:
    home = Path(tempfile.mkdtemp(prefix="muse-remote-demo-"))
    env = dict(os.environ)
    env.update({
        "MUSE_REMOTE_HOME": str(home),
        "MUSE_REMOTE_PORT": str(PORT),
        "MUSE_REMOTE_TRANSCRIBE_CMD":
            f"{sys.executable} {HERE / 'fake_asr.py'} {{file}}",
    })
    out(f"muse-remote demo — bridge home: {home}, port: {PORT}")
    bridge = subprocess.Popen(
        [sys.executable, str(HERE / "bridge.py")],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True)
    try:
        if not wait_health():
            out("bridge did not come up")
            return 1
        out("bridge is up\n")
        asyncio.run(scenario(home))
    except Exception as exc:  # noqa: BLE001 — report any failure as a FAIL
        check(f"scenario completed ({type(exc).__name__}: {exc})", False)
    finally:
        bridge.terminate()
        try:
            log, _ = bridge.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            bridge.kill()
            log, _ = bridge.communicate()
        out("\n== bridge log ==")
        out(log.rstrip())
    out("\n== RESULT: " + ("PASS" if not FAILURES else
                           f"FAIL ({len(FAILURES)} checks)") + " ==")
    (HERE / "demo-output.txt").write_text("\n".join(LINES) + "\n")
    return 0 if not FAILURES else 1


if __name__ == "__main__":
    sys.exit(main())

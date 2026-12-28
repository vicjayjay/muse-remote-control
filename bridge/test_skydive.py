"""Isolated loopback tests; no real Muse, account, or user inbox."""
import asyncio
import json
import os
import socket
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from simulator import SimClient
import urllib.request
import urllib.error
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOKEN = "fixture-pairing-token"
REQ = {"id": "a" * 32, "text": "Synthetic QA request only"}

class SkydiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.proc = None
        self.start(TOKEN)

    def start(self, token):
        env = {**os.environ, "MUSE_REMOTE_HOME": str(self.home),
               "MUSE_REMOTE_PORT": str(self.port), "MUSE_REMOTE_BIND": "127.0.0.1",
               "MUSE_REMOTE_TOKEN": token, "MUSE_REMOTE_TRANSCRIBE_CMD": "",
               "MUSE_REMOTE_SWARMBUS_DIR": str(self.home / "hub")}
        self.proc = subprocess.Popen([sys.executable, str(HERE / "bridge.py")],
                                     env=env, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                if urllib.request.urlopen(self.base + "/healthz", timeout=.2).status == 200:
                    return
            except OSError:
                time.sleep(.05)
        self.fail("bridge not ready")

    def stop(self):
        if self.proc is not None:
            self.proc.terminate()
            self.proc.wait(timeout=5)
            self.proc = None

    def tearDown(self):
        self.stop()
        self.tmp.cleanup()

    def request(self, data=REQ, token=TOKEN, origin=None, content_type="application/json", host=None, route="/skydive/command"):
        headers = {"Content-Type": content_type,
                   "Origin": self.base if origin is None else origin}
        if token is not None:
            headers["Authorization"] = "Bearer " + token
        if host:
            headers["Host"] = host
        req = urllib.request.Request(self.base + route,
            json.dumps(data).encode(), headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=3) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as exc:
            return exc.code, json.load(exc)

    def records(self):
        path = self.home / "inbox.jsonl"
        return [json.loads(i) for i in path.read_text().splitlines()] if path.exists() else []

    def test_page_and_queue(self):
        with urllib.request.urlopen(self.base + "/skydive") as r:
            page = r.read().decode()
            self.assertIn("Send a request to Muse", page)
            self.assertIn('type="password"', page)
            self.assertIn('Retry same request ID', page)
            self.assertEqual(r.headers["Cache-Control"], "no-store")
        code, result = self.request()
        self.assertEqual(code, 200)
        self.assertEqual(result, {"ok": True, "id": REQ["id"], "status": "queued", "duplicate": False})
        rec, = self.records()
        self.assertEqual(rec["source"], "skydive")
        self.assertEqual(rec["text"], REQ["text"])
        self.assertIs(rec["requires_owner_approval"], True)
        self.assertNotIn(TOKEN, json.dumps(rec))

    def test_replay_and_restart(self):
        self.assertEqual(self.request()[0], 200)
        self.assertTrue(self.request()[1]["duplicate"])
        self.stop()
        self.start(TOKEN)
        self.assertTrue(self.request()[1]["duplicate"])
        self.assertEqual(self.request({**REQ, "text": "different"})[0], 409)
        self.assertEqual(len(self.records()), 1)

    def test_reject_bad_pairing(self):
        for token in [None, "", "wrong", "wrong-é"]:
            self.assertEqual(self.request(token=token)[0], 401)
        self.assertEqual(self.records(), [])

    def test_reject_cross_origin_and_host(self):
        self.assertEqual(self.request(origin="https://untrusted.invalid")[0], 403)
        self.assertEqual(self.request(origin="null")[0], 403)
        self.assertEqual(self.request(host=f"evil.invalid:{self.port}")[0], 403)
        self.assertEqual(self.records(), [])

    def test_reject_invalid_requests(self):
        for data in [{}, [], {"id": "x", "text": "x"}, {**REQ, "text": ""},
                     {**REQ, "text": " "}, {**REQ, "text": "a"*2001},
                     {**REQ, "text": 123}, {**REQ, "action": "approve"}]:
            self.assertEqual(self.request(data)[0], 400, repr(data)[:60])
        self.assertEqual(self.request(content_type="text/plain")[0], 400)
        self.assertEqual(self.records(), [])

    def test_no_token_configured(self):
        self.stop()
        self.start("")
        self.assertEqual(self.request()[0], 503)
        self.assertEqual(self.records(), [])

    def test_malformed_inbox_fails_closed(self):
        (self.home / "inbox.jsonl").write_text("{broken")
        self.assertEqual(self.request()[0], 503)
        self.assertEqual((self.home / "inbox.jsonl").read_text(), "{broken")

    def test_separate_local_muse_receipt(self):
        self.assertEqual(self.request()[0], 200)
        query = {"id": REQ["id"]}
        def status(token=TOKEN):
            return self.request(query, token=token, route="/skydive/receipt")
        self.assertEqual(status()[1]["status"], "queued")
        self.assertEqual(status(None)[0], 401)
        env = {**os.environ, "MUSE_REMOTE_HOME": str(self.home)}
        def ctl(*args):
            return subprocess.run([sys.executable, str(HERE / "ctl.py"), *args],
                                  env=env, capture_output=True, text=True)
        pending = ctl("skydive-pending")
        self.assertEqual(pending.returncode, 0)
        self.assertIn(REQ["id"], pending.stdout)
        self.assertNotEqual(ctl("skydive-receipt", "b"*32, "received").returncode, 0)
        self.assertEqual(ctl("skydive-receipt", REQ["id"], "received").returncode, 0)
        self.assertEqual(status()[1]["status"], "received")
        self.assertEqual(ctl("skydive-pending").stdout, "")
        self.assertNotEqual(ctl("skydive-receipt", REQ["id"], "declined").returncode, 0)
        self.assertEqual(len(self.records()), 1)

    def test_same_id_concurrent(self):
        with ThreadPoolExecutor(max_workers=4) as workers:
            outcomes = list(workers.map(lambda _: self.request(), range(8)))
        self.assertTrue(all(code == 200 for code, _ in outcomes))
        self.assertEqual(sum(not j["duplicate"] for _, j in outcomes), 1)
        self.assertEqual(len(self.records()), 1)

    def test_paired_existing_client_sees_skydive_event(self):
        async def run():
            client = SimClient("127.0.0.1", self.port, "fixture", token=TOKEN, verbose=False)
            await client.connect()
            try:
                self.assertEqual((await asyncio.to_thread(self.request))[0], 200)
                ev = await client.wait_for(lambda m: m.get("type") == "event"
                       and m["event"].get("device") == "skydive")
                self.assertEqual(ev["event"]["summary"], REQ["text"])
                self.assertEqual((await asyncio.to_thread(self.request))[0], 200)
                self.assertEqual(len(self.records()), 1)
                self.assertEqual(sum(m.get("type") == "event" and
                    m["event"].get("device") == "skydive" for m in client.received), 1)
            finally:
                await client.close()
        asyncio.run(run())

    def test_incoming_messages_scope_and_auth(self):
        hub = self.home / "hub"
        hub.mkdir()
        one = "swarmbus-1000-muse-skydive"
        (hub / (one + ".json")).write_text(json.dumps({"id": one,
            "from": "muse", "to": "skydive", "subject": "Synthetic welcome", "body": "Fixture"}))
        (hub / "swarmbus-1001-muse-dot.json").write_text(
            json.dumps({"from": "muse", "to": "dot", "body": "private other seat"}))
        (hub / "swarmbus-1002-muse-skydive.json").write_text(
            json.dumps({"from": "other", "to": "skydive", "body": "wrong sender"}))
        self.assertEqual(self.request({}, token=None, route="/skydive/messages")[0], 401)
        code, result = self.request({}, route="/skydive/messages")
        self.assertEqual(code, 200)
        message, = result["messages"]
        self.assertEqual(message["id"], one)
        self.assertEqual(message["signature"], "unsigned")

    @unittest.skipUnless(shutil.which("ssh-keygen"), "OpenSSH not installed")
    def test_muse_signature_fixture(self):
        hub = self.home / "hub"
        keys = hub / "keys"
        keys.mkdir(parents=True)
        fixture_key = self.home / "fixture-key"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f",
                        str(fixture_key)], check=True, capture_output=True)
        shutil.copyfile(str(fixture_key) + ".pub", keys / "muse.pub")
        name = "swarmbus-2000-muse-skydive"
        path = hub / (name + ".json")
        path.write_text(json.dumps({"id": name, "from": "muse", "to": "skydive",
                                    "subject": "synthetic", "body": "original"}))
        subprocess.run(["ssh-keygen", "-Y", "sign", "-f", str(fixture_key),
                        "-n", "swarmbus", str(path)], check=True, capture_output=True)
        self.assertEqual(self.request({}, route="/skydive/messages")[1]["messages"][0]["signature"], "verified")
        path.write_text(json.dumps({"id": name, "from": "muse", "to": "skydive",
                                    "subject": "synthetic", "body": "changed"}))
        self.assertEqual(self.request({}, route="/skydive/messages")[1]["messages"][0]["signature"], "invalid")

    def test_unpaired_ws_no_command(self):
        async def run():
            # Raw websocket test uses the repo's frame codec.
            import base64
            import wsproto
            reader, writer = await asyncio.open_connection("127.0.0.1", self.port)
            key = base64.b64encode(os.urandom(16)).decode()
            writer.write((f"GET /ws HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n"
                          f"Upgrade: websocket\r\nConnection: Upgrade\r\n"
                          f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
            await writer.drain()
            self.assertIn(b"101", await reader.readuntil(b"\r\n\r\n"))
            def frame(m):
                return wsproto.encode_frame(json.dumps(m).encode(), wsproto.OP_TEXT, mask_key=os.urandom(4))
            writer.write(frame({"v": 1, "type": "hello", "token": "wrong"}) +
                         frame({"v": 1, "type": "command", "id": "bad", "text": "synthetic"}))
            await writer.drain()
            decoder = wsproto.FrameDecoder()
            results = []
            while len(results) < 2:
                for f in decoder.feed(await asyncio.wait_for(reader.read(4096), timeout=2)):
                    results.append(json.loads(f[2]))
            self.assertEqual([m.get("ok") for m in results], [False, False])
            writer.close()
            await writer.wait_closed()
            self.assertEqual(len(results), 2)
        asyncio.run(run())
        self.assertEqual(self.records(), [])

if __name__ == "__main__":
    unittest.main(verbosity=2)

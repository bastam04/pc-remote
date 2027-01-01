"""Tests for the certificate and the HTTPS setup. They work in a temp folder on spare ports."""
import asyncio
import importlib
import json
import plistlib
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from threading import Thread
from unittest.mock import MagicMock, patch

import websockets
from cryptography import x509

PROJECT = Path(__file__).resolve().parent.parent / "app"
FILES = ("server.py", "phones.py", "screen.py", "com.py", "hdr.py", "sound.py", "screen.js", "serve.py", "certmaker.py", "client.py", "paths.py", "index.html", "setup.html", "themes.js", "effects.js", "glass.js", "icon.png",
         "theme-details.css", "wide.css")
FAKES = ("pynput", "pynput.keyboard", "pynput.mouse", "pyperclip")
MINE = ("server", "phones", "screen", "serve", "certmaker", "client", "paths")

RESETS = '''
import socket, struct, sys, time
end = time.time() + 5
while time.time() < end:
    burst = []
    for _ in range(50):
        s = socket.socket()
        s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh", 1, 0))
        s.setblocking(False)
        s.connect_ex(("127.0.0.1", int(sys.argv[1])))
        burst.append(s)
    time.sleep(0.002)
    for s in burst:
        s.close()  # with SO_LINGER at 0 this sends a reset
'''


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class HttpsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp()).resolve()
        for f in FILES:
            shutil.copy(PROJECT / f, cls.dir)
        cls.patch = patch.dict(sys.modules, {n: MagicMock() for n in FAKES})
        cls.patch.start()
        for name in MINE:
            sys.modules.pop(name, None)
        sys.path.insert(0, str(cls.dir))
        cls.cm = importlib.import_module("certmaker")
        cls.serve = importlib.import_module("serve")
        cls.client = importlib.import_module("client")
        cls.cm.local_ip = lambda: "192.168.1.50"
        cls.client.HTTPS_PORT, cls.client.SETUP_PORT = free_port(), free_port()
        cls.service = cls.serve.Service()
        cls.service.config.log_level = "error"
        cls.thread = Thread(target=cls.service.run, daemon=True)
        cls.thread.start()
        for port in (cls.client.HTTPS_PORT, cls.client.SETUP_PORT):
            for _ in range(100):
                with socket.socket() as s:
                    if s.connect_ex(("127.0.0.1", port)) == 0:
                        break
                time.sleep(0.1)

    @classmethod
    def tearDownClass(cls):
        cls.service.stop()
        cls.thread.join(timeout=10)
        cls.stopped = not cls.thread.is_alive()
        sys.path.remove(str(cls.dir))
        for name in MINE:
            sys.modules.pop(name, None)
        cls.patch.stop()
        shutil.rmtree(cls.dir, ignore_errors=True)
        assert cls.stopped, "the service did not stop"

    def trusting(self):
        """What a phone does after the CA was installed: full checks, no exceptions."""
        ctx = ssl.create_default_context(cadata=self.cm.ca_der())
        ctx.verify_flags |= ssl.VERIFY_X509_STRICT
        return ctx

    def handshake(self, name, ctx):
        with socket.create_connection(("127.0.0.1", self.client.HTTPS_PORT), 5) as raw:
            with ctx.wrap_socket(raw, server_hostname=name) as s:
                return s.getpeercert(True)

    def setup_get(self, path, host=None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.client.SETUP_PORT}{path}",
                                     headers={"Host": host} if host else {})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def open_pairing(self, seconds=60):
        f = self.dir / "pair.json"
        f.write_text(json.dumps({"code": "123456", "expires": time.time() + seconds}))
        self.addCleanup(f.unlink, missing_ok=True)

    def test_phone_that_trusts_the_ca_can_connect_by_name_and_any_home_address(self):
        for name in ("192.168.1.50", "192.168.1.201", self.cm.pc_name() or "localhost"):
            self.handshake(name, self.trusting())

    def test_other_names_and_networks_are_refused(self):
        for name in ("example.com", "10.0.0.5"):
            with self.assertRaises(ssl.SSLCertVerificationError):
                self.handshake(name, self.trusting())

    def test_phone_without_the_ca_is_refused(self):
        with self.assertRaises(ssl.SSLCertVerificationError):
            self.handshake("192.168.1.50", ssl.create_default_context())

    def test_iphone_rules(self):
        cert = x509.load_pem_x509_certificate(self.cm.SERVER_CERT.read_bytes())
        self.assertLessEqual((cert.not_valid_after_utc - cert.not_valid_before_utc).days, 825)
        profile = plistlib.loads(self.cm.iphone_profile())
        payload = profile["PayloadContent"][0]
        self.assertEqual(payload["PayloadType"], "com.apple.security.root")
        self.assertEqual(payload["PayloadContent"], self.cm.ca_der())

    def test_ca_key_is_never_saved(self):
        keys = [p for p in self.dir.rglob("*") if p.is_file() and b"PRIVATE KEY" in p.read_bytes()
                and p.suffix not in (".py", ".pyc")]
        self.assertEqual(keys, [self.cm.SERVER_KEY])

    def pair_phone(self):
        self.open_pairing()
        code = json.loads((self.dir / "pair.json").read_text())["code"]
        request = urllib.request.Request(f"https://localhost:{self.client.HTTPS_PORT}/pair", json.dumps({"code": code}).encode(),
                                         {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 26_0 like Mac OS X)"})
        with urllib.request.urlopen(request, context=self.trusting(), timeout=5) as r:
            return json.loads(r.read())["token"]

    def test_the_pages_survive_a_cleanup_of_the_temp_folder(self):
        self.open_pairing()
        pages = [f for f in self.dir.iterdir() if f.suffix in (".html", ".js", ".css", ".png")]
        self.assertGreaterEqual({f.name for f in pages}, {"index.html", "setup.html"})
        kept = {f: f.read_bytes() for f in pages}
        self.addCleanup(lambda: [f.write_bytes(data) for f, data in kept.items()])
        for f in pages:
            f.unlink()
        for f, data in kept.items():
            if f.name == "setup.html":
                self.assertEqual(self.setup_get("/"), (200, data))
                continue
            path = "" if f.name == "index.html" else f.name
            with urllib.request.urlopen(f"https://localhost:{self.client.HTTPS_PORT}/{path}", context=self.trusting(), timeout=5) as r:
                self.assertEqual((r.status, r.read()), (200, data), f.name)

    def test_a_made_up_sender_address_is_ignored(self):
        with self.assertRaises(urllib.error.HTTPError) as caught:  # 404, although the header says it comes from here
            self.client.ask("/quit", "POST", **{"X-Forwarded-For": "192.168.1.9", "X-Token": "wrong"})
        caught.exception.close()
        self.assertEqual(self.client.status()["phones"], 0)  # /status answers only 127.0.0.1
        self.assertIn("phones", json.loads(self.client.ask("/status", **{"X-Forwarded-For": "192.168.1.9"})))

    def test_the_window_can_list_and_remove_a_phone(self):
        self.pair_phone()
        names = [p["name"] for p in self.client.phones()]
        self.assertTrue(names and all(n.startswith("iPhone") for n in names), names)
        for p in self.client.phones():
            self.client.remove_phone(p["id"])
        self.assertEqual(self.client.phones(), [])

    def test_pages_only_run_their_own_scripts(self):
        self.open_pairing()
        with urllib.request.urlopen(f"https://localhost:{self.client.HTTPS_PORT}/", context=self.trusting(), timeout=5) as r:
            policy, headers = r.headers["Content-Security-Policy"], r.headers
        scripts = policy.split("script-src")[1].split(";")[0]
        self.assertIn("'sha256-", scripts)
        self.assertNotIn("unsafe", scripts)
        self.assertIn(f"wss://localhost:{self.client.HTTPS_PORT}", policy)
        self.assertEqual((headers["X-Content-Type-Options"], headers["X-Frame-Options"]), ("nosniff", "DENY"))
        request = urllib.request.Request(f"https://localhost:{self.client.HTTPS_PORT}/", headers={"Host": "evil.example"})
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request, context=self.trusting(), timeout=5)
        caught.exception.close()
        self.assertEqual(caught.exception.code, 403)

    def test_token_and_typing_work_over_wss(self):
        async def go():
            url = f"wss://localhost:{self.client.HTTPS_PORT}/ws"
            async with websockets.connect(url, ssl=self.trusting()) as w:
                await w.send(self.pair_phone())
                first = json.loads(await w.recv())
                await w.send(json.dumps({"type": "tap", "key": "a"}))
                return first, json.loads(await w.recv())
        self.assertEqual(asyncio.run(go()), ({"type": "ok"}, {"type": "ack"}))

    def test_setup_port_only_answers_while_pairing(self):
        self.assertEqual(self.setup_get("/pc-remote.mobileconfig")[0], 403)
        self.open_pairing(-1)
        self.assertEqual(self.setup_get("/")[0], 403)
        self.open_pairing()
        self.assertEqual(self.setup_get("/")[0], 200)
        status, body = self.setup_get("/info", host="192.168.1.50:8000")
        self.assertIn(f"https://192.168.1.50:{self.client.HTTPS_PORT}", json.loads(body)["origins"])
        self.assertEqual(self.setup_get("/", host="evil.example")[0], 403)

    def test_setup_port_has_no_control_or_pairing(self):
        self.open_pairing()
        for path in ("/pair", "/ws", "/ping", "/docs"):
            self.assertEqual(self.setup_get(path)[0], 404)

    def test_only_this_pc_with_the_token_can_ask_and_quit(self):
        self.assertEqual(self.client.status(), {"phones": 0, "pairing": False, "paired": 0})
        for headers in ({}, {"X-Token": "wrong"}):
            with self.assertRaises(urllib.error.HTTPError) as caught:
                self.client.ask("/quit", "POST", **headers)
            caught.exception.close()
        self.assertTrue(self.client.is_running())

    def test_new_certificate_is_used_without_a_restart(self):
        old = self.handshake("localhost", self.trusting())
        token = (self.dir / "token.txt").read_text()
        self.assertFalse(self.cm.prepare("192.168.1.77"))  # same network, nothing to do
        self.assertTrue(self.cm.prepare("10.0.7.5"))       # new router
        self.assertEqual((self.dir / "token.txt").read_text(), token)
        time.sleep(2.5)
        self.assertNotEqual(self.handshake("10.0.7.5", self.trusting()), old)
        self.assertFalse(self.cm.prepare())  # a plain start never replaces a working certificate
        self.cm.make("192.168.1.50")
        time.sleep(2.5)

    def test_reset_connections_do_not_stop_the_server(self):
        # The resets come from another process, because the timing has to be tight
        for port in (self.client.HTTPS_PORT, self.client.SETUP_PORT):
            subprocess.run([sys.executable, "-c", RESETS, str(port)], check=True, timeout=30)
        self.assertTrue(self.client.is_running(wait=5))
        self.assertTrue(self.client.setup_is_running())

    def test_broken_certificate_files_are_noticed(self):
        good = self.cm.SERVER_KEY.read_bytes()
        try:
            for bad in (b"", b"not a key"):
                self.cm.SERVER_KEY.write_bytes(bad)
                self.assertFalse(self.cm.usable())
        finally:
            self.cm.SERVER_KEY.write_bytes(good)
        self.assertTrue(self.cm.usable())


if __name__ == "__main__":
    unittest.main()

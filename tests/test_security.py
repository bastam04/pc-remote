"""Security tests for server.py. Run from the project folder with:

    python -m unittest discover tests -v

They load a copy of server.py in a temp folder with a fake token and fake keyboard,
mouse and clipboard modules, so they never touch your real token or your PC.
"""
import asyncio
import contextlib
import hashlib
import importlib.util
import io
import json
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

SERVER = Path(__file__).resolve().parent.parent / "app" / "server.py"
FAKES = ("pynput", "pynput.keyboard", "pynput.mouse", "pyperclip")
TOKEN, OTHER, OLD = "test-token-not-a-real-one", "another-test-token-here", "a-token-nobody-used"
PC_KEY = "test-key-for-this-pc-only"
GOOD_HOST = "192.168.1.50:8000"


def phone(name, token, days=0):
    then = time.time() - days * 86400
    return {"id": name, "name": name, "fingerprint": hashlib.sha256(token.encode()).hexdigest(), "paired": then, "used": then}


class FakeRequest:
    """A POST /pair request whose body only arrives when the gate opens."""

    def __init__(self, code, ip="192.168.1.99", host=GOOD_HOST, origin=None, gate=None):
        self.client = SimpleNamespace(host=ip)
        self.headers = {"host": host}
        if origin:
            self.headers["origin"] = origin
        self.code, self.gate = code, gate

    async def stream(self):
        if self.gate:
            await self.gate.wait()
        yield json.dumps({"code": self.code}).encode()


class FakeSocket:
    """A WebSocket whose token message only arrives when the gate opens."""

    def __init__(self, token, gate):
        self.client = SimpleNamespace(host="192.168.1.99")
        self.headers = {"host": GOOD_HOST}
        self.token, self.gate = token, gate
        self.sent = []

    async def accept(self):
        pass

    async def close(self, code=1000):
        pass

    async def receive_text(self):
        if self.sent:
            raise RuntimeError("the test hangs up here")
        await self.gate.wait()
        return self.token

    async def send_json(self, data):
        self.sent.append(data)


class SecurityTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        shutil.copy(SERVER, self.dir)
        for name in ("screen.py", "com.py", "hdr.py", "sound.py", "phones.py"):
            shutil.copy(SERVER.parent / name, self.dir)
        sys.path.insert(0, str(self.dir))
        self.addCleanup(sys.path.remove, str(self.dir))
        paths = SimpleNamespace(DATA=self.dir, RES=self.dir)
        (self.dir / "token.txt").write_text(PC_KEY)
        (self.dir / "phones.json").write_text(json.dumps([phone("one", TOKEN), phone("two", OTHER), phone("old", OLD, days=91)]))
        spec = importlib.util.spec_from_file_location("server_under_test", self.dir / "server.py")
        self.s = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {**{name: MagicMock() for name in FAKES}, "paths": paths}):
            sys.modules.pop("phones", None)
            spec.loader.exec_module(self.s)

        async def no_wait(_):
            pass

        # Skip the one second delay after a wrong guess, so the tests are quick.
        self.s.asyncio = SimpleNamespace(sleep=no_wait, wait_for=asyncio.wait_for, to_thread=asyncio.to_thread,
                                         ensure_future=lambda job: (job.close(), MagicMock())[1])
        quiet = contextlib.redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)

    def new_code(self, code="000150"):
        self.s.PAIR_FILE.write_text(json.dumps({"code": code, "expires": time.time() + 300}))

    def pair(self, code, **kw):
        return asyncio.run(self.s.pair(FakeRequest(code, **kw))).status_code

    # ---- pairing ----
    def test_right_code_works_only_once(self):
        self.new_code()
        self.assertEqual(self.pair("000150"), 200)
        self.assertEqual(self.pair("000150"), 403)

    def test_requests_opened_early_cannot_skip_the_lockout(self):
        self.new_code()

        async def attack():
            gate = asyncio.Event()
            jobs = [asyncio.create_task(self.s.pair(FakeRequest(f"{i:06d}", gate=gate)))
                    for i in range(200)]
            await asyncio.sleep(0.05)  # all 200 pass the first lockout check
            gate.set()                 # then all 200 guesses arrive
            return [r.status_code for r in await asyncio.gather(*jobs)]

        self.assertNotIn(200, asyncio.run(attack()))

    def test_code_dies_after_five_wrong_guesses_from_different_ips(self):
        self.new_code()
        for i in range(5):
            self.pair("999999", ip=f"192.168.1.{i + 1}")
        self.assertEqual(self.pair("000150", ip="192.168.1.77"), 403)

    def test_a_new_code_gets_a_fresh_count(self):
        self.new_code()
        for i in range(4):
            self.pair("999999", ip=f"192.168.1.{i + 1}")
        self.new_code("123456")
        self.pair("999999", ip="192.168.1.5")
        self.assertEqual(self.pair("123456", ip="192.168.1.77"), 200)

    def test_a_phone_with_an_old_token_can_still_pair(self):
        for _ in range(9):
            self.s.record_fail(("token", "192.168.1.99"))
        self.new_code()
        self.assertEqual(self.pair("000150"), 200)

    def test_strange_or_huge_codes_are_refused(self):
        for code in ("\ud800", "", "0001500", "x" * 100_000, "\u0660" * 6):
            self.new_code()
            self.assertEqual(self.pair(code), 403)

    def test_nothing_is_read_when_nobody_is_pairing(self):
        request = FakeRequest("000150")
        request.stream = None  # reading it would fail with a TypeError
        self.assertEqual(asyncio.run(self.s.pair(request)).status_code, 403)

    def test_five_guess_limit_holds_when_the_file_is_locked(self):
        self.new_code()
        self.s.delete_pair_file = lambda: None
        for i in range(5):
            self.pair("999999", ip=f"192.168.1.{i + 1}")
        self.assertEqual(self.pair("000150", ip="192.168.1.77"), 403)

    # ---- typing ----
    def test_emoji_is_typed_as_two_halves(self):
        self.assertEqual("".join(self.s.key_units("\U0001F600")).encode("utf-16-le", "surrogatepass"),
                         "\U0001F600".encode("utf-16-le"))

    # ---- token ----
    def test_sockets_opened_early_cannot_skip_the_lockout(self):
        async def attack():
            gate = asyncio.Event()
            socks = [FakeSocket("wrong", gate) for _ in range(20)] + [FakeSocket(TOKEN, gate)]
            jobs = [asyncio.create_task(self.s.ws(k)) for k in socks]
            await asyncio.sleep(0.05)
            gate.set()
            await asyncio.gather(*jobs)
            return socks[-1].sent

        self.assertEqual(asyncio.run(attack()), [])

    # ---- one token for each phone ----
    def login(self, token):
        gate = asyncio.Event()
        gate.set()
        sock = FakeSocket(token, gate)
        asyncio.run(self.s.ws(sock))
        self.s.fails.clear()
        return bool(sock.sent)

    def local(self, handler, key=PC_KEY, ip="127.0.0.1", **headers):
        request = SimpleNamespace(client=SimpleNamespace(host=ip),
                                  headers={"host": "127.0.0.1:8443", "x-token": key, **headers})
        return asyncio.run(handler(request))

    def test_every_phone_gets_another_token(self):
        tokens = []
        for _ in range(2):
            self.new_code()
            answer = asyncio.run(self.s.pair(FakeRequest("000150")))
            tokens.append(json.loads(answer.body)["token"])
        self.assertNotEqual(*tokens)
        self.assertTrue(all(self.login(t) for t in tokens))

    def test_the_pc_never_saves_a_token(self):
        self.new_code()
        token = json.loads(asyncio.run(self.s.pair(FakeRequest("000150"))).body)["token"]
        for file in self.dir.rglob("*"):
            if file.is_file():
                self.assertNotIn(token.encode(), file.read_bytes())

    def test_removing_one_phone_keeps_the_others(self):
        self.assertTrue(self.login(TOKEN) and self.login(OTHER))
        self.assertEqual(self.local(self.s.remove_phone, **{"x-phone": "one"}).status_code, 204)
        self.assertFalse(self.login(TOKEN))
        self.assertTrue(self.login(OTHER))
        self.assertEqual([p["id"] for p in json.loads((self.dir / "phones.json").read_text())], ["two", "old"])

    def test_a_removed_phone_stays_out_when_the_file_is_locked(self):
        with patch.object(self.s.phones.os, "replace", side_effect=PermissionError):
            self.assertEqual(self.local(self.s.remove_phone, **{"x-phone": "one"}).status_code, 500)
        self.assertFalse(self.login(TOKEN))

    def test_a_phone_that_was_away_for_90_days_has_to_pair_again(self):
        self.assertFalse(self.login(OLD))

    def test_the_key_of_this_pc_is_no_phone_token(self):
        self.assertFalse(self.login(PC_KEY))

    def test_fingerprints_and_strange_tokens_open_nothing(self):
        for token in (hashlib.sha256(TOKEN.encode()).hexdigest(), "", "\ud800", "x" * 100_000, "null"):
            self.assertFalse(self.login(token))

    def test_pairing_again_ends_the_old_token(self):
        self.new_code()
        request = FakeRequest("000150")

        async def stream():
            yield json.dumps({"code": "000150", "old": TOKEN}).encode()
        request.stream = stream
        self.assertTrue(self.login(json.loads(asyncio.run(self.s.pair(request)).body)["token"]))
        self.assertFalse(self.login(TOKEN))
        self.assertTrue(self.login(OTHER))

    def test_changing_the_clock_does_not_help(self):
        with patch.object(self.s.time, "time", return_value=time.time() - 30 * 86400):
            for _ in range(5):
                self.s.record_fail(("token", "192.168.1.99"))
        with patch.object(self.s.time, "monotonic", return_value=time.monotonic() + self.s.LOCKOUT_SECONDS + 1):
            self.assertFalse(self.s.is_locked(("token", "192.168.1.99")))
        self.s.fails.clear()
        self.s.phones.everyone[0]["used"] = time.time() + 900 * 86400
        self.assertTrue(self.login(TOKEN))
        self.assertLessEqual(self.s.phones.everyone[0]["used"], time.time())

    def test_strangers_cannot_flood_the_log(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            for _ in range(500):
                self.s.note("[rejected] someone")
        self.assertEqual(len(out.getvalue().splitlines()), 30)

    def test_one_damaged_entry_does_not_cost_the_others(self):
        (self.dir / "phones.json").write_text(json.dumps([None, phone("one", TOKEN), {"id": 1}]))
        self.assertEqual([p["id"] for p in self.s.phones.load()], ["one"])
        (self.dir / "phones.json").write_text("[" * 200_000)
        self.assertEqual(self.s.phones.load(), [])

    def test_a_damaged_list_lets_nobody_in(self):
        good = phone("one", TOKEN)
        for text in ("", "{}", "[null]", "[1]", "null", json.dumps([{**good, "fingerprint": None}]), json.dumps([{**good, "used": "now"}])):
            (self.dir / "phones.json").write_text(text)
            self.assertEqual(self.s.phones.load(), [], text)

    def test_only_the_window_on_this_pc_sees_and_removes_phones(self):
        self.assertEqual(len(self.local(self.s.list_phones)), 3)
        self.assertNotIn("fingerprint", self.local(self.s.list_phones)[0])
        for change in ({"key": TOKEN}, {"key": ""}, {"ip": "192.168.1.99"}, {"host": "evil.example"}, {"origin": "https://evil.example"}):
            self.assertEqual(self.local(self.s.list_phones, **change).status_code, 404)
            self.assertEqual(self.local(self.s.remove_phone, **{"x-phone": "one", **change}).status_code, 404)
        self.assertTrue(self.login(TOKEN))

    def test_too_many_waiting_connections_are_refused(self):
        async def flood():
            gate = asyncio.Event()
            socks = [FakeSocket(TOKEN, gate) for _ in range(self.s.MAX_WAITING + 1)]
            jobs = [asyncio.create_task(self.s.ws(k)) for k in socks]
            await asyncio.sleep(0.05)
            gate.set()
            await asyncio.gather(*jobs)
            return sum(bool(k.sent) for k in socks), self.s.waiting

        self.assertEqual(asyncio.run(flood()), (self.s.MAX_WAITING, {}))

    # ---- host and origin ----
    def test_dns_rebinding_is_refused(self):
        self.new_code()
        self.assertEqual(
            self.pair("000150", host="evil.example:8000", origin="http://evil.example:8000"), 403)

    def test_other_origin_is_refused(self):
        self.new_code()
        self.assertEqual(self.pair("000150", origin="http://evil.example"), 403)

    def test_normal_phone_page_is_allowed(self):
        self.new_code()
        self.assertEqual(self.pair("000150", origin="http://" + GOOD_HOST), 200)

    def test_extra_host_from_file_is_allowed(self):
        (self.dir / "allowed_hosts.txt").write_text("# my names\nMyPC.example.ts.net\n")
        self.new_code()
        self.assertEqual(self.pair("000150", host="mypc.example.ts.net:8000"), 200)

    # ---- docs ----
    def test_api_docs_are_off(self):
        paths = {getattr(r, "path", "") for r in self.s.app.routes}
        self.assertFalse(paths & {"/docs", "/redoc", "/openapi.json"})


if __name__ == "__main__":
    unittest.main()

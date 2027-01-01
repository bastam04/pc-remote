"""Tests for the screen view and the sound: who may watch and listen, what gets sent and where a tap lands.

A real server runs on a spare port with fake monitors, a fake sign and a fake keyboard and
mouse, so nothing of your screen is read and your pointer never moves.
"""
import asyncio
import contextlib
import importlib.util
import io
import hashlib
import json
import urllib.request
import shutil
import socket
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import PIL.Image
import PIL.JpegImagePlugin  # noqa: F401
import uvicorn
from websockets.exceptions import ConnectionClosed, InvalidStatus
from websockets.sync.client import connect

APP = Path(__file__).resolve().parent.parent / "app"
FAKES = ("pynput", "pynput.keyboard", "pynput.mouse", "pyperclip")
TOKEN, PC_KEY = "test-token-not-a-real-one", "test-key-for-this-pc-only"
# main, one to the left of it (negative), one above to the right and turned upright
MONITORS = [(0, 0, 2560, 1440), (-1920, 120, 1920, 1080), (2560, -700, 1080, 1920)]


class FakeScreen:
    def __init__(self):
        self.screens, self.number, self.moving, self.broken, self.grabs = list(MONITORS), 0, False, False, 0
        self.is_locked = False

    def locked(self):
        return self.is_locked

    def monitors(self):
        return list(self.screens)

    def grab(self, monitor, longest):
        if self.broken:
            raise OSError("locked")
        self.grabs += 1
        self.number += self.moving
        k = min(1, longest / max(monitor[2], monitor[3]))
        w, h = round(monitor[2] * k), round(monitor[3] * k)
        return bytes([self.number % 256, 90, 160, 0]) * (w * h), w, h


class FakeSign:
    made, works = [], True

    def __init__(self, on_stop):
        self.on_stop, self.up = on_stop, False
        FakeSign.made.append(self)

    def show(self):
        self.up = FakeSign.works
        return self.up

    def alive(self):
        return self.up

    def hide(self):
        self.up = False

    def refresh(self):
        pass


class FakeSpeakers:
    """Plays the numbers 1, 2, 3 and so on, one for each piece, as long as it is told to."""
    opened, closed, missing, breaks, silent = 0, 0, False, False, False

    def __init__(self):
        if FakeSpeakers.missing:
            raise OSError("nothing to play on")
        FakeSpeakers.opened += 1
        self.number = 0

    def read(self):
        if FakeSpeakers.breaks:
            FakeSpeakers.breaks = False
            raise OSError("unplugged")
        self.number += 1
        return bytes([0 if FakeSpeakers.silent else self.number % 100 + 1]) * 3840

    def close(self):
        FakeSpeakers.closed += 1


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class ScreenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp()).resolve()
        for name in ("server.py", "screen.py", "com.py", "hdr.py", "sound.py", "phones.py"):
            shutil.copy(APP / name, cls.dir)
        (cls.dir / "phones.json").write_text(json.dumps([{"id": "one", "name": "iPhone", "fingerprint": hashlib.sha256(TOKEN.encode()).hexdigest(),
                                                          "paired": time.time(), "used": time.time()}]))
        (cls.dir / "token.txt").write_text(PC_KEY)
        paths = SimpleNamespace(DATA=cls.dir, RES=cls.dir)
        spec = importlib.util.spec_from_file_location("server_with_screen", cls.dir / "server.py")
        cls.s = importlib.util.module_from_spec(spec)
        sys.path.insert(0, str(cls.dir))
        try:
            with patch.dict(sys.modules, {**{n: MagicMock() for n in FAKES}, "paths": paths}):
                sys.modules.pop("screen", None)
                sys.modules.pop("sound", None)
                sys.modules.pop("phones", None)
                spec.loader.exec_module(cls.s)
        finally:
            sys.path.remove(str(cls.dir))
        cls.screen = cls.s.screen
        cls.sound = cls.s.sound
        cls.sound.SOURCE = FakeSpeakers
        cls.RealSign = cls.screen.Sign
        cls.screen.Sign = FakeSign
        cls.user32 = cls.screen.user32 = MagicMock()
        cls.quiet = contextlib.redirect_stdout(io.StringIO())
        cls.quiet.__enter__()
        cls.port = free_port()
        cls.server = uvicorn.Server(uvicorn.Config(cls.s.app, host="127.0.0.1", port=cls.port,
                                                   log_level="critical", ws_max_size=1_000_000))
        cls.thread = threading.Thread(target=cls.server.run, daemon=True)
        cls.thread.start()
        while not cls.server.started:
            time.sleep(0.02)

    @classmethod
    def tearDownClass(cls):
        cls.server.should_exit = True
        cls.thread.join(timeout=10)
        cls.quiet.__exit__(None, None, None)
        shutil.rmtree(cls.dir, ignore_errors=True)

    def setUp(self):
        self.wait(lambda: self.screen.viewers == 0)
        self.fake = self.screen.SOURCE = FakeScreen()
        FakeSign.made, FakeSign.works = [], True
        self.wait(lambda: FakeSpeakers.opened == FakeSpeakers.closed)
        FakeSpeakers.opened = FakeSpeakers.closed = 0
        FakeSpeakers.missing = FakeSpeakers.breaks = FakeSpeakers.silent = False
        self.s.fails.clear()
        self.screen.set_on(False)
        self.screen.ACK_TIMEOUT = 10
        self.user32.reset_mock()
        self.s.mouse.reset_mock()

    # ---- helpers ----
    def wait(self, check, seconds=3):
        end = time.time() + seconds
        while not check():
            self.assertLess(time.time(), end, "waited too long")
            time.sleep(0.02)

    def open(self, path="/screen", token=TOKEN, origin=None, **kw):
        ws = connect(f"ws://127.0.0.1:{self.port}{path}", origin=origin, max_size=None, legacy=True, **kw)
        self.addCleanup(ws.close)
        if token is not None:
            ws.send(token)
        return ws

    def next(self, ws, timeout=3):
        m = ws.recv(timeout=timeout)
        return m if isinstance(m, bytes) else json.loads(m)

    def until(self, ws, want, seconds=3):
        """The next message of one kind. "frame" means a picture, or a piece of sound."""
        end = time.time() + seconds
        while time.time() < end:
            m = self.next(ws)
            if ("frame" if isinstance(m, bytes) else m["type"]) == want:
                return m
        self.fail("never got " + want)

    def gather(self, ws, seconds):
        got, end = [], time.time() + seconds
        while time.time() < end:
            try:
                got.append(self.next(ws, max(0.01, end - time.time())))
            except TimeoutError:
                break
        return got

    def ack(self, ws):
        ws.send(json.dumps({"type": "ack"}))

    def closed_with(self, ws, timeout=4):
        with self.assertRaises(ConnectionClosed) as caught:
            while True:
                ws.recv(timeout=timeout)
        return caught.exception.rcvd.code

    def watch(self):
        self.screen.set_on(True)
        ws = self.open()
        return ws, self.until(ws, "frame")

    # ---- who may watch ----
    def test_wrong_tokens_lock_out_both_sockets_together(self):
        for i, path in enumerate(("/screen", "/ws", "/screen", "/ws", "/screen")):
            self.assertEqual(self.closed_with(self.open(path, "wrong")), 4001)
        for path in ("/screen", "/ws"):
            self.assertEqual(self.closed_with(self.open(path, None)), 4029)
        self.assertEqual(self.fake.grabs, 0)

    def test_nothing_without_the_token(self):
        self.screen.set_on(True)
        ws = self.open(token=None)
        with self.assertRaises(TimeoutError):
            ws.recv(timeout=1)
        self.assertEqual(self.closed_with(ws, 8), 1008)  # after 5 seconds
        self.assertEqual(self.fake.grabs, 0)

    def test_other_origin_and_host_are_refused(self):
        self.screen.set_on(True)
        for origin in ("http://evil.example", "null", "http://127.0.0.1:1"):
            with self.assertRaises(InvalidStatus):
                self.open(origin=origin)
        self.open(origin=f"http://127.0.0.1:{self.port}")
        with self.assertRaises(InvalidStatus):  # a website that points its own name at this PC
            connect("ws://evil.example/screen", sock=socket.create_connection(("127.0.0.1", self.port)),
                    origin="http://evil.example", legacy=True)

    # ---- the switch ----
    def test_off_by_default_and_the_phone_cannot_turn_it_on(self):
        self.assertFalse((self.dir / "screen-on").exists())
        ws = self.open()
        self.assertEqual(self.next(ws), {"type": "ok"})
        self.assertEqual(self.next(ws), {"type": "off"})
        phone = self.open("/ws")
        self.next(phone)
        for message in ({"type": "on"}, {"type": "screen", "on": True}, {"type": "screen_on"}):
            ws.send(json.dumps(message))
            phone.send(json.dumps(message))
        phone.send(json.dumps({"type": "mouse_to", "x": .5, "y": .5, "monitor": 0}))
        phone.send(json.dumps({"type": "ping"}))
        self.next(phone)
        self.assertTrue(all(not isinstance(m, bytes) and m["type"] == "off" for m in self.gather(ws, 1)))
        self.assertFalse(self.screen.is_on())
        self.assertEqual((self.fake.grabs, FakeSign.made, self.user32.SetCursorPos.called), (0, [], False))

    def test_turning_it_on_and_off_while_connected(self):
        ws = self.open()
        self.until(ws, "off")
        self.screen.set_on(True)
        self.until(ws, "frame")
        self.screen.set_on(False)
        start = time.time()
        self.until(ws, "off")
        self.assertLess(time.time() - start, 1)
        self.wait(lambda: not FakeSign.made[0].up)
        self.assertEqual(self.screen.viewers, 0)

    # ---- pictures ----
    def test_picture_is_a_jpeg_of_the_right_size(self):
        ws, frame = self.watch()
        self.assertEqual(frame[0], 0)
        self.assertEqual(PIL.Image.open(io.BytesIO(frame[1:])).size, (1280, 720))

    def test_at_most_two_pictures_wait_for_an_answer(self):
        self.screen.set_on(True)
        self.fake.moving = True
        ws = self.open()
        self.assertEqual(sum(isinstance(m, bytes) for m in self.gather(ws, 1)), 2)
        self.ack(ws)
        self.assertEqual(sum(isinstance(m, bytes) for m in self.gather(ws, .7)), 1)

    def test_unchanged_pictures_are_not_sent_again(self):
        ws, _ = self.watch()
        self.ack(ws)
        got = self.gather(ws, 2.5)
        self.assertFalse([m for m in got if isinstance(m, bytes)])
        self.assertIn({"type": "alive"}, got)
        self.fake.number += 1
        self.until(ws, "frame")

    def test_a_phone_that_stops_answering_is_dropped(self):
        self.screen.ACK_TIMEOUT = 1
        self.fake.moving = True
        ws, _ = self.watch()
        self.closed_with(ws)
        self.wait(lambda: self.screen.viewers == 0)

    def test_slow_answers_make_smaller_pictures_and_quick_ones_bigger(self):
        viewer = self.screen.Viewer(None, "test", lambda: True)
        for _ in range(10):
            viewer.changed_level -= 3
            viewer.adapt(.5)
        self.assertEqual(viewer.level, 0)
        for _ in range(40):
            viewer.changed_level -= 3
            viewer.adapt(.01)
        self.assertEqual(viewer.level, len(self.screen.LEVELS) - 1)
        self.assertEqual(self.screen.picture_size(800, 600, 1920), (800, 600))
        self.assertEqual(self.screen.picture_size(1080, 1920, 1280), (720, 1280))

    def test_capture_failure_is_reported_and_recovers(self):
        ws, _ = self.watch()
        self.ack(ws)
        self.fake.broken = True
        self.assertIn("can't be shown", self.until(ws, "error")["text"])
        self.fake.broken = False  # same picture as before, and it must still be sent again
        self.until(ws, "frame")

    def test_switching_and_losing_a_monitor(self):
        ws, _ = self.watch()
        ws.send(json.dumps({"type": "monitor", "index": 2}))
        self.assertEqual(self.until(ws, "monitors"), {"type": "monitors", "count": 3, "current": 2})
        frame = self.until(ws, "frame")
        self.assertEqual((frame[0], PIL.Image.open(io.BytesIO(frame[1:])).size), (2, (720, 1280)))
        self.ack(ws)
        self.ack(ws)
        del self.fake.screens[1:]
        self.assertEqual(self.until(ws, "monitors"), {"type": "monitors", "count": 1, "current": 0})
        self.assertEqual(self.until(ws, "frame")[0], 0)

    def test_strange_messages_are_ignored(self):
        ws, _ = self.watch()
        for text in ("x", "", "[]", "null", "1", "[" * 150, '{"type":"monitor","index":true}', '{"type":"monitor","index":-1}',
                     '{"type":"monitor","index":1e400}', '{"type":"monitor","index":"1"}', '{"type":[]}', "a" * 500_000):
            ws.send(text)
        ws.send(b"\x00\x01binary")
        self.ack(ws)
        self.fake.number += 1
        self.assertEqual(self.until(ws, "frame")[0], 0)
        ws.send("a" * 2_000_000)  # over the server's limit, so the connection ends
        self.assertEqual(self.closed_with(ws), 1009)
        self.wait(lambda: self.screen.viewers == 0)

    # ---- the sign on the PC ----
    def test_one_sign_while_anyone_watches(self):
        first, _ = self.watch()
        second = self.open()
        self.until(second, "frame")
        self.assertEqual((len(FakeSign.made), self.screen.viewers, len(self.s.CONNECTED)), (1, 2, 0))
        first.close()
        self.wait(lambda: self.screen.viewers == 1)
        self.assertTrue(FakeSign.made[0].up)
        second.close()
        self.wait(lambda: self.screen.viewers == 0 and not FakeSign.made[0].up)

    def test_stop_button_ends_the_view_and_turns_the_switch_off(self):
        ws, _ = self.watch()
        sign = FakeSign.made[0]
        sign.on_stop()
        sign.up = False
        self.until(ws, "off")
        self.assertFalse(self.screen.is_on())

    def test_stop_works_when_the_switch_file_is_stuck(self):
        ws, _ = self.watch()
        with mock.patch.object(self.screen, "set_on", side_effect=PermissionError):
            FakeSign.made[0].on_stop()
        self.assertTrue(self.screen.SWITCH.exists())
        self.assertFalse(self.screen.is_on())
        self.until(ws, "off")
        time.sleep(.05)
        self.screen.set_on(True)  # turned on again at the PC
        self.until(ws, "frame")

    def test_the_sign_can_be_dragged_but_not_off_the_screen(self):
        screen, user32 = self.screen, self.user32
        main, left = (0, 0, 2560, 1392), (-1920, 120, 0, 1152)
        at = [0, 0]  # where the window is
        self.addCleanup(user32.reset_mock, return_value=True, side_effect=True)

        def monitor(point, otherwise):
            for n, (l, t, r, b) in enumerate((main, left), 1):
                if l <= point.x < r and t <= point.y < b:
                    return n
            return 1 if otherwise else 0

        def fill(rect, box):
            rect.left, rect.top, rect.right, rect.bottom = box

        user32.MonitorFromPoint.side_effect = monitor
        user32.GetMonitorInfoW.side_effect = lambda m, info: fill(info._obj.rcWork, (main, left)[m - 1]) or True
        user32.GetWindowRect.side_effect = lambda h, r: fill(r._obj, (at[0], at[1], at[0] + 376, at[1] + 48))
        user32.SetWindowPos.side_effect = lambda h, after, x, y, *rest: at.__setitem__(slice(None), (x, y))
        user32.SystemParametersInfoW.side_effect = lambda a, b, area, c: fill(area._obj, main)
        stops = []

        def make():
            sign = self.RealSign(lambda: stops.append(1))
            sign.hwnd, sign.k, sign.size, sign.button = 7, 1, (376, 48), screen.wintypes.RECT(298, 8, 368, 40)
            user32.ReleaseCapture.side_effect = sign.drop  # Windows answers with WM_CAPTURECHANGED
            sign.place()
            return sign

        def drag(sign, x, y):
            sign.press(20, 20)
            sign.move(20 + x - at[0], 20 + y - at[1], 1)
            sign.release(20, 20)

        screen.PLACE.unlink(missing_ok=True)
        self.addCleanup(screen.PLACE.unlink, missing_ok=True)
        sign = make()
        self.assertEqual(at, [2168, 1328])
        sign.press(20, 20), sign.move(22, 21, 1), sign.release(22, 21)  # a click is not a drag
        self.assertEqual((at, screen.PLACE.exists()), ([2168, 1328], False))
        drag(sign, 500, 300)
        sign.place()  # the timer leaves it there
        self.assertEqual(at, [500, 300])
        sign.move(200, 30, 0)  # not held any more
        self.assertEqual(at, [500, 300])
        drag(sign, 1200, 9000)  # never below the edge
        sign = make()
        self.assertEqual(at, [1200, 1344])
        drag(sign, -1500, 500)  # another monitor
        sign = make()
        self.assertEqual(at, [-1500, 500])
        sign.press(20, 20), sign.move(60, 20, 1), sign.move(90, 20, 0)  # the button came up unseen
        self.assertEqual((at, sign.held), ([-1460, 500], None))
        # Stop needs a whole click on the button
        sign.press(20, 20), sign.release(310, 20)
        sign.press(310, 20), sign.move(20, 20, 1), sign.release(20, 20)
        self.assertEqual((stops, at), ([], [-1460, 500]))
        sign.press(310, 20), sign.release(311, 21)
        self.assertEqual(stops, [1])
        # A monitor that is gone, or a broken file: back to the corner
        for text in ("9000 9000", "-99999999999999 4", "1", "a b", "", "\u00e9 1"):
            screen.PLACE.write_text(text, "utf-8")
            make()
            self.assertEqual(at, [2168, 1328], text)

    def test_a_slow_sign_does_not_hold_up_the_mouse(self):
        phone = self.open("/ws")
        self.next(phone)
        with mock.patch.object(FakeSign, "show", lambda sign: time.sleep(1) or setattr(sign, "up", True) or True):
            self.screen.set_on(True)
            self.open()
            time.sleep(.3)
            begin = time.time()
            phone.send(json.dumps({"type": "ping"}))
            self.next(phone)
            self.assertLess(time.time() - begin, .5)
            self.wait(lambda: self.screen.viewers == 1)

    def test_a_removed_phone_is_cut_off_at_once(self):
        ws, _ = self.watch()
        phone = self.open("/ws")
        self.next(phone)
        phone.send(json.dumps({"type": "down", "key": "ctrl"}))
        phone.send(json.dumps({"type": "ping"}))
        self.next(phone)
        everyone = list(self.s.phones.everyone)
        try:
            request = urllib.request.Request(f"http://127.0.0.1:{self.port}/phones/remove", method="POST", headers={"X-Token": PC_KEY, "X-Phone": "one"})
            with urllib.request.urlopen(request, timeout=5) as answer:
                self.assertEqual(answer.status, 204)
            self.assertEqual((self.closed_with(ws), self.closed_with(phone)), (4001, 4001))
            self.wait(lambda: self.screen.viewers == 0 and not self.s.CONNECTED and not self.s.LOGGED_IN)
            self.assertTrue(self.s.kb.release.called)
            self.assertEqual(self.closed_with(self.open()), 4001)
        finally:
            self.s.phones.everyone[:] = everyone

    def test_a_removed_phone_stops_typing_in_the_middle_of_a_text(self):
        phone, everyone, typed = self.open("/ws"), list(self.s.phones.everyone), []
        self.next(phone)
        try:
            with patch.object(self.s.kb, "tap", side_effect=lambda key: (typed.append(key), time.sleep(.001))):
                for _ in range(3):
                    phone.send(json.dumps({"type": "edit", "back": 0, "text": "x" * 4000}))
                self.wait(lambda: len(typed) > 100)
                self.assertTrue(asyncio.run_coroutine_threadsafe(self.cut_off("one"), self.loop()).result(5))
                before = len(typed)
                time.sleep(.5)
                self.assertLessEqual(len(typed) - before, 50)
        finally:
            self.s.phones.everyone[:] = everyone

    async def cut_off(self, phone_id):
        return self.s.forget(phone_id)

    def loop(self):
        return self.server.servers[0].get_loop()

    def test_silence_lets_go_of_held_keys(self):
        with patch.object(self.s, "SILENCE", .5):
            phone = self.open("/ws")
            self.next(phone)
            phone.send(json.dumps({"type": "mouse_down", "button": "left"}))
            self.assertEqual(self.next(phone, 5), {"type": "released"})
            self.assertTrue(self.s.mouse.release.called)

    def test_a_sign_that_disappears_ends_the_view(self):
        ws, _ = self.watch()
        FakeSign.made[0].up = False
        self.until(ws, "off")
        self.assertFalse(self.screen.is_on())

    def test_no_sign_no_picture(self):
        FakeSign.works = False
        self.screen.set_on(True)
        ws = self.open()
        got = self.gather(ws, 1.5)
        self.assertFalse([m for m in got if isinstance(m, bytes)])
        self.assertIn("error", [m["type"] for m in got])
        self.assertEqual((self.fake.grabs, self.screen.viewers), (0, 0))

    def test_a_screen_socket_does_not_let_go_of_held_keys(self):
        phone = self.open("/ws")
        self.next(phone)
        phone.send(json.dumps({"type": "mouse_down", "button": "left"}))
        phone.send(json.dumps({"type": "ping"}))
        self.next(phone)
        self.watch()[0].close()
        time.sleep(.3)
        self.assertFalse(self.s.mouse.release.called)
        self.assertEqual(len(self.s.CONNECTED), 1)

    # ---- sound ----
    def test_sound_needs_the_token_and_the_right_address(self):
        self.screen.set_on(True)
        self.assertEqual(self.closed_with(self.open("/sound", "wrong")), 4001)
        with self.assertRaises(InvalidStatus):
            self.open("/sound", origin="http://evil.example")
        self.assertEqual(FakeSpeakers.opened, 0)

    def test_no_sound_until_the_switch_is_on(self):
        ws = self.open("/sound")
        for message in ('{"type":"on"}', "x", b"\x00"):
            ws.send(message)
        self.assertTrue(all(not isinstance(m, bytes) for m in self.gather(ws, 1)))
        self.assertEqual((FakeSpeakers.opened, FakeSign.made), (0, []))
        self.screen.set_on(True)
        self.until(ws, "frame")
        self.assertEqual(self.screen.listeners, 1)
        self.screen.set_on(False)
        self.until(ws, "off")
        self.wait(lambda: FakeSpeakers.closed == 1 and self.screen.listeners == 0 and not FakeSign.made[0].up)

    def hear(self):
        self.screen.set_on(True)
        ws = self.open("/sound")
        return ws, self.until(ws, "frame")

    def test_sound_arrives_whole_and_in_order(self):
        ws, first = self.hear()
        got = [first] + [m for m in self.gather(ws, .5) if isinstance(m, bytes)]
        self.assertGreater(len(got), 10)
        self.assertEqual({len(m) for m in got}, {3840})
        numbers = [m[0] for m in got]
        self.assertEqual(numbers, [(numbers[0] - 1 + i) % 100 + 1 for i in range(len(numbers))])

    def test_silence_is_not_sent(self):
        FakeSpeakers.silent = True
        self.screen.set_on(True)
        ws = self.open("/sound")
        got = self.gather(ws, 2)
        self.assertFalse([m for m in got if isinstance(m, bytes)])
        self.assertIn({"type": "alive"}, got)
        FakeSpeakers.silent = False
        self.until(ws, "frame")

    def test_stop_and_a_lost_sign_end_the_sound(self):
        ws, _ = self.hear()
        FakeSign.made[0].on_stop()
        self.until(ws, "off")
        self.wait(lambda: FakeSpeakers.closed == 1)
        self.screen.set_on(True)
        self.until(ws, "frame")
        FakeSign.made[1].up = False
        self.until(ws, "off")
        self.assertFalse(self.screen.is_on())

    def test_no_sign_no_sound(self):
        FakeSign.works = False
        self.screen.set_on(True)
        self.assertIn("error", [m["type"] for m in self.gather(self.open("/sound"), 1)])
        self.assertEqual(FakeSpeakers.opened, 0)

    def test_no_sound_on_the_lock_screen(self):
        ws, _ = self.hear()
        self.fake.is_locked = True
        self.until(ws, "alive")
        self.assertFalse([m for m in self.gather(ws, .5) if isinstance(m, bytes)])
        self.fake.is_locked = False
        self.until(ws, "frame")

    def test_new_speakers_and_no_speakers(self):
        ws, _ = self.hear()
        FakeSpeakers.breaks = True
        self.wait(lambda: FakeSpeakers.opened == 2)
        self.until(ws, "frame")
        ws.close()
        FakeSpeakers.missing = True
        ws = self.open("/sound")
        self.assertEqual(self.until(ws, "error")["text"], self.sound.NO_SOUND)
        FakeSpeakers.missing = False
        self.until(ws, "frame", 5)

    def test_a_frozen_phone_does_not_keep_the_sound_running(self):
        ways = (lambda: self.screen.set_on(False), lambda: FakeSign.made[-1].on_stop(),
                lambda: self.s.LOGGED_IN.clear())
        for stop in ways:
            FakeSpeakers.opened = FakeSpeakers.closed = 0
            self.screen.set_on(True)
            with patch.object(self.s.WebSocket, "send_bytes", lambda sock, data: asyncio.sleep(60)):
                self.open("/sound")
                self.wait(lambda: self.screen.listeners == 1)
                time.sleep(.3)
                stop()
                self.wait(lambda: self.screen.listeners == 0 and FakeSpeakers.opened == FakeSpeakers.closed == 1, 1)

    def test_speakers_that_always_break_are_reported(self):
        self.screen.set_on(True)
        with patch.object(FakeSpeakers, "read", side_effect=OSError("broken")):
            ws = self.open("/sound")
            self.assertEqual(self.until(ws, "error")["text"], self.sound.NO_SOUND)
            time.sleep(1)
            self.assertEqual(FakeSpeakers.opened, 1)

    def test_picture_and_sound_share_one_sign(self):
        picture, _ = self.watch()
        ws, _ = self.hear()
        self.assertEqual((len(FakeSign.made), self.screen.viewers, self.screen.listeners), (1, 2, 1))
        ws.close()
        self.wait(lambda: self.screen.listeners == 0)
        self.assertTrue(FakeSign.made[0].up)
        self.assertEqual((self.screen.viewers, len(self.s.CONNECTED)), (1, 0))

    def test_a_removed_phone_hears_nothing_more(self):
        ws, _ = self.hear()
        everyone = list(self.s.phones.everyone)
        try:
            self.assertTrue(asyncio.run_coroutine_threadsafe(self.cut_off("one"), self.loop()).result(5))
            self.assertEqual(self.closed_with(ws), 4001)
            self.wait(lambda: self.screen.listeners == 0)
        finally:
            self.s.phones.everyone[:] = everyone

    # ---- where a tap lands ----
    def test_tap_positions_on_every_monitor(self):
        self.screen.set_on(True)
        move = self.user32.SetCursorPos
        for (x, y, monitor), pixel in (((0, 0, 0), (0, 0)), ((1, 1, 0), (2559, 1439)), ((.5, .5, 0), (1280, 720)),
                                       ((0, 0, 1), (-1920, 120)), ((.5, .5, 1), (-960, 660)), ((1, 1, 1), (-1, 1199)),
                                       ((0, 0, 2), (2560, -700)), ((.25, .75, 2), (2830, 740))):
            self.assertTrue(self.screen.move_to(x, y, monitor))
            move.assert_called_with(*pixel)
        self.user32.SetThreadDpiAwarenessContext.assert_called()

    def test_strange_positions_are_refused(self):
        self.screen.set_on(True)
        phone = self.open("/ws")
        self.next(phone)
        good = {"type": "mouse_to", "x": .5, "y": .5, "monitor": 0}
        for bad in ({"x": -.01}, {"x": 1.01}, {"y": True}, {"x": "0.5"}, {"x": None}, {"x": float("nan")},
                    {"y": float("inf")}, {"x": 10 ** 400}, {"monitor": 3}, {"monitor": -1}, {"monitor": True},
                    {"monitor": 0.0}, {"monitor": None}):
            phone.send(json.dumps({**good, **bad}))
        phone.send(json.dumps({"type": "mouse_to"}))
        phone.send(json.dumps({"type": "ping"}))
        self.assertEqual(self.next(phone), {"type": "ack"})  # still connected
        self.assertFalse(self.user32.SetCursorPos.called)
        phone.send(json.dumps(good))
        phone.send(json.dumps({"type": "ping"}))
        self.next(phone)
        self.user32.SetCursorPos.assert_called_with(1280, 720)

    # ---- the pointer in the picture ----
    def test_pointer_shows_after_touch_but_not_when_hidden(self):
        arrow, own = 111, 222
        # flags, the pointer Windows reports, the one that must be drawn
        for flags, handle, drawn in ((1, own, own), (2, None, arrow), (2, own, own), (0, own, None), (0, None, None)):
            user32, gdi32 = MagicMock(), MagicMock()

            def cursor(where):
                where._obj.flags, where._obj.hCursor = flags, handle
                where._obj.pt.x, where._obj.pt.y = -960, 660  # the middle of the second monitor
                return 1

            def icon(shape, where):
                where._obj.hbmMask = where._obj.hbmColor = 5
                where._obj.xHotspot, where._obj.yHotspot = 3, 6
                return 1

            def size(bitmap, length, where):
                where._obj.bmWidth = where._obj.bmHeight = 32
                return 1

            user32.GetCursorInfo.side_effect, user32.GetIconInfo.side_effect = cursor, icon
            user32.LoadCursorW.return_value, gdi32.GetObjectW.side_effect = arrow, size
            with patch.object(self.screen, "user32", user32), patch.object(self.screen, "gdi32", gdi32):
                self.screen.draw_pointer(9, -1920, 120, .5, .5, 1920)
            if drawn is None:
                self.assertFalse(user32.DrawIconEx.called)
            else:  # twice its size, and its tip still in the middle
                user32.DrawIconEx.assert_called_once_with(9, 480 - 6, 270 - 12, drawn, 64, 64, 0, None, 3)
                self.assertEqual(gdi32.DeleteObject.call_count, 2)


if __name__ == "__main__":
    unittest.main()

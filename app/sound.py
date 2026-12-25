"""Plays the PC's sound on the phone, next to the picture of the screen.

It follows the same switch and the same sign as the screen, and only runs after someone tapped Sound
on the phone. Windows gives us what the speakers play (WASAPI loopback). The microphone is never used.
The sound goes over its own WebSocket, so a large picture can't hold it up, and it is never saved.
"""
import asyncio
import collections
import contextlib
import ctypes
import json
import threading
import time
import uuid

import screen

RATE, FRAME = 48000, 4            # 16 bit stereo, so one frame is 4 bytes
CHUNK = RATE // 50 * FRAME        # 20 ms in one message
MAX_WAITING = 10                  # pieces kept for a slow connection. Older ones are thrown away
QUIET = 50                        # after this many silent pieces in a row, nothing is sent until there is sound
NO_SOUND = "This PC has nothing to play sound on, so there is no sound to send."


# ---- Windows ----
class Guid(ctypes.Structure):
    _fields_ = [("bytes", ctypes.c_ubyte * 16)]

    def __init__(self, text):
        super().__init__((ctypes.c_ubyte * 16)(*uuid.UUID(text).bytes_le))


class WaveFormat(ctypes.Structure):
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [("tag", ctypes.c_ushort), ("channels", ctypes.c_ushort), ("rate", ctypes.c_uint), ("bytes_per_second", ctypes.c_uint),
                ("frame", ctypes.c_ushort), ("bits", ctypes.c_ushort), ("extra", ctypes.c_ushort)]


ENUMERATOR, I_ENUMERATOR = "BCDE0395-E52F-467C-8E3D-C4579291692E", "A95664D2-9614-4F35-A746-DE8DB63617E6"
I_CLIENT, I_CAPTURE = "1CB9AD4C-DBFA-4c32-B178-C2F568A703B2", "C8ADBD64-E71E-48a0-A4DE-185C395CD317"


def call(thing, number, *args):
    """Call one function of a Windows object by its place in the object's table. Raises OSError when it fails."""
    table = ctypes.cast(thing, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    result = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *[type(a) if isinstance(a, ctypes._SimpleCData) else ctypes.c_void_p for a in args])(table[number])(
        thing, *[a if isinstance(a, ctypes._SimpleCData) else ctypes.cast(a, ctypes.c_void_p) if a is not None else None for a in args])
    if result < 0:
        raise OSError(f"0x{result & 0xFFFFFFFF:08X}")
    return result


class Speakers:
    """What the PC is playing right now. Every call must come from one thread. Tests replace this with a fake one."""

    def __init__(self):
        self.ole = ctypes.WinDLL("ole32")
        self.ole.CoTaskMemFree.argtypes = [ctypes.c_void_p]
        self.kept, self.running = [], None
        self.started = self.ole.CoInitializeEx(None, 0) >= 0
        try:
            self.enumerator = self.keep(ctypes.c_void_p())
            made = self.ole.CoCreateInstance(ctypes.byref(Guid(ENUMERATOR)), None, 1, ctypes.byref(Guid(I_ENUMERATOR)), ctypes.byref(self.enumerator))
            if made < 0:
                raise OSError(f"0x{made & 0xFFFFFFFF:08X}")
            device = self.default()
            self.name, self.looked = self.name_of(device), time.monotonic()
            client = self.keep(ctypes.c_void_p())
            call(device, 3, ctypes.byref(Guid(I_CLIENT)), ctypes.c_uint(1), None, ctypes.byref(client))
            shape = WaveFormat(1, 2, RATE, RATE * FRAME, FRAME, 16, 0)
            # shared, loopback, and Windows turns whatever the speakers use into our format. 200 ms of room
            call(client, 3, ctypes.c_int(0), ctypes.c_uint(0x00020000 | 0x80000000 | 0x08000000), ctypes.c_longlong(2_000_000),
                 ctypes.c_longlong(0), ctypes.byref(shape), None)
            self.capture = self.keep(ctypes.c_void_p())
            call(client, 14, ctypes.byref(Guid(I_CAPTURE)), ctypes.byref(self.capture))
            call(client, 10)
            self.running = client
        except BaseException:
            self.close()
            raise

    def keep(self, thing):
        self.kept.append(thing)
        return thing

    def default(self):
        device = self.keep(ctypes.c_void_p())
        call(self.enumerator, 4, ctypes.c_int(0), ctypes.c_int(0), ctypes.byref(device))
        return device

    def name_of(self, device):
        text = ctypes.c_void_p()
        call(device, 5, ctypes.byref(text))
        name = ctypes.wstring_at(text.value)
        self.ole.CoTaskMemFree(text)
        return name

    def read(self):
        """The sound since the last call, maybe nothing. Raises OSError when the speakers went away or others are used now."""
        if time.monotonic() - self.looked > 1:
            self.looked = time.monotonic()
            device = self.default()
            changed = self.name_of(device) != self.name
            self.release(self.kept.pop())
            if changed:
                raise OSError("other speakers")
        got = []
        while True:
            size = ctypes.c_uint()
            call(self.capture, 5, ctypes.byref(size))
            if not size.value:
                return b"".join(got)
            data, frames, flags = ctypes.c_void_p(), ctypes.c_uint(), ctypes.c_uint()
            call(self.capture, 3, ctypes.byref(data), ctypes.byref(frames), ctypes.byref(flags), None, None)
            silent = flags.value & 2
            got.append(bytes(frames.value * FRAME) if silent else ctypes.string_at(data.value, frames.value * FRAME))
            call(self.capture, 4, frames)

    def release(self, thing):
        if thing:
            call(thing, 2)

    def close(self):
        if self.running:
            with contextlib.suppress(OSError):
                call(self.running, 11)
            self.running = None
        while self.kept:
            self.release(self.kept.pop())
        if self.started:
            self.started = False
            self.ole.CoUninitialize()


SOURCE = Speakers


# ---- one phone listening ----
class Listener:
    def __init__(self, sock, phone, allowed):
        self.sock, self.phone, self.allowed = sock, phone, allowed
        self.pieces, self.fresh = collections.deque(maxlen=MAX_WAITING), asyncio.Event()
        self.trouble = None      # what the capture thread has to say
        self.end = None          # set to stop the capture thread
        self.listening = False
        self.told, self.sent_at = None, 0

    def record(self, end, loop):
        """Runs in its own thread, because Windows wants all calls from the same one."""
        def tell(change):
            with contextlib.suppress(RuntimeError):  # the server is closing
                loop.call_soon_threadsafe(change)

        def add(piece):
            if not end.is_set():
                self.trouble = None
                self.pieces.append(piece)
                self.fresh.set()

        def fail():
            if not end.is_set():
                self.trouble = NO_SOUND

        said = False
        while not end.is_set():
            began = time.monotonic()
            speakers, rest, quiet = None, b"", QUIET
            try:
                speakers = SOURCE()
                tell(lambda: setattr(self, "trouble", None))
                while not end.wait(.008):
                    rest += speakers.read()
                    while len(rest) >= CHUNK:
                        piece, rest = rest[:CHUNK], rest[CHUNK:]
                        quiet = 0 if any(piece) else quiet + 1
                        if quiet <= QUIET:
                            tell(lambda piece=piece: add(piece))
            except OSError as e:
                if speakers is None or time.monotonic() - began < 1:  # nothing there, or it breaks every time
                    if not said:
                        print(f"[sound] can't listen: {e}", flush=True)
                    said = True
                    tell(fail)
                    end.wait(2)
                else:  # headphones were plugged in, or the speakers are gone. Try again with what is there now
                    print(f"[sound] starts again: {e}", flush=True)
                    said = False
                    end.wait(.2)
            except Exception as e:
                print(f"[sound] {type(e).__name__}: {e}", flush=True)
                tell(fail)
                end.wait(5)
            finally:
                if speakers is not None:
                    with contextlib.suppress(Exception):
                        speakers.close()

    async def send(self, what):
        """A phone that froze takes nothing more. Stop must still work then, so never wait here without looking."""
        sending = asyncio.ensure_future((self.sock.send_bytes if isinstance(what, bytes) else self.sock.send_text)(what))
        try:
            for _ in range(20):  # 5 seconds
                await asyncio.wait([sending], timeout=.25)
                if sending.done():
                    return sending.result()
                if not screen.is_on() or not self.allowed():
                    break
                if self.listening and not screen.sign.alive():
                    screen.stop_button()
                    break
            raise TimeoutError
        finally:
            sending.cancel()

    async def tell(self, message):
        """Send a state. Repeated now and then, so the phone knows we are still here."""
        if message != self.told or time.monotonic() - self.sent_at > 1.5:
            self.told, self.sent_at = message, time.monotonic()
            await self.send(json.dumps(message))

    def leave(self):
        if self.end:
            self.end.set()
            self.end = None
        self.pieces.clear()
        if self.listening:
            self.listening = False
            screen.stop_watching(sound=True)
            print(f"[sound] stopped {self.phone}", flush=True)

    async def step(self):
        """Do the next thing and return how long to wait."""
        if not screen.is_on():
            self.leave()
            await self.tell({"type": "off"})
            return .3
        if self.listening and not screen.sign.alive():
            screen.stop_button()  # without the sign nothing may be sent
            return 0
        if not self.listening:
            if not await screen.start_watching(sound=True):
                await self.tell({"type": "error", "text": "The PC can't show its sign, so the sound stays off."})
                return 1
            self.listening, self.end = True, threading.Event()
            threading.Thread(target=self.record, args=(self.end, asyncio.get_running_loop()), daemon=True).start()
            print(f"[sound] started {self.phone}", flush=True)
        if not self.pieces:
            self.fresh.clear()
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self.fresh.wait(), .3)
        # Nobody can see the sign on the lock screen, so nothing is sent there either
        if self.pieces and screen.is_on() and self.allowed() and screen.sign.alive() and not screen.SOURCE.locked():
            self.told, self.sent_at = None, time.monotonic()
            await self.send(self.pieces.popleft())
        else:
            self.pieces.clear()
            await self.tell({"type": "error", "text": self.trouble} if self.trouble else {"type": "alive"})
        return 0


async def hear(sock, phone, allowed):
    """Runs one /sound connection, after the token was checked. allowed() is False once the phone was removed."""
    listener = Listener(sock, phone, allowed)

    async def wait_for_end():  # the phone has nothing to say here, except goodbye
        while (await sock.receive())["type"] != "websocket.disconnect":
            pass

    reader = asyncio.ensure_future(wait_for_end())
    try:
        await sock.send_text(json.dumps({"type": "ok"}))
        while not reader.done() and allowed():
            pause = await listener.step()
            if pause:
                await asyncio.wait([reader], timeout=pause)
            else:
                await asyncio.sleep(0)
    except Exception as e:
        if type(e).__name__ != "WebSocketDisconnect":
            print(f"[sound] {phone} ended because of {type(e).__name__}", flush=True)
    finally:
        listener.leave()
        reader.cancel()
        with contextlib.suppress(BaseException):
            await reader

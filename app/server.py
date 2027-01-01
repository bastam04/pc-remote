"""PC Remote server.

Serves the phone page and turns WebSocket messages into keyboard, mouse,
clipboard and power actions on a Windows PC. See README.md for the security notes.
"""
import asyncio
import base64
import ctypes
import hashlib
import json
import math
import os
import sys
import subprocess
import hmac
import ipaddress
import re
import socket
import time
from urllib.parse import urlparse

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, Response
from pynput.keyboard import Controller, Key, KeyCode
from pynput.mouse import Controller as MouseController, Button
import pyperclip

# FastAPI publishes API docs to everyone by default, so turn them off.
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
kb = Controller()
mouse = MouseController()
MOUSE_BUTTONS = {"left": Button.left, "right": Button.right, "middle": Button.middle}

from paths import DATA, RES
import phones
import screen
import sound

PC_KEY = DATA / "token.txt"  # lets the window on this PC talk to the server. It is no use from anywhere else.

MAX_FAILS = 5            # wrong tries allowed per IP
LOCKOUT_SECONDS = 300    # lockout length after too many fails
WRONG_TOKEN, LOCKED = 4001, 4029  # WebSocket close codes that index.html understands
MAX_CLIP_CHARS = 100_000
MAX_EDIT = 5000  # most characters typed or deleted by one message from the text box

# ("token" or "pair", ip) -> [fail_count, locked_until]. They are counted apart, so a phone with
# an old token can still be paired again.
fails = {}
LOGGED_IN = {}  # every open socket -> its phone. A socket that is not in here is not listened to.
MAX_WAITING = 30  # connections from one address that have not sent their token yet
waiting = {}  # ip -> how many
SILENCE = 10  # seconds without a word from a phone before the keys it holds are let go
CONNECTED = {}  # socket -> Held, for phones that passed the token check. The tray icon counts these.

class Held:
    """Keys and mouse buttons a phone is holding down, so they can always be let go again."""

    def __init__(self, phone):
        self.phone, self.keys, self.buttons = phone, set(), set()
        self.heard = time.monotonic()

    def release(self):
        for release, items in ((mouse.release, self.buttons), (kb.release, self.keys)):
            while items:
                try:
                    release(items.pop())
                except Exception:
                    pass


SPECIAL = {
    "enter": Key.enter, "backspace": Key.backspace, "tab": Key.tab,
    "esc": Key.esc, "space": Key.space, "up": Key.up, "down": Key.down,
    "left": Key.left, "right": Key.right, "ctrl": Key.ctrl,
    "shift": Key.shift, "alt": Key.alt,
    "vol_up": Key.media_volume_up, "vol_down": Key.media_volume_down,
    "mute": Key.media_volume_mute,
    "cmd": Key.cmd, "delete": Key.delete, "num_lock": Key.num_lock,
    "media_play": Key.media_play_pause, "media_next": Key.media_next,
    "media_prev": Key.media_previous,
    "np_mul": KeyCode.from_vk(0x6A), "np_add": KeyCode.from_vk(0x6B),
    "np_sub": KeyCode.from_vk(0x6D), "np_dot": KeyCode.from_vk(0x6E),
    "np_div": KeyCode.from_vk(0x6F),
    **{f"np{i}": KeyCode.from_vk(0x60 + i) for i in range(10)},
    **{f"f{i}": getattr(Key, f"f{i}") for i in range(1, 13)},
}


TEXT_KEYS = {"\n": Key.enter, "\r": Key.enter, "\t": Key.tab}

# ---- Force close the focused app (Windows only) ----
# Safety rules: it only ever targets the app that has focus, it shows the phone what it is about
# to close and waits for a confirmation, it refuses system programs and this server itself, and it
# cannot touch admin programs because the server runs as a normal user (Windows says no).
PROCESS_TERMINATE = 0x0001
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
NEVER_CLOSE = {"explorer.exe", "dwm.exe", "winlogon.exe", "csrss.exe", "lsass.exe", "services.exe",
               "svchost.exe", "smss.exe", "wininit.exe", "fontdrvhost.exe",
               "applicationframehost.exe"}  # the last one hosts every Store app at once

if sys.platform == "win32":
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.IsHungAppWindow.argtypes = [wintypes.HWND]
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


def foreground_app():
    """Describe the app that has focus and whether it is allowed to be force closed."""
    if sys.platform != "win32":
        return None
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    pid = pid.value
    title = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(hwnd, title, 256)

    name = "unknown"
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if h:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            name = os.path.basename(buf.value)
        kernel32.CloseHandle(h)

    allowed, reason = True, ""
    if pid == os.getpid() or name.lower() in NEVER_CLOSE:
        allowed, reason = False, "That is a system program or PC Remote itself, so it is protected."
    else:
        t = kernel32.OpenProcess(PROCESS_TERMINATE, False, pid)
        if t:
            kernel32.CloseHandle(t)
        else:
            allowed, reason = False, "That app runs as administrator, so PC Remote is not allowed to close it. Use the PC directly."
    return {"pid": pid, "name": name, "title": title.value,
            "hung": bool(user32.IsHungAppWindow(hwnd)), "allowed": allowed, "reason": reason}


def force_close(pid):
    """Close the focused app, but only if it is still the one the user confirmed."""
    app = foreground_app()
    if not app or app["pid"] != pid:
        return False, "The focused window changed, so nothing was closed. Try again."
    if not app["allowed"]:
        return False, app["reason"]
    h = kernel32.OpenProcess(PROCESS_TERMINATE, False, pid)
    if not h:
        return False, "Windows would not let PC Remote close that app."
    ok = bool(kernel32.TerminateProcess(h, 1))
    kernel32.CloseHandle(h)
    print(f"[force close] {app['name']} pid={pid} ok={ok}", flush=True)
    return ok, ("Closed " + app["name"] + ".") if ok else "Could not close it."


# Fixed commands only; the phone can pick an action name but never send a command.
POWER = {
    "shutdown": ["shutdown", "/s", "/t", "3"],
    "restart": ["shutdown", "/r", "/t", "3"],
    "sleep": ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"],
}


def resolve(k):
    """Return a pynput key, or None if the key name isn't allowed."""
    if not isinstance(k, str):
        return None
    if k in SPECIAL:
        return SPECIAL[k]
    if len(k) == 1:
        return k
    return None


def key_units(ch):
    """What to press for one character of text. Windows takes emoji as two halves (UTF-16)."""
    if ch in TEXT_KEYS:
        return [TEXT_KEYS[ch]]
    if ord(ch) > 0xFFFF:
        n = ord(ch) - 0x10000
        return [chr(0xD800 + (n >> 10)), chr(0xDC00 + (n & 0x3FF))]
    return [ch]


outsiders = [0.0, 0]  # when this minute of messages began, and how many there were


def note(text):
    """Log what a stranger did. At most 30 lines a minute, so nobody can push the older lines out of the log."""
    now = time.monotonic()
    if now - outsiders[0] > 60:
        outsiders[:] = [now, 0]
    outsiders[1] += 1
    if outsiders[1] <= 30:
        print(text + (" (more of these are left out for a minute)" if outsiders[1] == 30 else ""), flush=True)


def is_locked(who):
    rec = fails.get(who)
    return bool(rec and rec[1] > time.monotonic())  # not the clock on the wall, which can be changed


def record_fail(who):
    rec = fails.setdefault(who, [0, 0.0])
    rec[0] += 1
    if rec[0] >= MAX_FAILS:
        rec[1] = time.monotonic() + LOCKOUT_SECONDS
        rec[0] = 0


def allowed_names():
    """Host names that may be used to reach this server, besides plain IP addresses."""
    pc = socket.gethostname().lower()
    names = {"localhost", pc, pc + ".local"}
    extra = DATA / "allowed_hosts.txt"  # optional, one name per line
    if extra.exists():
        for line in extra.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip().lower()
            if line and not line.startswith("#"):
                names.add(line)
    return names


def split_host(host):
    """The name or address part of a Host header, without the port."""
    try:
        return urlparse("//" + host).hostname or ""
    except ValueError:
        return ""


def host_ok(host):
    """Block DNS rebinding: a website can point its own name at this PC, but the browser
    still sends that name in the Host header. An IP address can't be rebound, so it is fine."""
    name = split_host(host)
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return name in allowed_names()


def origin_ok(sock):
    if not host_ok(sock.headers.get("host", "")):
        return False
    origin = sock.headers.get("origin")
    if not origin:
        return True  # browsers always send one; the token still protects the rest
    try:
        return urlparse(origin).netloc == sock.headers.get("host", "")
    except ValueError:  # not an address at all
        return False


async def clip_try(sock, fn, *args):
    """Run a clipboard call, retrying briefly if another app has the clipboard locked."""
    for _ in range(5):
        if sock not in LOGGED_IN:
            break
        try:
            return True, await asyncio.to_thread(fn, *args)
        except Exception:
            await asyncio.sleep(0.1)
    return False, None


async def login(sock):
    """The same checks for every WebSocket. Returns the phone, or None after closing."""
    ip = sock.client.host if sock.client else "unknown"
    if waiting.get(ip, 0) >= MAX_WAITING:
        await sock.close(code=1008)
        return None
    waiting[ip] = waiting.get(ip, 0) + 1
    try:
        return await check_token(sock)
    finally:
        waiting[ip] -= 1
        if not waiting[ip]:
            del waiting[ip]


async def check_token(sock):
    ip = sock.client.host if sock.client else "unknown"

    if not origin_ok(sock):
        origin, host = (ascii(sock.headers.get(h))[:80] for h in ("origin", "host"))
        note(f"[rejected] ip={ip} origin={origin} host={host}")
        await sock.close(code=1008)
        return None

    await sock.accept()  # the phone only sees a close code after this
    if is_locked(("token", ip)):
        note(f"[rejected] ip={ip} locked out")
        await sock.close(code=LOCKED)
        return None

    # Must send the token within 5 seconds
    try:
        supplied = await asyncio.wait_for(sock.receive_text(), timeout=5)
    except Exception:
        await sock.close(code=1008)
        return None

    # Check again: this IP may have been locked out while we waited for the token.
    if is_locked(("token", ip)):
        await sock.close(code=LOCKED)
        return None

    phone = phones.find(supplied)
    if phone is None:
        record_fail(("token", ip))
        note(f"[wrong token] ip={ip} fails={fails[("token", ip)][0]}")
        await asyncio.sleep(1)
        await sock.close(code=WRONG_TOKEN)
        return None

    fails.pop(("token", ip), None)
    LOGGED_IN[sock] = phone  # there is no await since the check, so a phone can't be removed in between
    phones.used(phone)
    return phone


async def watch_silence(sock, held):
    """A phone that drops off the Wi-Fi can't say that a key was let go, so notice the silence."""
    while True:
        await asyncio.sleep(2)
        if (held.keys or held.buttons) and time.monotonic() - held.heard > SILENCE:
            held.release()
            await sock.send_json({"type": "released"})


@app.websocket("/screen")
async def screen_socket(sock: WebSocket):
    """The PC screen. It has its own socket and does not count as a connected phone."""
    phone = await login(sock)
    if phone is not None:
        try:
            await screen.view(sock, phone["name"], lambda: sock in LOGGED_IN)
        finally:
            LOGGED_IN.pop(sock, None)


@app.websocket("/sound")
async def sound_socket(sock: WebSocket):
    """The PC's sound, for a phone that shows the screen."""
    phone = await login(sock)
    if phone is not None:
        try:
            await sound.hear(sock, phone["name"], lambda: sock in LOGGED_IN)
        finally:
            LOGGED_IN.pop(sock, None)


@app.websocket("/ws")
async def ws(sock: WebSocket):
    phone = await login(sock)
    if phone is None:
        return
    ip = sock.client.host if sock.client else "unknown"
    print(f"[connected] {phone['name']} ip={ip}", flush=True)
    # A phone that drops off the Wi-Fi can reconnect before its old connection is noticed as dead.
    # Let go of what it was holding, or a stuck Ctrl would turn the next letter into a shortcut.
    for other in list(CONNECTED.values()):
        if other.phone is phone:
            other.release()
    held = CONNECTED[sock] = Held(phone)
    silence = asyncio.ensure_future(watch_silence(sock, held))

    try:
        await sock.send_json({"type": "ok"})
        while True:
            try:
                text = await sock.receive_text()
                if sock not in LOGGED_IN:  # removed on the PC while this message was on its way
                    break
                held.heard = time.monotonic()
                m = json.loads(text)
            except (ValueError, KeyError, RecursionError):  # not JSON, or not text
                continue
            if not isinstance(m, dict):
                continue
            t = m.get("type")

            if t == "ping":
                await sock.send_json({"type": "ack"})

            elif t in ("tap", "down", "up"):
                key = resolve(m.get("key"))
                if key is None:
                    continue
                if t == "tap":
                    kb.tap(key)
                    # A quick reply stops TCP from holding back the next small message
                    # (Nagle plus delayed ACK), which makes fast typing arrive in bursts.
                    await sock.send_json({"type": "ack"})
                elif t == "down":
                    kb.press(key)
                    held.keys.add(key)
                else:
                    kb.release(key)
                    held.keys.discard(key)

            elif t == "mouse_move":
                dx, dy = m.get("dx"), m.get("dy")
                if all(isinstance(v, (int, float)) and math.isfinite(v) for v in (dx, dy)):
                    mouse.move(int(max(-1000, min(1000, dx))), int(max(-1000, min(1000, dy))))

            elif t == "mouse_to":  # a tap on the picture, so only while the screen is shared
                if screen.is_on():
                    screen.move_to(m.get("x"), m.get("y"), m.get("monitor"))

            elif t == "mouse_scroll":
                dy = m.get("dy")
                if isinstance(dy, (int, float)) and math.isfinite(dy):
                    mouse.scroll(0, max(-20, min(20, dy)))  # parts of a wheel step are fine

            elif t in ("mouse_click", "mouse_down", "mouse_up"):
                btn = MOUSE_BUTTONS.get(m.get("button"))
                if btn is None:
                    continue
                if t == "mouse_click":
                    mouse.click(btn)
                elif t == "mouse_down":
                    mouse.press(btn)
                    held.buttons.add(btn)
                else:
                    mouse.release(btn)
                    held.buttons.discard(btn)

            elif t == "edit":
                back, text = m.get("back", 0), m.get("text", "")
                if (isinstance(back, int) and not isinstance(back, bool) and 0 <= back <= MAX_EDIT
                        and isinstance(text, str) and len(text) <= MAX_EDIT):
                    for i in range(back):
                        kb.tap(Key.backspace)
                        if i % 50 == 49:
                            await asyncio.sleep(0)  # let other phones have a turn
                            if sock not in LOGGED_IN:
                                break
                    for i, ch in enumerate(text if sock in LOGGED_IN else ""):
                        try:
                            for unit in key_units(ch):
                                kb.tap(unit)
                        except Exception:
                            pass  # a character this keyboard layout can't type
                        if i % 50 == 49:
                            await asyncio.sleep(0)
                            if sock not in LOGGED_IN:
                                break
                    await sock.send_json({"type": "ack"})

            elif t == "fg_info":
                await sock.send_json({"type": "fg_info", "app": foreground_app()})

            elif t == "fg_kill":
                pid = m.get("pid")
                if isinstance(pid, int) and not isinstance(pid, bool):
                    print(f"[force close requested] ip={ip} pid={pid}", flush=True)
                    ok, msg = force_close(pid)
                    await sock.send_json({"type": "fg_result", "ok": ok, "message": msg})

            elif t == "power":
                cmd = POWER.get(m.get("action"))
                if cmd:
                    print(f"[power] {m.get('action')} requested from {ip}", flush=True)
                    try:
                        subprocess.Popen(cmd, creationflags=0x08000000)  # no console window
                    except Exception as e:
                        print(f"[power] failed: {e}", flush=True)

            elif t == "clip_set":
                text = m.get("text")
                if isinstance(text, str) and len(text) <= MAX_CLIP_CHARS:
                    ok, _ = await clip_try(sock, pyperclip.copy, text)
                    await sock.send_json({"type": "clip_sent" if ok else "clip_error", "n": len(text)})
                else:
                    await sock.send_json({"type": "clip_error"})

            elif t == "clip_get":
                ok, text = await clip_try(sock, pyperclip.paste)
                if ok:
                    await sock.send_json({"type": "clip", "text": (text or "")[:MAX_CLIP_CHARS]})
                else:
                    await sock.send_json({"type": "clip_error"})

    except WebSocketDisconnect:
        pass
    except Exception as e:
        print(f"[error] {phone['name']}: {type(e).__name__}", flush=True)
    finally:
        silence.cancel()
        CONNECTED.pop(sock, None)
        LOGGED_IN.pop(sock, None)
        held.release()
        phones.used(phone)
        print(f"[disconnected] {phone['name']}", flush=True)


# One-time pairing: pair.py writes a 6 digit code to pair.json (valid for 15 minutes).
# The phone trades that code for a token of its own, so nobody has to copy one by hand.
PAIR_FILE = DATA / "pair.json"
MAX_PAIR_TRIES = 5  # wrong guesses allowed per code, counted across every IP
pair_tries = {"id": None, "wrong": 0, "done": 0, "name": ""}  # done and name are for the window and the tray icon


def delete_pair_file():
    try:
        PAIR_FILE.unlink(missing_ok=True)
    except OSError:  # another program has it open
        pass


async def small_body(request, limit=1000):
    """Read a request body, but give up when it is too big, so nobody can fill the memory."""
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > limit:
            raise ValueError("too big")
    return body


@app.post("/pair")
async def pair(request: Request):
    ip = request.client.host if request.client else "unknown"
    nocache = {"Cache-Control": "no-store"}
    if not origin_ok(request):
        return JSONResponse({"ok": False}, status_code=403, headers=nocache)
    if is_locked(("pair", ip)):
        return JSONResponse({"ok": False}, status_code=429, headers=nocache)
    if not PAIR_FILE.exists():  # nobody is pairing, so don't even read what was sent
        return JSONResponse({"ok": False}, status_code=403, headers=nocache)
    try:
        sent = json.loads(await small_body(request))
        code, old = str(sent["code"]), sent.get("old")
        data = json.loads(PAIR_FILE.read_text())
    except Exception:
        return JSONResponse({"ok": False}, status_code=403, headers=nocache)
    # Check again: this IP may have been locked out while we waited for the body.
    # From here to the end of the check there is no await, so no other request can
    # run in between and every guess is counted before the next one is looked at.
    if is_locked(("pair", ip)):
        return JSONResponse({"ok": False}, status_code=429, headers=nocache)
    if time.time() > data.get("expires", 0):
        delete_pair_file()
        return JSONResponse({"ok": False}, status_code=403, headers=nocache)
    code_id = (data.get("code"), data.get("expires"))
    if pair_tries["id"] != code_id:  # pair.py made a new code, so start counting again
        pair_tries.update(id=code_id, wrong=0)
    if pair_tries["wrong"] >= MAX_PAIR_TRIES:  # in case the file could not be deleted
        return JSONResponse({"ok": False}, status_code=403, headers=nocache)
    if not re.fullmatch("[0-9]{6}", code) or not hmac.compare_digest(code.encode(), str(data.get("code", "")).encode()):
        record_fail(("pair", ip))
        pair_tries["wrong"] += 1
        note(f"[wrong pairing code] ip={ip} wrong={pair_tries['wrong']}")
        if pair_tries["wrong"] >= MAX_PAIR_TRIES:
            delete_pair_file()
            print("[pairing code cancelled] too many wrong guesses", flush=True)
        await asyncio.sleep(1)
        return JSONResponse({"ok": False}, status_code=403, headers=nocache)
    delete_pair_file()  # single use
    pair_tries["wrong"] = MAX_PAIR_TRIES  # also if the file could not be deleted
    fails.pop(("pair", ip), None)
    fails.pop(("token", ip), None)
    try:
        phone, token = phones.add(request.headers.get("user-agent", ""))
        before = phones.find(old) if isinstance(old, str) and old else None
        if before:  # the same phone pairs again, so its old token must not stay behind
            forget(before["id"])
    except OSError as e:
        print(f"[pairing failed] the list of phones can't be saved: {e}", flush=True)
        return JSONResponse({"ok": False}, status_code=500, headers=nocache)
    pair_tries["name"] = phone["name"]
    pair_tries["done"] += 1
    print(f"[paired] {phone['name']} ip={ip}", flush=True)
    return JSONResponse({"ok": True, "token": token}, headers=nocache)


@app.get("/ping")
def ping():
    """The setup page calls this to find out if the phone trusts this PC yet."""
    return Response(status_code=204, headers={"Cache-Control": "no-store", "Cross-Origin-Resource-Policy": "cross-origin"})


@app.get("/status")
def status(request: Request):
    """For the launcher window, so only this PC may ask."""
    if not origin_ok(request) or request.client.host != "127.0.0.1":
        return Response(status_code=404)
    return {"phones": len(CONNECTED), "pairing": PAIR_FILE.exists(), "paired": pair_tries["done"]}


def from_this_pc(request):
    """True for the PC Remote window. Another Windows user on this PC can't read the key."""
    try:
        key = PC_KEY.read_text().strip()
    except (OSError, ValueError):
        return False
    sent = request.headers.get("x-token", "")
    return len(key) >= 16 and request.client.host == "127.0.0.1" and origin_ok(request) and hmac.compare_digest(sent.encode(), key.encode())


@app.post("/quit")
def quit_app(request: Request):
    if not from_this_pc(request):
        return Response(status_code=404)
    app.state.stop()
    return Response(status_code=204)


goodbyes = set()  # asyncio only keeps a weak hold on its tasks


def forget(phone_id):
    """Cut a phone off. Nothing it sent is used after this line. False if the list could not be saved."""
    saved = True
    try:
        phones.remove(phone_id)
    except OSError as e:
        saved = False
        print(f"[phones] the list can't be saved: {e}", flush=True)
    socks = [s for s, p in LOGGED_IN.items() if p["id"] == phone_id]
    for sock in socks:
        LOGGED_IN.pop(sock)
        held = CONNECTED.pop(sock, None)
        if held:
            held.release()
        task = asyncio.ensure_future(say_goodbye(sock))  # a phone that stopped reading must not hold this up
        goodbyes.add(task)
        task.add_done_callback(goodbyes.discard)
    print(f"[removed] a phone, {len(socks)} connections closed", flush=True)
    return saved


async def say_goodbye(sock):
    try:
        await asyncio.wait_for(sock.close(code=WRONG_TOKEN), 5)
    except Exception:
        pass  # already gone


@app.get("/phones")
async def list_phones(request: Request):
    if not from_this_pc(request):
        return Response(status_code=404)
    here = {p["id"] for p in LOGGED_IN.values()}
    return [{"id": p["id"], "name": p["name"], "used": p["used"], "connected": p["id"] in here} for p in phones.everyone]


@app.post("/phones/remove")
async def remove_phone(request: Request):
    """Its token stops working at once, and its open connections are closed."""
    if not from_this_pc(request):
        return Response(status_code=404)
    return Response(status_code=204 if forget(request.headers.get("x-phone", "")) else 500)


PARTS = {"screen.js": "text/javascript", "themes.js": "text/javascript", "effects.js": "text/javascript", "glass.js": "text/javascript", "icon.png": "image/png", "theme-details.css": "text/css", "wide.css": "text/css"}
# Read once, at the start. The .exe unpacks these to the temp folder, and a cleanup there must not break the page.
PAGES = {name: (RES / name).read_bytes() for name in ("index.html", "setup.html", *PARTS) if (RES / name).exists()}


@app.get("/{name}")
def part(name: str):
    """The files index.html loads. Only these names exist."""
    if name not in PARTS or name not in PAGES:
        return Response(status_code=404)
    return Response(PAGES[name], media_type=PARTS[name], headers={"Cache-Control": "no-store"})


@app.get("/")
def index():
    return Response(PAGES["index.html"], media_type="text/html", headers={"Cache-Control": "no-store"})


# ---- what the browser may do with our pages ----
def inline_scripts(page):
    """The fingerprint of each script inside a page. The browser refuses to run any other one."""
    text = PAGES[page].decode().replace("\r\n", "\n")  # browsers count a line break as one character
    return " ".join(f"'sha256-{base64.b64encode(hashlib.sha256(code.encode()).digest()).decode()}'"
                    for code in re.findall(r"<script>(.*?)</script>", text, re.S))


class SafePages:
    """Adds the security headers to every answer, and answers only to this PC's own names."""

    def __init__(self, app, page, connect):
        self.app, self.connect = app, connect
        self.policy = ("default-src 'none'; script-src 'self' " + inline_scripts(page) + "; style-src 'self' 'unsafe-inline'; "
                       "img-src 'self' data: blob:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; connect-src 'self' ")

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        host = next((v.decode("latin-1") for k, v in scope["headers"] if k == b"host"), "")
        if not host_ok(host) or not re.fullmatch(r"[A-Za-z0-9.:\[\]_-]+", host):
            await Response(status_code=403)(scope, receive, send)
            return
        connect = self.connect.format(ws="wss" if scope["scheme"] == "https" else "ws", host=host)

        async def send_more(message):
            if message["type"] == "http.response.start":
                headers = message["headers"] = list(message.get("headers", []))
                there = {k.lower() for k, _ in headers}
                for name, value in (("Content-Security-Policy", self.policy + connect), ("X-Content-Type-Options", "nosniff"),
                                    ("Referrer-Policy", "no-referrer"), ("X-Frame-Options", "DENY"),
                                    ("Cross-Origin-Opener-Policy", "same-origin"), ("Cross-Origin-Resource-Policy", "same-origin"),
                                    ("Permissions-Policy", "camera=(), microphone=(), geolocation=()")):
                    if name.lower().encode() not in there:
                        headers.append((name.lower().encode(), value.encode("latin-1")))
            await send(message)
        await self.app(scope, receive, send_more)


if "index.html" in PAGES:  # the tests load this file alone
    app.add_middleware(SafePages, page="index.html", connect="{ws}://{host}")

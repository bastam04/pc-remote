"""Shows the PC screen on the phone.

Off until someone turns it on at the PC (the launcher window or the tray menu). While a phone is
watching, a small sign stays on top with a Stop button. Pictures are taken with GDI (see hdr.py for
HDR monitors), sent as JPEG over their own WebSocket, and never saved.
"""
import asyncio
import contextlib
import ctypes
import io
import json
import math
import sys
import threading
import time
from ctypes import wintypes

from PIL import Image

import hdr
from paths import DATA

SWITCH = DATA / "screen-on"  # the file is the switch. Only the PC writes it.
PLACE = DATA / "sign-place"  # where someone dragged the sign to
# (longest side of the picture, JPEG quality), from a slow connection to a fast one
LEVELS = [(640, 40), (800, 45), (1024, 50), (1280, 55), (1280, 70), (1600, 72), (1920, 75)]
START_LEVEL = 3
MAX_WAITING = 2      # pictures sent that the phone has not answered yet
ACK_TIMEOUT = 10     # seconds without an answer before the connection counts as dead
FRAME_TIME = 1 / 30  # never more pictures per second than this
STILL_TIME = 1 / 8   # and only this often while nothing moves
MAX_MESSAGE = 200    # the phone only sends tiny messages


stopped = None  # the time stamp of a switch file that Stop could not delete


def is_on():
    try:
        return SWITCH.stat().st_mtime_ns != stopped
    except OSError:
        return False


def set_on(on):
    if on:
        DATA.mkdir(parents=True, exist_ok=True)
        SWITCH.touch()
    else:
        SWITCH.unlink(missing_ok=True)


# ---- Windows ----
if sys.platform == "win32":
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    LRESULT = ctypes.c_ssize_t
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    MONITORPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HANDLE, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD),
                    ("szDevice", wintypes.WCHAR * 32)]

    class CURSORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD), ("hCursor", wintypes.HANDLE), ("pt", wintypes.POINT)]

    class ICONINFO(ctypes.Structure):
        _fields_ = [("fIcon", wintypes.BOOL), ("xHotspot", wintypes.DWORD), ("yHotspot", wintypes.DWORD),
                    ("hbmMask", wintypes.HANDLE), ("hbmColor", wintypes.HANDLE)]

    class BITMAP(ctypes.Structure):
        _fields_ = [("bmType", wintypes.LONG), ("bmWidth", wintypes.LONG), ("bmHeight", wintypes.LONG),
                    ("bmWidthBytes", wintypes.LONG), ("bmPlanes", wintypes.WORD), ("bmBitsPixel", wintypes.WORD),
                    ("bmBits", ctypes.c_void_p)]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                    ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
                    ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]

    class PAINTSTRUCT(ctypes.Structure):
        _fields_ = [("hdc", wintypes.HDC), ("fErase", wintypes.BOOL), ("rcPaint", wintypes.RECT),
                    ("fRestore", wintypes.BOOL), ("fIncUpdate", wintypes.BOOL), ("rgbReserved", ctypes.c_byte * 32)]

    class WNDCLASS(ctypes.Structure):
        _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                    ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HANDLE),
                    ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HANDLE),
                    ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]

    def declare(dll, name, result, *args):
        f = getattr(dll, name)
        f.restype, f.argtypes = result, args

    H, B, I, U, P = wintypes.HANDLE, wintypes.BOOL, ctypes.c_int, wintypes.UINT, ctypes.c_void_p
    declare(user32, "SetThreadDpiAwarenessContext", H, H)
    declare(user32, "EnumDisplayMonitors", B, H, P, MONITORPROC, wintypes.LPARAM)
    declare(user32, "GetMonitorInfoW", B, H, P)
    declare(user32, "MonitorFromPoint", H, wintypes.POINT, wintypes.DWORD)
    declare(user32, "OpenInputDesktop", H, wintypes.DWORD, B, wintypes.DWORD)
    declare(user32, "CloseDesktop", B, H)
    declare(user32, "GetDC", H, H)
    declare(user32, "ReleaseDC", I, H, H)
    declare(user32, "GetCursorInfo", B, P)
    declare(user32, "GetIconInfo", B, H, P)
    declare(user32, "DrawIconEx", B, H, I, I, H, I, I, U, H, U)
    declare(user32, "SetCursorPos", B, I, I)
    declare(user32, "RegisterClassW", wintypes.ATOM, P)
    declare(user32, "CreateWindowExW", H, wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, I, I, I, I, H, H, H, P)
    declare(user32, "DefWindowProcW", LRESULT, H, U, wintypes.WPARAM, wintypes.LPARAM)
    declare(user32, "DestroyWindow", B, H)
    declare(user32, "ShowWindow", B, H, I)
    declare(user32, "IsWindowVisible", B, H)
    declare(user32, "MonitorFromWindow", H, H, wintypes.DWORD)
    declare(user32, "SetWindowPos", B, H, H, I, I, I, I, U)
    declare(user32, "GetMessageW", B, P, H, U, U)
    declare(user32, "DispatchMessageW", LRESULT, P)
    declare(user32, "PostMessageW", B, H, U, wintypes.WPARAM, wintypes.LPARAM)
    declare(user32, "PostQuitMessage", None, I)
    declare(user32, "SetTimer", H, H, H, U, P)
    declare(user32, "SetCapture", H, H)
    declare(user32, "ReleaseCapture", B)
    declare(user32, "GetWindowRect", B, H, P)
    declare(user32, "SetCursor", H, H)
    declare(user32, "BeginPaint", H, H, P)
    declare(user32, "EndPaint", B, H, P)
    declare(user32, "InvalidateRect", B, H, P, B)
    declare(user32, "DrawTextW", I, H, wintypes.LPCWSTR, I, P, U)
    declare(user32, "FillRect", I, H, P, H)
    declare(user32, "LoadCursorW", H, H, H)
    declare(user32, "GetDpiForSystem", U)
    declare(user32, "SystemParametersInfoW", B, U, U, P, U)
    declare(gdi32, "CreateCompatibleDC", H, H)
    declare(gdi32, "DeleteDC", B, H)
    declare(gdi32, "CreateDIBSection", H, H, P, U, P, H, wintypes.DWORD)
    declare(gdi32, "SelectObject", H, H, H)
    declare(gdi32, "DeleteObject", B, H)
    declare(gdi32, "GetObjectW", I, H, I, P)
    declare(gdi32, "SetStretchBltMode", I, H, I)
    declare(gdi32, "SetBrushOrgEx", B, H, I, I, P)
    declare(gdi32, "StretchBlt", B, H, I, I, I, I, H, I, I, I, I, wintypes.DWORD)
    declare(gdi32, "BitBlt", B, H, I, I, I, I, H, I, I, wintypes.DWORD)
    declare(gdi32, "GdiFlush", B)
    declare(gdi32, "CreateSolidBrush", H, wintypes.DWORD)
    declare(gdi32, "CreatePen", H, I, I, wintypes.DWORD)
    declare(gdi32, "RoundRect", B, H, I, I, I, I, I, I)
    declare(gdi32, "CreateFontW", H, I, I, I, I, I, *[wintypes.DWORD] * 8, wintypes.LPCWSTR)
    declare(gdi32, "SetBkMode", I, H, I)
    declare(gdi32, "SetTextColor", wintypes.DWORD, H, wintypes.DWORD)
    declare(kernel32, "GetModuleHandleW", H, wintypes.LPCWSTR)


@contextlib.contextmanager
def real_pixels():
    """While inside, this thread sees real pixels, not the ones Windows scales for old programs."""
    before = user32.SetThreadDpiAwarenessContext(-4)  # per monitor aware
    try:
        yield
    finally:
        if before:
            user32.SetThreadDpiAwarenessContext(before)


def picture_size(width, height, longest):
    """The size of the sent picture. Never bigger than the monitor."""
    k = min(1, longest / max(width, height))
    return max(1, round(width * k)), max(1, round(height * k))


class Screen:
    """The real monitors. Tests replace this with a fake one."""

    def monitors(self):
        """(left, top, width, height) of each monitor, the main one first."""
        found = []

        def one(handle, dc, rect, data):
            info = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
            if user32.GetMonitorInfoW(handle, ctypes.byref(info)):
                r = info.rcMonitor
                found.append((not info.dwFlags & 1, r.left, r.top, r.right - r.left, r.bottom - r.top))
            return True

        with real_pixels():
            user32.EnumDisplayMonitors(None, None, MONITORPROC(one), 0)
        return [m[1:] for m in sorted(found)]

    def name_of(self, left, top):
        """The name Windows has for the monitor with this corner."""
        info = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
        user32.GetMonitorInfoW(user32.MonitorFromPoint(wintypes.POINT(left, top), 2), ctypes.byref(info))
        return info.szDevice

    def locked(self):
        """True on the lock screen and UAC prompts, which Windows keeps for itself."""
        desk = user32.OpenInputDesktop(0, False, 1)
        if desk:
            user32.CloseDesktop(desk)
        return not desk

    def grab(self, monitor, longest):
        """One picture with the mouse pointer: (BGRX bytes, width, height). Raises OSError when Windows says no."""
        left, top, mw, mh = monitor
        w, h = picture_size(mw, mh, longest)
        with real_pixels():
            if self.locked():
                raise OSError("the desktop is locked")
            bright = hdr.grab(self.name_of(left, top), (mw, mh), (w, h))
            screen = memory = bitmap = old = None
            try:
                screen = user32.GetDC(None)
                memory = gdi32.CreateCompatibleDC(screen)
                header = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32)  # minus: top row first
                bits = ctypes.c_void_p()
                bitmap = gdi32.CreateDIBSection(screen, ctypes.byref(header), 0, ctypes.byref(bits), None, 0)
                if not (screen and memory and bitmap):
                    raise OSError("no memory for the picture")
                old = gdi32.SelectObject(memory, bitmap)
                if bright:
                    ctypes.memmove(bits, bright, w * h * 4)
                    ok = True
                elif (w, h) == (mw, mh):
                    ok = gdi32.BitBlt(memory, 0, 0, w, h, screen, left, top, 0x00CC0020)
                else:
                    gdi32.SetStretchBltMode(memory, 4)  # HALFTONE, so small text stays readable
                    gdi32.SetBrushOrgEx(memory, 0, 0, None)
                    ok = gdi32.StretchBlt(memory, 0, 0, w, h, screen, left, top, mw, mh, 0x00CC0020)
                if not ok:
                    raise OSError("the screen can't be read")
                draw_pointer(memory, left, top, w / mw, h / mh, max(w, h))
                gdi32.GdiFlush()
                return ctypes.string_at(bits, w * h * 4), w, h
            finally:
                if old:
                    gdi32.SelectObject(memory, old)
                if bitmap:
                    gdi32.DeleteObject(bitmap)
                if memory:
                    gdi32.DeleteDC(memory)
                if screen:
                    user32.ReleaseDC(None, screen)


def draw_pointer(dc, left, top, kx, ky, longest):
    """Put the mouse pointer into the picture, with its tip where it really is."""
    # Windows takes the pointer away while someone uses touch or a pen (2). The phone still needs to see where it is.
    # Without any flag a program hid it, like a video or a game, and then it stays hidden here too.
    cursor = CURSORINFO(cbSize=ctypes.sizeof(CURSORINFO))
    if not user32.GetCursorInfo(ctypes.byref(cursor)) or not cursor.flags & 3:
        return
    shape = cursor.hCursor or user32.LoadCursorW(None, 32512)  # the normal arrow
    icon = ICONINFO()
    if not user32.GetIconInfo(shape, ctypes.byref(icon)):
        return
    try:
        size = BITMAP()
        gdi32.GetObjectW(icon.hbmColor or icon.hbmMask, ctypes.sizeof(size), ctypes.byref(size))
        width, height = size.bmWidth, size.bmHeight if icon.hbmColor else size.bmHeight // 2
        # Bigger than on the PC, or it would only be a dot on a small phone
        k = max(kx, longest / 960)
        x = round((cursor.pt.x - left) * kx - icon.xHotspot * k)
        y = round((cursor.pt.y - top) * ky - icon.yHotspot * k)
        user32.DrawIconEx(dc, x, y, shape, max(1, round(width * k)), max(1, round(height * k)), 0, None, 3)
    finally:  # GetIconInfo makes copies of the two bitmaps, which are ours to delete
        for bitmap in (icon.hbmMask, icon.hbmColor):
            if bitmap:
                gdi32.DeleteObject(bitmap)


SOURCE = Screen()


def move_to(x, y, monitor):
    """Put the pointer at x, y (0 to 1) of a monitor. Anything strange is ignored."""
    for v in (x, y):
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not 0 <= v <= 1 or not math.isfinite(v):
            return False
    if not isinstance(monitor, int) or isinstance(monitor, bool):
        return False
    screens = SOURCE.monitors()
    if not 0 <= monitor < len(screens):
        return False
    left, top, width, height = screens[monitor]
    px, py = left + min(int(x * width), width - 1), top + min(int(y * height), height - 1)
    with real_pixels():
        # Twice, because Windows can miss by a little when the pointer crosses to a monitor with another scale
        user32.SetCursorPos(px, py)
        user32.SetCursorPos(px, py)
    return True


def encode(raw, width, height, quality):
    out = io.BytesIO()
    Image.frombuffer("RGB", (width, height), raw, "raw", "BGRX", 0, 1).save(out, "JPEG", quality=quality)
    return out.getvalue()


# ---- the sign on the PC ----
SIGN_TEXT, SIGN_SOUND = "Your phone can see this screen", "Your phone sees and hears this PC"
signs = {}  # window -> Sign


def read_place():
    try:
        x, y = (int(n) for n in PLACE.read_text("ascii").split())
    except (OSError, ValueError):
        return None
    return (x, y) if max(abs(x), abs(y)) < 100_000 else None


def save_place(x, y):
    with contextlib.suppress(OSError):
        PLACE.write_text(f"{x} {y}", "ascii")


def keep_inside(x, y, w, h, area):
    """Nobody can push a part of the sign off the screen."""
    return max(area.left, min(x, area.right - w)), max(area.top, min(y, area.bottom - h))


def window_message(hwnd, msg, wparam, lparam):
    sign = signs.get(hwnd)
    try:
        if sign and msg == 0x000F:  # WM_PAINT
            sign.paint()
            return 0
        if msg == 0x0021:  # WM_MOUSEACTIVATE: a click must not take the keyboard away from the app in use
            return 3
        if sign and msg in (0x0201, 0x0200, 0x0202):  # left button down, mouse move, left button up
            x, y = ctypes.c_short(lparam & 0xFFFF).value, ctypes.c_short(lparam >> 16 & 0xFFFF).value
            if msg == 0x0201:
                sign.press(x, y)
            elif msg == 0x0202:
                sign.release(x, y)
            else:
                sign.move(x, y, wparam & 1)
            return 0
        if sign and msg == 0x0215:  # WM_CAPTURECHANGED: the drag is over, also when Windows ends it
            sign.drop()
            return 0
        if sign and msg in (0x0113, 0x007E):  # WM_TIMER, WM_DISPLAYCHANGE: stay on top and on the main monitor
            sign.place()
            return 0
        if msg == 0x0010:  # WM_CLOSE
            user32.DestroyWindow(hwnd)
            return 0
        if msg == 0x0002:  # WM_DESTROY
            signs.pop(hwnd, None)
            user32.PostQuitMessage(0)
            return 0
    except Exception as e:
        print(f"[screen] sign: {type(e).__name__}", flush=True)
    return user32.DefWindowProcW(hwnd, msg, wparam, lparam)


if sys.platform == "win32":
    window_proc = WNDPROC(window_message)  # kept here, because Windows holds on to it


class Sign:
    """A small window that is always on top. It has its own thread, and only that thread draws it."""

    def __init__(self, on_stop):
        self.on_stop, self.hwnd, self.thread = on_stop, None, None
        self.lost, self.cancelled = 0, False
        self.ready = threading.Event()
        self.spot = read_place()  # None: the usual corner
        self.held = None          # where the mouse took hold of the sign
        self.dragging = self.on_button = False

    def show(self):
        """True once the sign is on the screen."""
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()
        self.ready.wait(2)
        return self.alive()

    def alive(self):
        return bool(self.hwnd and self.lost < 3 and self.thread.is_alive() and user32.IsWindowVisible(self.hwnd))

    def hide(self):
        self.cancelled = True  # in case Windows is still busy making it
        if self.hwnd:
            user32.PostMessageW(self.hwnd, 0x0010, 0, 0)

    def stop(self):
        self.on_stop()
        user32.DestroyWindow(self.hwnd)

    def run(self):
        try:
            with real_pixels():
                self.make()
                self.ready.set()
                msg = wintypes.MSG()
                while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                    user32.DispatchMessageW(ctypes.byref(msg))
        except Exception as e:
            print(f"[screen] can't show the sign: {type(e).__name__}", flush=True)
        finally:
            self.hwnd = None
            self.ready.set()

    def make(self):
        instance = kernel32.GetModuleHandleW(None)
        cls = WNDCLASS(lpfnWndProc=window_proc, hInstance=instance, lpszClassName="PCRemoteScreenSign")
        user32.RegisterClassW(ctypes.byref(cls))  # fails harmlessly the second time
        self.k = user32.GetDpiForSystem() / 96
        px = lambda n: round(n * self.k)
        w, h = self.size = px(376), px(48)
        x, y = self.where()
        self.button = wintypes.RECT(w - px(78), px(8), w - px(8), h - px(8))
        # on top, not in the taskbar, never active
        hwnd = user32.CreateWindowExW(0x08000088, "PCRemoteScreenSign", SIGN_TEXT, 0x80000000,
                                      x, y, w, h, None, None, instance, None)
        if not hwnd:
            return
        signs[hwnd], self.hwnd = self, hwnd
        with contextlib.suppress(OSError, AttributeError):  # round corners on Windows 11
            ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), 33, ctypes.byref(ctypes.c_int(2)), 4)
        user32.ShowWindow(hwnd, 4)  # show without activating
        self.place()
        user32.SetTimer(hwnd, 1, 1000, None)
        if self.cancelled:
            user32.PostMessageW(hwnd, 0x0010, 0, 0)

    def corner(self):
        """Where the sign goes: bottom right on the main monitor, above the taskbar."""
        area = wintypes.RECT()
        user32.SystemParametersInfoW(0x30, 0, ctypes.byref(area), 0)
        return area.right - round(392 * self.k), area.bottom - round(64 * self.k)

    def where(self):
        """Where someone dragged it to, or the corner if that monitor is gone."""
        if self.spot:
            (x, y), (w, h) = self.spot, self.size
            area = self.work_area(x + w // 2, y + h // 2, 0)
            if area:
                return keep_inside(x, y, w, h, area)
        return self.corner()

    def work_area(self, x, y, otherwise):
        """The monitor at this point without its taskbar. otherwise: 0 for none, 2 for the nearest one."""
        monitor = user32.MonitorFromPoint(wintypes.POINT(x, y), otherwise)
        info = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
        return info.rcWork if monitor and user32.GetMonitorInfoW(monitor, ctypes.byref(info)) else None

    def over_button(self, x, y):
        r = self.button
        return r.left <= x < r.right and r.top <= y < r.bottom

    def press(self, x, y):
        self.on_button = self.over_button(x, y)
        if not self.on_button:
            self.held = x, y
            user32.SetCapture(self.hwnd)  # so a quick mouse doesn't lose the sign

    def move(self, x, y, down):
        # four arrows where the sign can be moved, the normal arrow on the button
        user32.SetCursor(user32.LoadCursorW(None, 32512 if self.over_button(x, y) and not self.held else 32646))
        if not self.held:
            return
        if not down:  # the button came up somewhere else
            user32.ReleaseCapture()
            return
        dx, dy = x - self.held[0], y - self.held[1]
        if not self.dragging and max(abs(dx), abs(dy)) < 4 * self.k:
            return  # only a click
        self.dragging = True
        now = wintypes.RECT()
        user32.GetWindowRect(self.hwnd, ctypes.byref(now))
        area = self.work_area(now.left + x, now.top + y, 2)
        if area:
            self.spot = keep_inside(now.left + dx, now.top + dy, *self.size, area)
            user32.SetWindowPos(self.hwnd, -1, *self.spot, 0, 0, 0x11)

    def release(self, x, y):
        if self.held:
            user32.ReleaseCapture()
        elif self.on_button and self.over_button(x, y):
            self.stop()
        self.on_button = False

    def drop(self):
        if self.dragging:
            save_place(*self.spot)
        self.held, self.dragging = None, False

    def place(self):
        x, y = self.where()
        user32.SetWindowPos(self.hwnd, -1, x, y, 0, 0, 0x11)
        # A sign that is on no monitor for a few seconds is a sign nobody can see
        self.lost = 0 if user32.MonitorFromWindow(self.hwnd, 0) else self.lost + 1

    def refresh(self):
        """Draw the words again. They change when a phone starts or stops listening."""
        if self.hwnd:
            user32.InvalidateRect(self.hwnd, None, False)

    def paint(self):
        px = lambda n: round(n * self.k)
        ps = PAINTSTRUCT()
        dc = user32.BeginPaint(self.hwnd, ctypes.byref(ps))
        rgb = lambda r, g, b: r | g << 8 | b << 16
        back, red = gdi32.CreateSolidBrush(rgb(28, 28, 30)), gdi32.CreateSolidBrush(rgb(196, 48, 43))
        pen = gdi32.CreatePen(0, 1, rgb(196, 48, 43))
        font = gdi32.CreateFontW(-px(15), 0, 0, 0, 600, 0, 0, 0, 1, 0, 0, 5, 0, "Segoe UI")
        all_of_it = wintypes.RECT(0, 0, px(376), px(48))
        user32.FillRect(dc, ctypes.byref(all_of_it), back)
        r = self.button
        old = [gdi32.SelectObject(dc, x) for x in (red, pen, font)]
        gdi32.RoundRect(dc, r.left, r.top, r.right, r.bottom, px(12), px(12))
        gdi32.SetBkMode(dc, 1)
        gdi32.SetTextColor(dc, rgb(255, 255, 255))
        words = wintypes.RECT(px(14), 0, r.left - px(6), px(48))
        user32.DrawTextW(dc, SIGN_SOUND if listeners else SIGN_TEXT, -1, ctypes.byref(words), 0x24)  # one line, in the middle
        user32.DrawTextW(dc, "Stop", -1, ctypes.byref(r), 0x25)
        for x in old:
            gdi32.SelectObject(dc, x)
        for x in (back, red, pen, font):
            gdi32.DeleteObject(x)
        user32.EndPaint(self.hwnd, ctypes.byref(ps))


viewers = 0    # connections that see or hear this PC
listeners = 0  # how many of them hear it
sign = None
making_sign = asyncio.Lock()


def stop_button():
    global stopped
    try:
        stopped = SWITCH.stat().st_mtime_ns  # counts as off, also when another program keeps the file from going away
        set_on(False)
    except OSError:
        pass
    print("[screen] stopped on the PC", flush=True)


async def start_watching(sound=False):
    """One sign for all viewers. False if it can't be shown, and then nothing is sent."""
    global viewers, listeners, sign
    async with making_sign:
        if viewers == 0 or not sign.alive():
            new = Sign(stop_button)
            try:
                shown = await asyncio.to_thread(new.show)
            except asyncio.CancelledError:
                new.hide()
                raise
            if not shown:
                new.hide()
                return False
            sign = new
        viewers += 1
        listeners += sound
        sign.refresh()
        return True


def stop_watching(sound=False):
    global viewers, listeners
    viewers -= 1
    listeners -= sound
    sign.refresh()
    if viewers == 0:
        sign.hide()
    if viewers == listeners:  # nobody looks any more
        threading.Thread(target=hdr.close, daemon=True).start()


# ---- one phone watching ----
class Viewer:
    def __init__(self, sock, phone, allowed):
        self.sock, self.phone, self.allowed = sock, phone, allowed
        self.monitor, self.level = 0, START_LEVEL
        self.waiting = []  # when each unanswered picture was sent
        self.answered = asyncio.Event()
        self.delay = None  # how long answers take, smoothed
        self.changed_level = time.monotonic()
        self.watching = False
        self.told = self.listed = self.last = None
        self.sent_at = self.changed_at = 0

    async def listen(self):
        while True:
            try:
                text = await self.sock.receive_text()
            except KeyError:  # not text
                continue
            if len(text) > MAX_MESSAGE:
                continue
            try:
                m = json.loads(text)
                t = m.get("type")
            except (ValueError, AttributeError, RecursionError):
                continue
            if t == "ack" and self.waiting:
                self.adapt(time.monotonic() - self.waiting.pop(0))
                self.answered.set()
            elif t == "monitor":
                n = m.get("index")
                if isinstance(n, int) and not isinstance(n, bool) and 0 <= n < 16:
                    self.monitor = n  # checked against the real list before every picture

    def adapt(self, delay):
        """Smaller pictures when the phone answers slowly, sharper ones when it is quick."""
        self.delay = delay if self.delay is None else self.delay * .7 + delay * .3
        now = time.monotonic()
        if self.delay > .2 and self.level > 0 and now - self.changed_level > 1:
            self.level, self.changed_level, self.delay = self.level - 1, now, None
        elif self.delay < .08 and self.level < len(LEVELS) - 1 and now - self.changed_level > 2:
            self.level, self.changed_level, self.delay = self.level + 1, now, None

    async def tell(self, message):
        """Send a state (off, error). Repeated now and then, so the phone knows we are still here."""
        if message != self.told or time.monotonic() - self.sent_at > 1.5:
            self.told, self.sent_at = message, time.monotonic()
            self.last = None  # the next picture is sent even if nothing changed
            await self.sock.send_text(json.dumps(message))

    def leave(self):
        if self.watching:
            self.watching = False
            stop_watching()
            print(f"[screen] stopped {self.phone}", flush=True)

    async def step(self):
        """Do the next thing and return how long to wait."""
        if not is_on():
            self.leave()
            await self.tell({"type": "off"})
            return .3
        if self.watching and not sign.alive():
            stop_button()  # without the sign nothing may be sent
            return 0
        if not self.watching:
            if not await start_watching():
                await self.tell({"type": "error", "text": "The PC can't show its sign, so the picture stays off."})
                return 1
            self.watching = True
            print(f"[screen] started {self.phone}", flush=True)
        if len(self.waiting) >= MAX_WAITING:
            if time.monotonic() - self.waiting[0] > ACK_TIMEOUT:
                raise TimeoutError
            self.answered.clear()
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self.answered.wait(), .2)
            return 0
        started = time.monotonic()
        try:
            screens = await asyncio.to_thread(SOURCE.monitors)
            if not screens:
                raise OSError("no monitor")
            if self.monitor >= len(screens):
                self.monitor = 0
            listed = (len(screens), self.monitor)
            if listed != self.listed:
                self.listed = listed
                await self.sock.send_text(json.dumps({"type": "monitors", "count": listed[0], "current": listed[1]}))
            monitor, (longest, quality) = self.monitor, LEVELS[self.level]
            raw, w, h = await asyncio.to_thread(SOURCE.grab, screens[monitor], longest)
        except OSError:
            await self.tell({"type": "error", "text": "The PC screen can't be shown right now. It may be locked or asking for permission."})
            return .5
        key = (monitor, w, h, quality, raw)
        if key != self.last:
            jpeg = await asyncio.to_thread(encode, raw, w, h, quality)
            if not is_on() or not self.allowed():  # turned off or removed while the picture was made
                return 0
            self.last, self.told, self.changed_at = key, None, time.monotonic()
            self.sent_at = time.monotonic()
            self.waiting.append(self.sent_at)
            await self.sock.send_bytes(bytes([monitor]) + jpeg)
        elif self.told or time.monotonic() - self.sent_at > 1.5:  # nothing moved, but we are still here
            self.told, self.sent_at = None, time.monotonic()
            await self.sock.send_text(json.dumps({"type": "alive"}))
        # A screen where nothing happens is looked at less often, which saves the PC most of the work
        wait = FRAME_TIME if time.monotonic() - self.changed_at < 1 else STILL_TIME
        return max(0, wait - (time.monotonic() - started))


async def view(sock, phone, allowed):
    """Runs one /screen connection, after the token was checked. allowed() is False once the phone was removed."""
    viewer = Viewer(sock, phone, allowed)
    reader = asyncio.ensure_future(viewer.listen())
    try:
        await sock.send_text(json.dumps({"type": "ok"}))
        while not reader.done() and allowed():
            pause = await viewer.step()
            await asyncio.wait([reader], timeout=pause)
    except TimeoutError:
        with contextlib.suppress(Exception):
            await sock.close()
    except Exception as e:
        if type(e).__name__ != "WebSocketDisconnect":
            print(f"[screen] {phone} ended because of {type(e).__name__}", flush=True)
    finally:
        reader.cancel()
        with contextlib.suppress(BaseException):
            await reader
        viewer.leave()

"""Keeps PC Remote to one window. A second start tells the open window what to do, then ends."""
import ctypes
import hashlib
import threading
import time
from ctypes import wintypes

from paths import DATA

ACTIONS = ("--pair", "--uninstall", "close", "open")  # "open" is last, see claim()
PREFIX = "Local\\PCRemote-" + hashlib.sha256(str(DATA).lower().encode()).hexdigest()[:16]

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateEventW.restype = wintypes.HANDLE
kernel32.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.OpenEventW.restype = wintypes.HANDLE
kernel32.SetEvent.argtypes = kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.WaitForMultipleObjects.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE), wintypes.BOOL, wintypes.DWORD]
kernel32.WaitForMultipleObjects.restype = wintypes.DWORD
ALREADY_EXISTS, MODIFY = 183, 2


def claim(version="", wait=0):
    """Like claim_now, but tries for a while, in case the last window is just closing."""
    end = time.time() + wait
    while True:
        handles = claim_now(version)
        if handles or time.time() >= end:
            return handles
        time.sleep(0.1)


def claim_now(version=""):
    """Become the one window. Returns None if there already is one.

    "open" is made last and decides who wins, so once it exists the others do too.
    """
    handles = []
    for action in ACTIONS:
        handles.append(kernel32.CreateEventW(None, False, False, f"{PREFIX}{action}"))
        exists = ctypes.get_last_error() == ALREADY_EXISTS
    if exists or not all(handles):  # empty means a window that runs as administrator has it
        for h in filter(None, handles):
            kernel32.CloseHandle(h)
        return None
    if version:
        kernel32.CreateEventW(None, False, False, f"{PREFIX}{version}")  # kept until this program ends
    return handles


def tell(action):
    """Tell the open window to do something. Returns False if there is no window."""
    if not is_open():
        return False
    ctypes.windll.user32.AllowSetForegroundWindow(-1)  # we were just clicked, so let the other window come forward
    h = kernel32.OpenEventW(MODIFY, False, f"{PREFIX}{action if action in ACTIONS else 'open'}")
    if not h:
        return False
    kernel32.SetEvent(h)
    kernel32.CloseHandle(h)
    return True


def is_open(version=""):
    """True if there is a window, or a window of exactly this version."""
    h = kernel32.OpenEventW(MODIFY, False, f"{PREFIX}{version or 'open'}")
    if h:
        kernel32.CloseHandle(h)
    return bool(h)


def take_over(version):
    """Ask the open window to close, then become the one window."""
    tell("close")
    return claim(version, wait=5)


def claim_server(wait=5):
    """The same for the server. Waits a moment, because the old one may still be closing after an update."""
    end = time.time() + wait
    while True:
        h = kernel32.CreateEventW(None, False, False, PREFIX + "server")
        if h and ctypes.get_last_error() != ALREADY_EXISTS:
            return True  # kept until this program ends
        if h:
            kernel32.CloseHandle(h)
        if time.time() >= end:
            return False
        time.sleep(0.2)


def listen(handles, on_action):
    """Call on_action(name) from a thread each time another start tells us something."""
    array = (wintypes.HANDLE * len(handles))(*handles)

    def wait():
        while True:
            i = kernel32.WaitForMultipleObjects(len(handles), array, False, 0xFFFFFFFF)
            if i >= len(handles):
                return
            on_action(ACTIONS[i])
    threading.Thread(target=wait, daemon=True).start()

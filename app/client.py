"""How the window and the tray icon talk to the running app. Kept small, so the window opens quickly."""
import json
import os
import socket
import ssl
import time
import urllib.error
import urllib.request
from http.client import HTTPException

from paths import CA_CERT, TOKEN_FILE

# The variables are only for testing next to a copy that is already running
HTTPS_PORT = int(os.environ.get("PCREMOTE_HTTPS_PORT", 8443))
SETUP_PORT = int(os.environ.get("PCREMOTE_SETUP_PORT", 8000))
HOST = os.environ.get("PCREMOTE_HOST", "0.0.0.0")


def ask(path, method="GET", **headers):
    """Call the running app. Only trusts our own certificate, so another program can't pretend to be it."""
    trust = ssl.create_default_context(cafile=CA_CERT)
    request = urllib.request.Request(f"https://127.0.0.1:{HTTPS_PORT}{path}", method=method, headers=headers)
    with urllib.request.urlopen(request, timeout=2, context=trust) as r:
        return r.read()


def is_running(wait=0):
    """True if PC Remote itself answers on the HTTPS port, and not some other program."""
    end = time.time() + wait
    while True:
        try:
            ask("/ping")
            return True
        except (OSError, ValueError, HTTPException):
            if time.time() >= end:
                return False
            time.sleep(0.5)


def anyone_there():
    """A quick look, because Windows takes 2 seconds to say that nobody answers on a port."""
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", HTTPS_PORT)) == 0


def status():
    """How many phones are connected and if a pairing code is active. Empty when nothing is running."""
    try:
        return json.loads(ask("/status")) if anyone_there() else {}
    except (OSError, ValueError, HTTPException):
        return {}


def with_key(path, method="GET", **headers):
    return ask(path, method, **{"X-Token": TOKEN_FILE.read_text().strip()}, **headers)


def phones():
    """The paired phones. None when the running app can't say."""
    try:
        return json.loads(with_key("/phones"))
    except (OSError, ValueError, HTTPException):
        return None


def remove_phone(phone_id):
    with_key("/phones/remove", "POST", **{"X-Phone": phone_id})


def ask_to_quit():
    try:
        with_key("/quit", "POST")
        return True
    except (OSError, ValueError, HTTPException):  # something answered, but not PC Remote
        return False


def setup_is_running():
    """The same check for the setup page."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{SETUP_PORT}/", timeout=2) as r:
            return b"PC Remote" in r.read(5000)
    except urllib.error.HTTPError as e:
        with e:
            return b"PC Remote" in e.read(5000)
    except (OSError, ValueError, HTTPException):
        return False

"""Makes the one time pairing code. The launcher shows it next to a QR code.

The QR code only holds the address of the setup page. The code itself is typed on the
phone, on the encrypted page, so it never touches the plain HTTP part of the setup.
"""
import json
import secrets
import time

import certmaker
import client
from paths import DATA

LIFETIME = 900  # seconds, which leaves time to set up a new phone


class PairError(Exception):
    """Something the user can fix. The message says how."""


def new_code(ip=None):
    """Returns the setup address, the code, and whether every phone needs the setup steps again."""
    if not client.is_running(wait=20):
        raise PairError(f"PC Remote did not start. Another program, or another Windows user on this PC, may be using port {client.HTTPS_PORT}.")
    if not client.setup_is_running():
        raise PairError(f"Another program is using port {client.SETUP_PORT}. Close it, restart the PC, then try again.")
    ip = ip or certmaker.local_ip()
    if ip == "127.0.0.1":
        raise PairError("This PC is not connected to a network. Connect it to your Wi-Fi, then try again.")
    new_certificate = certmaker.prepare(ip)
    if new_certificate:  # a new network, or the old certificate is about to expire
        time.sleep(2.5)  # serve.py picks the new one up within a second or two
    code = f"{secrets.randbelow(1_000_000):06d}"
    certmaker.write_whole(DATA / "pair.json", json.dumps({"code": code, "expires": time.time() + LIFETIME}).encode())
    return f"http://{ip}:{client.SETUP_PORT}", code, new_certificate


if __name__ == "__main__":
    try:
        address, code, _ = new_code()
        print(f"Open {address} on your phone. The code is {code[:3]} {code[3:]}")
    except PairError as e:
        raise SystemExit(str(e))

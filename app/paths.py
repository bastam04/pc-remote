"""Where things live. The .exe keeps its data in %LOCALAPPDATA%, a source copy keeps it next to the code."""
import os
import sys
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)
HERE = Path(__file__).resolve().parent
RES = Path(sys._MEIPASS) if FROZEN else HERE  # files that ship with the app
CHANGELOG = (RES if FROZEN else HERE.parent) / "CHANGELOG.md"
DATA = Path(os.environ.get("PCREMOTE_DATA") or  # token, certificate, log. The variable is for testing.
            (Path(os.environ["LOCALAPPDATA"]) / "PC Remote" if FROZEN else HERE))

CERTS = DATA / "certs"
CA_CERT = CERTS / "ca.crt"
SERVER_CERT = CERTS / "server.crt"
SERVER_KEY = CERTS / "server.key"
TOKEN_FILE = DATA / "token.txt"

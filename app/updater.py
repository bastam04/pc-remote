"""Looks for a new version on GitHub, downloads it, and starts it. The new version then installs itself.

It only asks GitHub which version is the latest one, and sends nothing about this PC or its phones.
A download is only started if it came over HTTPS from this project's releases, has the size and the SHA-256
that GitHub lists for it, and really is the newer version it claims to be.
"""
import hashlib
import http.client
import json
import re
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

import setup_pc
from paths import CHANGELOG, DATA, FROZEN

REPO = "bastam04/pc-remote"
FILE = "PC-Remote.exe"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
HOSTS = ("api.github.com", "github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com")
BIGGEST = 200_000_000
DAY = 24 * 3600

PROGRAM = setup_pc.UPDATE
PART = DATA / "PC-Remote-update.part"
OFF = DATA / "updates-off"  # looking for updates is on, unless this file is there
AUTOMATIC = DATA / "updates-automatic"
DONE = DATA / "update-done"  # the version that was just installed automatically
TOLD = DATA / "update-told"  # the version the tray icon already told the user about


class Update:
    def __init__(self, number, size, sha256, notes=()):
        self.number, self.size, self.sha256, self.notes = number, size, sha256, notes
        self.name = ".".join(map(str, number))
        self.url = f"https://github.com/{REPO}/releases/download/v{self.name}/{FILE}"


def read_notes(text):
    """The points of a changelog, as plain text. The window only ever shows them as words."""
    if not isinstance(text, str):
        return []
    points = [re.sub(r"\*\*|`", "", line.strip()[2:]) for line in text[:20_000].lstrip("\ufeff").splitlines() if line.strip().startswith("- ")]
    return [p for p in ("".join(c for c in point if c.isprintable())[:600].strip() for point in points) if p][:40]


def whats_new(after, until):
    """[(version, points)] from the changelog inside this program, newest first. For the versions after one, until another."""
    try:
        parts = re.split(r"(?m)^## ", CHANGELOG.read_text("utf-8"))[1:]
    except (OSError, ValueError):
        return []
    found = []
    for part in parts:
        name = re.match(r"(\d{1,5})\.(\d{1,5})\.(\d{1,5})\s", part)
        if name and after < tuple(map(int, name.groups())) <= until:
            found.append((name[0].strip(), read_notes(part)))
    return [f for f in found if f[1]]


def is_on():
    """Whether to look for updates."""
    return not OFF.exists()


def is_automatic():
    """Whether to install them without a question. That is off, unless the user turned it on."""
    return is_on() and AUTOMATIC.exists()


def set_on(on):
    if on:
        OFF.unlink(missing_ok=True)
    else:
        AUTOMATIC.unlink(missing_ok=True)
        OFF.touch()


def set_automatic(on):
    if on:
        AUTOMATIC.touch()
        OFF.unlink(missing_ok=True)
    else:
        AUTOMATIC.unlink(missing_ok=True)


# ---- talking to GitHub ----
def allowed(url):
    parts = urlsplit(url)
    return parts.scheme == "https" and parts.hostname in HOSTS and parts.port in (None, 443)


class OnlyGitHub(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed(newurl):
            raise urllib.error.URLError("sent to a different site")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url):
    if not allowed(url):
        raise urllib.error.URLError("not GitHub")
    request = urllib.request.Request(url, headers={"User-Agent": "PC-Remote", "Accept": "*/*"})
    return urllib.request.build_opener(OnlyGitHub).open(request, timeout=15)


def read(release):
    """What GitHub says about its latest release, as an Update. None if it can't be used."""
    try:
        tag = re.fullmatch(r"v(\d{1,5})\.(\d{1,5})\.(\d{1,5})", release["tag_name"])
        if not tag or release["draft"] or release["prerelease"]:
            return None
        for file in release["assets"]:
            sha256 = re.fullmatch(r"sha256:([0-9a-f]{64})", file.get("digest") or "")
            if file["name"] == FILE and sha256 and 0 < file["size"] <= BIGGEST:
                return Update(tuple(map(int, tag.groups())), file["size"], sha256[1], read_notes(release.get("body")))
    except (KeyError, TypeError, AttributeError):
        pass
    return None


def installed():
    """This program counts too, because during an update it is newer than the installed one."""
    return max(setup_pc.version(setup_pc.EXE), setup_pc.version(sys.executable) if FROZEN else ())[:3]


def check():
    """The newer version, or None if this one is the latest."""
    try:
        with fetch(LATEST) as answer:
            update = read(json.loads(answer.read(2_000_000)))
    except urllib.error.HTTPError as e:
        if e.code == 404:  # nothing is published
            return None
        raise setup_pc.SetupError("GitHub did not answer the question. Try again later.") from e
    except (OSError, ValueError, http.client.HTTPException) as e:
        raise setup_pc.SetupError("GitHub could not be reached. Check the internet connection, then try again.") from e
    return update if update and update.number > installed() else None


def find():
    """The same, but quietly: None when it is switched off, or without internet."""
    if not FROZEN or not is_on() or not setup_pc.is_set_up():
        return None
    try:
        return check()
    except setup_pc.SetupError:
        return None


# ---- downloading ----
def download(update, tell=lambda percent: None):
    """Get the file and check it. Raises SetupError if anything about it is not right."""
    clean_up(0)
    sha256, size, shown = hashlib.sha256(), 0, -1
    try:
        with fetch(update.url) as answer, open(PART, "wb") as file:
            while block := answer.read(262_144):
                size += len(block)
                if size > update.size:
                    break
                sha256.update(block)
                file.write(block)
                if size * 100 // update.size != shown:
                    shown = size * 100 // update.size
                    tell(shown)
    except (OSError, http.client.HTTPException) as e:
        PART.unlink(missing_ok=True)
        raise setup_pc.SetupError("The update could not be downloaded. Check the internet connection and the free space, "
                                  "then try again.") from e
    if size != update.size or sha256.hexdigest() != update.sha256 or setup_pc.version(PART)[:3] != update.number:
        PART.unlink(missing_ok=True)
        raise setup_pc.SetupError("The download is not the file that was published, so it was deleted. "
                                  "Your version still works. Try again later.")
    PART.replace(PROGRAM)


def clean_up(older_than=3600):
    """Delete what a finished or broken off update left. A file that is still in use stays for the next time."""
    for file in (PROGRAM, PART):
        try:
            if time.time() - file.stat().st_mtime >= older_than:
                file.unlink()
        except OSError:
            pass


# ---- the icon next to the clock ----
def is_news(update):
    """True once for each version."""
    try:
        if TOLD.exists() and TOLD.read_text().strip() == update.name:
            return False
        TOLD.write_text(update.name)
        return True
    except (OSError, ValueError):
        return False


def just_done():
    """The version that was installed automatically since the last start, once."""
    try:
        name = DONE.read_text().strip()
        DONE.unlink()
        return name
    except (OSError, ValueError):
        return ""


def look(tell, in_use):
    """One look. Returns False if it should be tried again soon, because PC Remote is in use right now."""
    clean_up()
    update = find()
    if not update:
        return True
    # Without the firewall rule Windows would show a question out of nowhere, so then the user has to start it
    if not is_automatic() or not setup_pc.firewall_ready():
        if is_news(update):
            tell(update)
        return True
    if in_use():
        return False
    try:
        download(update)
    except setup_pc.SetupError as e:
        print(f"[update] {e}", flush=True)
        return True
    if in_use() or not is_automatic():  # that can change during the download
        return False
    print(f"[update] installing {update.name}", flush=True)
    setup_pc.launch("--update-quietly", program=PROGRAM)
    return True


def watch(stopped, tell, in_use):
    """Look a minute after the start, then once a day. stopped is an Event, tell(update) shows a message."""
    wait, last = 60, 0
    while not stopped.wait(wait):
        wait = 3600  # not a whole day at once, because a PC that sleeps would stretch it
        if abs(time.time() - last) >= DAY:
            try:
                last = time.time() if look(tell, in_use) else 0
            except Exception as e:  # an update must never stop the app
                print(f"[update] {type(e).__name__}: {e}", flush=True)
                last = time.time()


def install_quietly():
    """The new version runs this, without a window, after the old one downloaded it."""
    if not setup_pc.is_update():
        return
    setup_pc.set_up(lambda words: None, announce=lambda: DONE.write_text(".".join(map(str, installed()))))

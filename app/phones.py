"""The phones that may control this PC. Each one has a token of its own, so one can be removed alone.

The PC only keeps a fingerprint (SHA-256) of each token. The tokens are long and random, so nobody
can work one out from its fingerprint, not even someone who reads phones.json.
"""
import hashlib
import hmac
import json
import os
import secrets
import time

from paths import DATA

FILE = DATA / "phones.json"
UNUSED_DAYS = 90  # a phone that was away this long has to pair again
KINDS = (("iPhone", "iPhone"), ("iPad", "iPad"), ("Macintosh", "Mac or iPad"),  # iPads often say they are a Mac
         ("Android", "Android phone"), ("Windows", "Windows PC"))


def fingerprint(token):
    return hashlib.sha256(token.encode("utf-8", "surrogatepass")).hexdigest()


def load():
    """The list from the file. Anything that is not exactly right is left out, so a damaged file lets nobody in."""
    try:
        data = json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return []
    return [p for p in data if right(p)] if isinstance(data, list) else []


def right(p):
    return (isinstance(p, dict) and all(isinstance(p.get(k), str) for k in ("id", "name", "fingerprint"))
            and len(p["fingerprint"]) == 64 and p["fingerprint"].isascii()
            and all(isinstance(p.get(k), (int, float)) for k in ("paired", "used")))


everyone = load()  # only the server uses this, and only from its event loop


def save():
    new = FILE.with_name(FILE.name + ".new")
    new.write_text(json.dumps(everyone, indent=1), encoding="utf-8")
    os.replace(new, FILE)


def find(token):
    """The phone with this token, or None. Always looks at every phone, so the time it takes says nothing."""
    print_ = fingerprint(token)
    found = None
    for phone in everyone:
        if hmac.compare_digest(phone["fingerprint"], print_):
            found = phone
    if found:
        found["used"] = min(found["used"], time.time())  # a date in the future came from a wrong clock
        if time.time() - found["used"] > UNUSED_DAYS * 86400:
            return None
    return found


def add(browser):
    """Make a token for a new phone. This is the only moment the PC knows it."""
    kind = next((name for word, name in KINDS if word in browser), "Phone")
    names, name, n = {p["name"] for p in everyone}, kind, 1
    while name in names:
        n += 1
        name = f"{kind} {n}"
    token, now = secrets.token_urlsafe(32), time.time()
    phone = {"id": secrets.token_hex(8), "name": name, "fingerprint": fingerprint(token), "paired": now, "used": now}
    everyone.append(phone)
    try:
        save()
    except OSError:
        everyone.remove(phone)
        raise
    return phone, token


def used(phone):
    """Remember when a phone was last here. The file is written at most once an hour for this."""
    before, phone["used"] = phone["used"], time.time()
    if phone["used"] - before > 3600 and phone in everyone:
        try:
            save()
        except OSError:
            pass  # only the date is lost


def remove(phone_id):
    """Forget a phone. It counts at once, also when the file can't be written. Then OSError tells the caller."""
    gone = [p for p in everyone if p["id"] == phone_id]
    everyone[:] = [p for p in everyone if p["id"] != phone_id]
    if gone:
        save()
    return bool(gone)

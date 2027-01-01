"""Runs the server with a small icon next to the clock.

If the tray libraries are missing, the server still runs, just without the icon.
"""
import os
import sys
import threading
import time

from paths import DATA

LOG = DATA / "server.log"
LOG_SIZE = 1_000_000


class LogFile:
    """Writes the time before every line. Keeps one older file, so nobody can fill the disk with messages."""

    def __init__(self):
        self.lock, self.file = threading.RLock(), None
        self.parts = threading.local()  # print() sends a line in pieces, so each thread keeps its own until it is whole
        self.open()

    def open(self):
        if self.file:
            self.file.close()
        try:
            if LOG.exists() and LOG.stat().st_size > LOG_SIZE:
                LOG.replace(LOG.with_suffix(".old.log"))
            self.file = open(LOG, "a", encoding="utf-8", errors="backslashreplace", buffering=1)
        except OSError:  # someone has the older file open, so go on in this one, but not forever
            full = LOG.exists() and LOG.stat().st_size > 5 * LOG_SIZE
            self.file = open(LOG, "w" if full else "a", encoding="utf-8", errors="backslashreplace", buffering=1)

    def write(self, text):
        *lines, rest = (getattr(self.parts, "text", "") + text).split("\n")
        self.parts.text = rest
        if lines:
            now = time.strftime("%Y-%m-%d %H:%M:%S  ")
            with self.lock:
                self.file.write("".join(now + line + "\n" for line in lines))
                if self.file.tell() > LOG_SIZE:
                    self.open()
        return len(text)

    def flush(self):
        with self.lock:
            self.file.flush()

    def isatty(self):
        return False


if sys.stdout is None:  # started without a window, so messages go to a file
    sys.stdout = sys.stderr = LogFile()

import client
import screen
import serve
import updater

GREEN = (34, 197, 94)
RED = (220, 53, 69)


def make_image(color):
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((4, 4, 60, 60), radius=12, fill=color + (255,))
    for row in range(3):  # a tiny keyboard
        for col in range(4):
            x, y = 12 + col * 11, 18 + row * 11
            d.rectangle((x, y, x + 7, y + 7), fill=(255, 255, 255, 255))
    return img


def connected_count():
    """How many phones are connected right now, read from the server module."""
    app = sys.modules.get("server")
    return len(getattr(app, "CONNECTED", ())) if app else 0


def status_text():
    n = connected_count()
    if n == 0:
        return "No phone connected"
    return "Phone connected" if n == 1 else f"{n} phones connected"


def main():
    import one_window
    if client.is_running() or not one_window.claim_server():
        print("PC Remote is already running.", flush=True)
        return

    service = serve.Service()
    try:
        import pystray

        images = {True: make_image(GREEN), False: make_image(RED)}
    except Exception as e:
        print(f"Tray icon unavailable ({e}). Running without it.", flush=True)
        service.run()
        return

    quitting = threading.Event()
    stop_watch = threading.Event()

    def open_window(*args):
        import one_window
        import setup_pc

        if not one_window.tell(args[0] if args else "open"):
            setup_pc.launch(*args)

    def open_log(icon, item):
        if LOG.exists():
            os.startfile(LOG)

    def quit_app(icon, item):
        quitting.set()
        service.stop()
        icon.stop()

    def flip_screen(icon, item):
        try:
            screen.set_on(not screen.is_on())
        except OSError as e:
            print(f"[screen] could not change the switch: {e}", flush=True)
        icon.update_menu()

    menu = pystray.Menu(
        pystray.MenuItem(lambda item: status_text(), lambda icon, item: None, enabled=False),
        pystray.MenuItem("Open PC Remote", lambda icon, item: open_window(), default=True),
        pystray.MenuItem("Pair a phone", lambda icon, item: open_window("--pair")),
        pystray.MenuItem("Show my screen on my phone", flip_screen, checked=lambda item: screen.is_on()),
        pystray.MenuItem("Open server log", open_log),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit PC Remote", quit_app),
    )
    icon = pystray.Icon("pcremote", images[False], "PC Remote: " + status_text(), menu)

    def watch(icon):
        """Green when at least one phone is connected, red when none is."""
        last, paired = None, 0
        while not stop_watch.is_set():
            pairing = getattr(sys.modules.get("server"), "pair_tries", {"done": 0})
            if pairing["done"] != paired:
                paired = pairing["done"]
                show_message("Was that not you? Open PC Remote, select Phones, and remove it.", f"{pairing['name']} is paired")
            count, shared = connected_count(), screen.is_on()
            if (count, shared) != last:  # the window or the sign can change the screen switch too
                last = count, shared
                icon.icon = images[count > 0]
                icon.title = "PC Remote: " + status_text()
                icon.update_menu()
            stop_watch.wait(1)

    def show_message(text, title):
        try:
            icon.notify(text, title)
        except Exception as e:
            print(f"[tray] no message: {type(e).__name__}", flush=True)

    def tell_update(update):
        show_message("Open PC Remote and select Updates to install it.", f"PC Remote {update.name} is ready")

    def in_use():
        return connected_count() > 0 or one_window.is_open()

    def setup(icon):
        icon.visible = True
        done = updater.just_done()
        if done:
            show_message("Open PC Remote and select Updates to see what is new.", f"PC Remote was updated to {done}")
        threading.Thread(target=watch, args=(icon,), daemon=True).start()
        threading.Thread(target=updater.watch, args=(stop_watch, tell_update, in_use), daemon=True).start()

    def run_server():
        try:
            service.run()
        finally:
            if not quitting.is_set():  # the server died on its own, so don't leave a dead icon
                icon.stop()

    thread = threading.Thread(target=run_server, daemon=True)
    thread.start()
    icon.run(setup)
    stop_watch.set()
    service.stop()
    thread.join(timeout=5)


if __name__ == "__main__":
    main()

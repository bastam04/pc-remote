"""The PC Remote window: set up, pair a phone, see and remove phones, uninstall.

    (nothing)      open the window
    --pair         open it on a new pairing code
    --uninstall    open it on the uninstall question
    --update       install this version right away, used after the installed one downloaded it
    --update-quietly    the same without a window, for automatic updates
    --pcremote     no window, run the server with its tray icon
"""
import ctypes
import ctypes.wintypes
import os
import queue
import sys
import threading
import time

if "--pcremote" not in sys.argv:
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:  # there is no console to print to
            setattr(sys, name, open(os.devnull, "w"))

W, H = 420, 640
BG, CARD, TEXT, MUTED, BLUE, GREEN, RED = "#000000", "#1c1c1e", "#f5f5f7", "#98989f", "#0a84ff", "#30d158", "#ff453a"


def write_log(error):
    import traceback
    from paths import DATA
    try:
        with open(DATA / "server.log", "a", encoding="utf-8", errors="backslashreplace") as f:
            f.write("[window] " + "".join(traceback.format_exception(error)))
    except OSError:
        pass


def client_port():
    import client
    return client.HTTPS_PORT


def icon_image(size):
    from PIL import Image, ImageDraw
    k = size * 4 / 64
    img = Image.new("RGBA", (size * 4, size * 4), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, 64 * k - 1, 64 * k - 1), 15 * k, BLUE)
    keys = [(13 + 10 * x, y, 8) for y in (18, 28) for x in range(4)] + [(18, 38, 28)]
    for x, y, w in keys:
        d.rounded_rectangle((x * k, y * k, (x + w) * k, (y + 8) * k), 2 * k, "white")
    return img.resize((size, size), Image.LANCZOS)


class Window:
    def __init__(self, first, handles=()):
        import tkinter as tk
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
        self.tk = tk
        self.root = tk.Tk()
        self.root.withdraw()
        area = ctypes.wintypes.RECT()  # the screen without the taskbar
        ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(area), 0)
        # The size Windows asks for, but never taller than the screen. 36 is the title bar.
        self.k = min(self.root.winfo_fpixels("1i") / 96, (area.bottom - area.top) / (H + 36))
        self.root.title("PC Remote")
        self.root.configure(bg=BG)
        self.root.resizable(False, False)
        w, h = self.px(W), self.px(H)
        x, y = (self.root.winfo_screenwidth() - w) // 2, area.top + (area.bottom - area.top - h - self.px(36)) // 2
        self.root.geometry(f"{w}x{h}+{x}+{max(0, y)}")
        self.c = tk.Canvas(self.root, width=w, height=h, bg=BG, highlightthickness=0)
        self.c.pack()
        self.widget = None  # the list of what is new
        self.images, self.jobs, self.screen, self.primary = [], queue.Queue(), None, None
        self.status = None  # not known yet
        self.skip_update = False
        self.update = None  # a newer version on GitHub
        self.missed = False  # True after one missed answer, which can be bad luck
        self.locked = False  # True while files are being changed, so the window can't be closed halfway
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        from PIL import ImageTk
        self.photo = ImageTk.PhotoImage
        self.icon = self.photo(icon_image(64))
        self.root.iconphoto(True, self.icon)
        for key in ("<Return>", "<KP_Enter>"):
            self.root.bind(key, lambda e: self.primary and self.primary())
        self.root.after(50, self.run_jobs)
        threading.Thread(target=self.watch, daemon=True).start()
        self.look_for_update()
        {"--pair": self.pair, "--uninstall": self.ask_uninstall, "--update": self.install}.get(first, self.home)()
        self.root.update_idletasks()
        try:  # dark title bar
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(ctypes.c_int(1)), 4)
        except (AttributeError, OSError):
            pass
        self.root.deiconify()
        if handles:
            import one_window
            one_window.listen(handles, lambda action: self.jobs.put(lambda: self.told(action)))

    def close(self):
        if not self.locked:
            self.root.destroy()

    def told(self, action):
        """Someone started PC Remote again, so this window answers instead of a second one."""
        if action == "close":
            self.close()
            return
        if self.screen == "home":
            self.look_for_update()
        if self.screen != "busy":
            {"--pair": self.pair, "--uninstall": self.ask_uninstall}.get(action, lambda: None)()
        self.root.deiconify()
        self.root.lift()
        hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
        ctypes.windll.user32.SetForegroundWindow(hwnd)
        self.root.focus_force()

    # ---- drawing ----
    def px(self, n):
        return round(n * self.k)

    def show(self, name):
        if name != self.screen:
            self.shown_at = time.perf_counter()
        self.screen, self.primary, self.knobs = name, None, {}
        self.c.delete("all")
        if self.widget:
            self.widget.destroy()
            self.widget = None
        self.c.configure(cursor="")
        self.images.clear()

    def text(self, y, text, size=15, color=TEXT, bold=False, tag=""):
        return self.c.create_text(self.px(W / 2), self.px(y), text=text, fill=color, width=self.px(W - 72), justify="center",
                                  anchor="n", tags=tag, font=("Segoe UI Semibold" if bold else "Segoe UI", -self.px(size)))

    def picture(self, y, img):
        self.images.append(self.photo(img))
        return self.c.create_image(self.px(W / 2), self.px(y), image=self.images[-1], anchor="n")

    def box(self, w, h, color, r):
        from PIL import Image, ImageDraw
        w, h = self.px(w), self.px(h)
        img = Image.new("RGB", (w * 4, h * 4), BG)
        ImageDraw.Draw(img).rounded_rectangle((0, 0, w * 4 - 1, h * 4 - 1), self.px(r) * 4, color)
        return img.resize((w, h), Image.LANCZOS)

    def clickable(self, tag, action):
        def click(event):
            # The second half of a double click must not press a button on the next screen
            if time.perf_counter() - self.shown_at > .35:
                self.root.after_idle(action)  # not right now, because closing the window inside a click crashes Tk
        self.c.tag_bind(tag, "<Button-1>", click)
        self.c.tag_bind(tag, "<Enter>", lambda e: self.c.configure(cursor="hand2"))
        self.c.tag_bind(tag, "<Leave>", lambda e: self.c.configure(cursor=""))

    def button(self, y, label, action, color=CARD, main=False):
        tag = f"b{y}"
        item = self.picture(y, self.box(W - 72, 52, color, 14))
        self.c.itemconfigure(item, tags=tag)
        self.text(y + 14, label, 17, "#ffffff", True, tag)
        self.clickable(tag, action)
        if main:
            self.primary = action

    def link(self, y, label, action, color=MUTED):
        item = self.picture(y - 10, self.box(180, 40, BG, 0))  # room to click around the words
        self.c.itemconfigure(item, tags=f"l{y}")
        self.text(y, label, 14, color, tag=f"l{y}")
        self.clickable(f"l{y}", action)

    def notes(self, y, bottom, versions):
        """What is new, as [(heading, points)]. It scrolls when it is longer than the room for it."""
        t = self.tk.Text(self.c, bg=BG, fg=TEXT, font=("Segoe UI", -self.px(15)), wrap="word", bd=0, highlightthickness=0, padx=0, pady=0,
                         cursor="arrow", takefocus=0, selectbackground=BG, selectforeground=TEXT, inactiveselectbackground=BG)
        t.tag_configure("heading", font=("Segoe UI Semibold", -self.px(17)), spacing3=self.px(6))
        t.tag_configure("later", spacing1=self.px(12))
        t.tag_configure("point", lmargin1=0, lmargin2=self.px(16), spacing3=self.px(8), tabs=self.px(16))
        for i, (heading, points) in enumerate(versions):
            if heading:
                t.insert("end", heading + "\n", ("heading", "later") if i else "heading")
            for point in points:
                t.insert("end", f"\u2022\t{point}\n", "point")
        t.delete("end-2c", "end")  # the last line break, which would leave an empty line to scroll to
        t.configure(state="disabled")
        t.bind("<Button-1>", lambda e: "break")  # no selecting, only reading
        t.bind("<B1-Motion>", lambda e: "break")
        room = self.px(bottom - y)
        bar = self.c.create_rectangle(0, 0, 0, 0, fill="#48484a", width=0)

        def moved(first, last):
            first, last = float(first), float(last)
            x = self.px(W - 24)
            shown = last - first < .999
            self.c.coords(bar, x, self.px(y) + room * first, x + self.px(4), self.px(y) + room * last)
            self.c.itemconfigure(bar, state="normal" if shown else "hidden")
        t.configure(yscrollcommand=moved)
        for key, step in (("<Up>", -1), ("<Down>", 1), ("<Prior>", -8), ("<Next>", 8)):
            self.root.bind(key, lambda e, step=step: t.winfo_exists() and t.yview_scroll(step, "units"))
        self.c.create_window(self.px(36), self.px(y), window=t, anchor="nw", width=self.px(W - 72), height=room)
        self.widget = t

    def switch(self, y, label, on, action):
        tag = f"s{y}"
        item = self.picture(y, self.box(W - 72, 56, CARD, 14))
        self.c.itemconfigure(item, tags=tag)
        self.c.create_text(self.px(54), self.px(y + 28), text=label, fill=TEXT, anchor="w", tags=tag, font=("Segoe UI", -self.px(16)))
        # where the knob is, from 0 (off) to 1 (on)
        image = self.switch_image(float(on))
        item = self.c.create_image(self.px(W - 54), self.px(y + 28), image=image, anchor="e", tags=tag)
        self.knobs[y] = {"item": item, "at": float(on), "image": image, "run": None}
        self.clickable(tag, action)

    def row(self, y, words, more, action):
        """A card with a second line of text, or with an arrow when there is none. The whole card can be clicked."""
        tag = f"r{y}"
        item = self.picture(y, self.box(W - 72, 56, CARD, 14))
        self.c.itemconfigure(item, tags=tag)
        self.c.create_text(self.px(54), self.px(y + (18 if more else 28)), text=words, fill=TEXT, anchor="w", tags=tag, font=("Segoe UI", -self.px(16)))
        self.c.create_text(self.px(W - 54), self.px(y + 28), text="Remove" if more else "\u203a", fill=RED if more else MUTED, anchor="e", tags=tag,
                           font=("Segoe UI", -self.px(15 if more else 22)))
        if more:
            self.c.create_text(self.px(54), self.px(y + 39), text=more[0], fill=more[1], anchor="w", tags=tag, font=("Segoe UI", -self.px(13)))
        self.clickable(tag, action)

    def switch_image(self, at):
        from PIL import Image, ImageColor, ImageDraw
        img = Image.new("RGB", (self.px(48) * 4, self.px(28) * 4), CARD)
        d, s = ImageDraw.Draw(img), self.px(28) * 4
        off, on = ImageColor.getrgb("#48484a"), ImageColor.getrgb(GREEN)
        d.rounded_rectangle((0, 0, img.width - 1, s - 1), s / 2, tuple(round(a + (b - a) * at) for a, b in zip(off, on)))
        left = (img.width - s) * at
        d.ellipse((left + s * .08, s * .08, left + s * .92, s * .92), "white")
        return self.photo(img.resize((self.px(48), self.px(28)), Image.LANCZOS))

    def slide_to(self, y, on):
        """Move a knob over a quarter of a second. A click halfway turns it around from where it is."""
        knob = self.knobs[y]
        begin, start, end = knob["at"], time.perf_counter(), float(on)
        knob["run"] = run = object()

        def frame():
            if knob["run"] is not run or self.knobs.get(y) is not knob:
                return  # clicked again, or the screen was drawn again
            t = min(1, (time.perf_counter() - start) / .25)
            knob["at"] = begin + (end - begin) * (1 - (1 - t) ** 3)  # quick at first, then it settles
            image = self.switch_image(knob["at"])
            self.c.itemconfigure(knob["item"], image=image)
            knob["image"] = image
            if t < 1:
                self.root.after(12, frame)
            else:
                knob["run"] = None
                if self.screen == "home" and (self.status != self.drawn or self.update is not self.drawn_update):  # something changed during the slide
                    self.home()
        frame()

    def sliding(self):
        return any(k["run"] for k in self.knobs.values())

    # ---- slow work runs in a thread, and its result comes back to the window here ----
    def work(self, job, done):
        def run():
            try:
                result, error = job(), None
            except Exception as e:
                result, error = None, e
            self.jobs.put(lambda: finish(result, error))

        def finish(result, error):
            self.locked = False
            self.problem(error) if error else done(result)
        threading.Thread(target=run, daemon=True).start()

    def run_jobs(self):
        while not self.jobs.empty():
            try:
                self.jobs.get()()
            except Exception:  # one mistake must not freeze the window
                if self.alive():
                    self.root.report_callback_exception(*sys.exc_info())
            if not self.alive():
                return
        self.root.after(50, self.run_jobs)

    def alive(self):
        try:
            return bool(self.root.winfo_exists())
        except self.tk.TclError:  # the window was closed
            return False

    def watch(self):
        import client
        while True:
            asked = time.time()
            now = client.status()
            if self.screen == "phones":
                found = client.phones()
                self.jobs.put(lambda found=found: self.new_phones(found))
            self.jobs.put(lambda now=now, asked=asked: self.new_status(now, asked))
            time.sleep(1)

    def new_status(self, now, asked):
        import screen
        if not now and self.status and not self.missed:
            self.missed = True
            return
        self.missed = False
        self.status = now
        if self.screen == "home" and not self.sliding() and (now != self.drawn or screen.is_on() != self.drawn_screen):
            self.home()
        elif self.screen in ("code", "help") and asked > self.made_at:  # older answers don't know this code yet
            if now.get("paired", 0) > self.paired_before:
                self.paired()
            elif time.time() > self.expires:
                self.no_code("The code expired")
            elif now and not now["pairing"]:
                self.no_code("Too many wrong codes")

    # ---- screens ----
    def home(self):
        import screen
        import setup_pc
        if not setup_pc.is_set_up():
            self.welcome()
            return
        if not self.skip_update and setup_pc.is_update():
            self.ask_update()
            return
        self.show("home")
        self.drawn = self.status
        self.picture(36, icon_image(self.px(72)))
        self.text(118, "PC Remote", 28, bold=True)
        phones = (self.status or {}).get("phones")
        stopped = self.status is not None and phones is None
        words, color = (("Not running", RED) if stopped else ("No phone connected" if self.status else "Checking", MUTED) if not phones else
                        ("Phone connected" if phones == 1 else f"{phones} phones connected", GREEN))
        self.text(160, words, 16, color)
        if stopped:
            self.button(218, "Start", self.start_server, BLUE, main=True)
        elif self.status:
            self.button(218, "Pair a phone", self.pair, BLUE, main=True)
        self.switch(286, "Start when I log in", setup_pc.autostart_on(), self.flip_autostart)
        self.drawn_screen = screen.is_on()
        self.switch(350, "Show my screen on my phone", self.drawn_screen, self.flip_screen)
        self.row(414, f"Update to {self.update.name}" if self.update else "Updates", None, self.updates)
        self.drawn_update = self.update
        if self.status:
            self.row(478, "Phones", None, self.open_phones)
        self.link(588, "Uninstall", self.ask_uninstall)

    def flip_autostart(self):
        import setup_pc
        on = not setup_pc.autostart_on()
        try:
            setup_pc.set_autostart(on)
        except OSError as e:
            self.problem(e)
            return
        self.slide_to(286, on)

    def flip_screen(self):
        import screen
        on = not screen.is_on()
        try:
            screen.set_on(on)
        except OSError as e:
            self.problem(e)
            return
        self.drawn_screen = on
        self.slide_to(350, on)

    def look_for_update(self):
        import updater

        def look():
            updater.clean_up()
            found = updater.find()
            self.jobs.put(lambda: self.found_update(found))
        threading.Thread(target=look, daemon=True).start()

    def found_update(self, found):
        self.update = found or self.update  # a look by hand can have found it already
        if self.screen == "home" and not self.sliding() and self.update is not self.drawn_update:
            self.home()
        elif self.screen == "update" and found and found.number != self.shown_update:
            self.draw_update()

    def updates(self):
        if not self.update:
            self.update_settings()
            return
        self.draw_update()
        self.look_for_update()  # an even newer one can be out since the window was opened

    def draw_update(self):
        self.shown_update = self.update.number
        self.show("update")
        self.text(44, f"Update to {self.update.name}", 26, bold=True)
        self.text(86, "Your phones stay paired.", 16, MUTED)
        self.notes(132, 416, [("What's new", self.update.notes or ["Nobody wrote down what is new in this version."])])
        self.button(436, "Update", self.download, BLUE, main=True)
        self.button(500, "Not now", self.home)
        self.link(588, "Update settings", self.update_settings)

    def read_news(self):
        """What is new in the installed version and all the ones before it."""
        import updater
        self.show("news")
        self.text(44, "What's new", 26, bold=True)
        self.notes(104, 486, self.news(updater.installed(), before=(0,)))
        self.button(506, "Back", self.updates, main=True)

    @staticmethod
    def news(now, before=None):
        """Everything since the version from before, or only this version."""
        import updater
        return [(f"Version {name}", points) for name, points in updater.whats_new(before or (), now) if before or name == ".".join(map(str, now))]

    def update_settings(self):
        import setup_pc
        import updater
        self.show("updates")
        self.text(44, "Updates", 26, bold=True)
        self.text(88, f"{self.update.name} is ready" if self.update else
                  f"You have version {'.'.join(map(str, updater.installed()))}" if setup_pc.FROZEN else "This copy runs from its source code", 16,
                  GREEN if self.update else MUTED)
        self.switch(140, "Look for updates", updater.is_on(), self.flip_updates)
        self.switch(204, "Install them automatically", updater.is_automatic(), self.flip_automatic)
        self.text(280, "PC Remote only asks GitHub which version is the latest. Automatic updates wait until no phone is connected.", 14, MUTED)
        if self.update:
            self.button(500, "Back", self.updates)
            return
        if setup_pc.FROZEN:
            if self.news(updater.installed(), before=(0,)):
                self.link(390, "What's new", self.read_news, "#4da3ff")
            self.button(436, "Check now", self.check_now, BLUE, main=True)
        self.button(500, "Back", self.home)

    def flip_updates(self):
        import updater
        self.change_updates(updater.set_on, not updater.is_on())

    def flip_automatic(self):
        import updater
        self.change_updates(updater.set_automatic, not updater.is_automatic())

    def change_updates(self, change, on):
        import updater
        try:
            change(on)
        except OSError as e:
            self.problem(e)
            return
        # Installing needs looking, so one switch can move the other
        for y, now in ((140, updater.is_on()), (204, updater.is_automatic())):
            if self.knobs[y]["at"] != now or self.knobs[y]["run"]:
                self.slide_to(y, now)

    def check_now(self):
        import updater

        def done(found):
            self.update = found
            if found:
                self.draw_update()
            else:
                self.have_latest()
        self.busy("Checking for updates")
        self.work(updater.check, done)

    def have_latest(self):
        self.show("latest")
        self.text(230, "You have the latest version", 26, bold=True)
        self.button(500, "Back", self.updates, main=True)

    def download(self):
        import setup_pc
        import updater
        self.busy("Checking for updates")

        def job():
            newest = updater.check()  # ask again, so nobody gets a version that was replaced in the meantime
            if newest:
                updater.download(newest, lambda percent: self.jobs.put(lambda: self.c.itemconfigure(
                    self.step, text=f"Downloading {newest.name}, {percent} %")))
            return newest

        def start(newest):
            self.update = newest
            if not newest:
                self.have_latest()
                return
            setup_pc.launch("--update", program=updater.PROGRAM)
            self.root.destroy()  # the new version goes on from here
        self.work(job, start)

    def install(self):
        import setup_pc
        if setup_pc.is_update():
            before = setup_pc.version(setup_pc.EXE)[:3]
            self.set_up(then=lambda: self.updated(before))
        else:
            self.home()

    def updated(self, before):
        import setup_pc
        now = setup_pc.version(sys.executable)[:3]
        name = ".".join(map(str, now))
        news = self.news(now, before if any(before) else None)
        self.show("updated")
        if news:
            self.picture(32, icon_image(self.px(64)))
            self.text(108, "PC Remote is up to date", 26, bold=True)
            self.text(148, "Your phones connect again by themselves.", 16, MUTED)
            self.notes(196, 486, news)
            self.button(506, "Done", self.root.destroy, BLUE, main=True)
            return
        self.picture(150, icon_image(self.px(104)))
        self.text(290, "PC Remote is up to date", 26, bold=True)
        self.text(336, f"This is version {name}. Your phones connect again by themselves.", 16, MUTED)
        self.button(506, "Done", self.root.destroy, BLUE, main=True)

    def open_phones(self):
        import client
        self.busy("Looking up your phones")
        self.work(client.phones, self.phones)

    def new_phones(self, found):
        if self.screen == "phones" and found is not None and self.phone_rows(found) != self.drawn_phones:
            self.phones(found, self.page)

    @staticmethod
    def phone_rows(found):
        """What the list says about each phone, the latest first."""
        def when(p):
            if p["connected"]:
                return "Connected now", GREEN
            days = (time.time() - p["used"]) // 86400
            return ("Used in the last day" if days < 1 else "Last used yesterday" if days < 2 else f"Last used {days:.0f} days ago"), MUTED
        return [(p["id"], p["name"], when(p)) for p in sorted(found, key=lambda p: (not p["connected"], -p["used"]))]

    def phones(self, found, page=0):
        if found is None:
            self.problem("PC Remote can't show your phones right now. Quit it with the icon next to the clock, then open it again.")
            return
        rows, size = self.phone_rows(found), 5
        self.show("phones")
        self.drawn_phones, self.page = rows, page if page * size < len(rows) else 0
        self.text(44, "Phones", 26, bold=True)
        if not rows:
            self.text(230, "No phone is paired with this PC.", 16, MUTED)
        for i, (phone_id, name, when) in enumerate(rows[self.page * size:][:size]):
            self.row(104 + 64 * i, name, when, lambda phone_id=phone_id, name=name: self.ask_remove(phone_id, name))
        if len(rows) > size:
            self.link(442, "More phones", lambda: self.phones(found, self.page + 1))
        self.button(506, "Back", self.home, main=True)
        if rows:
            self.link(588, "Remove all", lambda: self.ask_remove(None, "all phones"))

    def ask_remove(self, phone_id, name):
        import client
        import setup_pc

        def remove():
            if not client.is_running():
                raise setup_pc.SetupError("PC Remote is not running. Select Back, then Start, and try again.")
            failed = False
            for p in [phone_id] if phone_id else [p["id"] for p in client.phones() or []]:
                try:
                    client.remove_phone(p)
                except (OSError, ValueError) as e:
                    write_log(e)
                    failed = True  # go on, so one problem can't keep the others in
            if failed:
                raise setup_pc.SetupError("The change could not be saved. Restart the PC, then remove the phone again.")
            return client.phones()

        def go():
            self.busy("Removing")
            self.work(remove, self.phones)
        self.show("ask")
        self.text(200, f"Remove {name}?", 26, bold=True)
        self.text(250, "It loses access right away. To use it again, pair it again." if phone_id else
                  "They lose access right away. To use them again, pair them again.", 16, MUTED)
        self.button(436, "Remove", go, "#c4302b")
        self.button(500, "Cancel", self.open_phones)

    def start_server(self):
        import client
        import setup_pc
        self.busy("Starting")
        self.work(lambda: (setup_pc.start(), client.is_running(wait=20), client.status())[1:], self.started)

    def started(self, result):
        running, self.status = result
        if running:
            self.home()
        else:
            self.problem(f"PC Remote did not start. Another program, or another Windows user on this PC, may be using port {client_port()}.")

    def welcome(self):
        self.show("welcome")
        self.picture(120, icon_image(self.px(104)))
        self.text(250, "PC Remote", 34, bold=True)
        self.button(500, "Set up", self.check_network, BLUE, main=True)

    def ask_update(self):
        import setup_pc
        self.show("ask")
        self.picture(120, icon_image(self.px(104)))
        self.text(250, "Update PC Remote", 30, bold=True)
        self.text(300, "Your phones stay paired." if setup_pc.phones_have_own_tokens() else
                  "This version gives every phone a key of its own. So each phone has to pair once more.", 16, MUTED)
        self.button(436, "Update", lambda: self.set_up(then=self.home), BLUE, main=True)
        self.button(500, "Not now", self.no_update)

    def no_update(self):
        self.skip_update = True
        self.home()

    def busy(self, words):
        self.show("busy")
        self.picture(190, icon_image(self.px(84)))
        self.step = self.text(310, words, 20, bold=True)

    def check_network(self):
        import setup_pc
        self.busy("Checking your network")
        self.work(setup_pc.public_network, lambda n: self.set_up() if n is None else self.ask_home(n))

    def ask_home(self, number, yes=None):
        self.show("ask")
        self.text(150, "Is this your home network?", 24, bold=True)
        self.text(204, "Windows treats it as public, so it blocks your phone. PC Remote can mark it as private.\n\n"
                       "Say no in a cafe, school or hotel.", 16, MUTED)
        self.button(436, "Yes, it's my home", lambda: yes() if yes else self.set_up(number), BLUE)
        self.button(500, "No", lambda: self.problem("Open PC Remote again when you are on your home network."))

    def set_up(self, make_private=None, then=None):
        import client
        import setup_pc
        self.busy("Setting up")
        tell = lambda words: self.jobs.put(lambda: self.c.itemconfigure(self.step, text=words))
        self.locked = True

        def job():
            setup_pc.set_up(tell, make_private)
            return client.is_running(wait=20) and client.status()

        def done(status):
            self.status = status or {}
            (then or self.make_code)()
        self.work(job, done)

    def pair(self):
        import setup_pc
        if not setup_pc.is_set_up():
            self.welcome()
            return
        self.busy("Making a code")
        # The network can turn public later, for example after getting a new router
        self.work(lambda: (setup_pc.public_network(), setup_pc.firewall_ready()), self.check_phone_can_connect)

    def check_phone_can_connect(self, result):
        import setup_pc
        number, ready = result

        def allow():
            self.busy("Click Yes when Windows asks")
            self.work(lambda: setup_pc.open_firewall(number), lambda r: self.make_code())
        if number is not None:
            self.ask_home(number, allow)
        elif not ready:
            allow()
        else:
            self.make_code()

    def make_code(self):
        import client
        import pair
        import setup_pc
        self.busy("Making a code")
        self.work(lambda: (setup_pc.start(), pair.new_code(), client.status().get("paired", 0))[1:], self.new_code)

    def new_code(self, result):
        import pair
        made, self.paired_before = result
        self.made_at = time.time()
        self.expires = self.made_at + pair.LIFETIME
        self.code(made)

    def code(self, made):
        import segno
        from PIL import Image
        address, code, new_certificate = made
        self.show("code")
        self.text(30, "Scan with your phone's camera", 21, bold=True)
        rows = [list(r) for r in segno.make(address + "/", error="m").matrix_iter(border=3)]
        qr = Image.new("1", (len(rows), len(rows)), 1)
        qr.putdata([0 if v else 1 for r in rows for v in r])
        side = self.px(248) // len(rows) * len(rows)
        self.picture(78, qr.resize((side, side), Image.NEAREST).convert("RGB"))
        self.text(344, "Follow the steps on your phone, then type", 15, MUTED)
        self.text(368, f"{code[:3]} {code[3:]}", 46, bold=True)
        self.text(438, "Every phone needs the setup steps again, because this PC has a new certificate." if new_certificate
                  else "Both need to be on the same Wi-Fi.", 14, MUTED)
        self.button(506, "Done", self.home)
        self.link(588, "Page won't open?", lambda: self.help(made))

    def help(self, made):
        import certmaker
        self.show("help")
        self.text(60, "Page won't open?", 24, bold=True)
        self.text(116, "Turn off any VPN on the PC and the phone.\n\nDon't use a guest Wi-Fi.\n\n"
                       f"No camera? Type this in Safari, or in Chrome on Android:\n{made[0]}", 16, MUTED)
        self.text(338, "Certificate fingerprint (SHA-256), to compare with the one on your phone", 13, MUTED)
        self.text(382, certmaker.ca_fingerprint(), 13)
        self.button(506, "Back", lambda: self.code(made), main=True)

    def paired(self):
        self.show("paired")
        self.picture(150, icon_image(self.px(104)))
        self.text(290, "Your phone is paired", 26, bold=True)
        self.text(336, "You can close this window. PC Remote keeps running next to the clock.", 16, MUTED)
        self.button(506, "Done", self.root.destroy, BLUE, main=True)

    def no_code(self, why):
        self.show("no code")
        self.text(230, why, 26, bold=True)
        self.button(500, "New code", self.pair, BLUE, main=True)

    def ask_uninstall(self):
        self.show("ask")
        self.text(200, "Uninstall PC Remote?", 26, bold=True)
        self.text(250, "Your phones won't be able to connect anymore.", 16, MUTED)
        self.button(436, "Uninstall", self.uninstall, "#c4302b")
        self.button(500, "Cancel", self.home)

    def uninstall(self):
        import setup_pc
        self.busy("Removing PC Remote")
        self.locked = True
        self.work(setup_pc.uninstall, self.removed)

    def removed(self, clean):
        self.show("removed")
        self.text(150, "PC Remote is removed", 26, bold=True)
        self.text(204, "One last step, on your iPhone: open Settings, General, VPN & Device Management. "
                       "Select PC Remote and remove it.\n\nOn Android, search Settings for User credentials.", 16, MUTED)
        if not clean:
            self.text(370, "The firewall rule named PCRemote is still there, because Windows did not get your permission. "
                           "You can delete it in Windows Defender Firewall, under Inbound Rules.", 14, RED)
        self.button(500, "Close", self.root.destroy, main=True)

    def problem(self, error):
        self.show("problem")
        known = isinstance(error, str) or type(error).__name__ in ("SetupError", "PairError")
        self.text(190, "That didn't work", 26, bold=True)
        if not known:
            write_log(error)
        self.text(242, str(error) if known else "Something unexpected happened. Restart the PC and try again.", 16, MUTED)
        self.button(500, "Back", self.home, main=True)


def main():
    args = sys.argv[1:]
    if "--pcremote" in args:
        import tray
        tray.main()
        return
    import one_window
    import setup_pc
    first = args[0] if args else ""
    version = ".".join(map(str, setup_pc.version(sys.executable)))
    if first == "--update-quietly":
        import updater
        if one_window.claim(version):  # an open window means someone is using it, so the next look tries again
            try:
                updater.install_quietly()
            except Exception as e:
                write_log(e)
        return
    handles = one_window.claim(version, wait=15 if first == "--update" else 0)  # the old window is just closing then
    if not handles and not first and setup_pc.is_update() and not one_window.is_open(version):
        handles = one_window.take_over(version)  # the open window is an older version
    if not handles:
        if one_window.tell(first):
            return
        handles = one_window.claim(version, wait=3)  # it was just closing
    if not handles:
        ctypes.windll.user32.MessageBoxW(None, "PC Remote is already open as administrator. Close that window first.", "PC Remote", 0x40)
        return
    window = Window(first, handles)
    window.root.mainloop()
    setup_pc.delete_moved_program()


if __name__ == "__main__":
    main()

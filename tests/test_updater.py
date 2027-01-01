"""Tests for updates, mostly about files that must never be started. GitHub is always a fake here."""
import hashlib
import importlib
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

APP = str(Path(__file__).resolve().parent.parent / "app")
MINE = ("paths", "client", "setup_pc", "updater")
NEW = b"MZ version 1.8.0"


class UpdaterTests(unittest.TestCase):
    def setUp(self):
        self.data = Path(tempfile.mkdtemp())
        for name in MINE:
            sys.modules.pop(name, None)
            self.addCleanup(sys.modules.pop, name, None)
        with patch.dict(os.environ, {"PCREMOTE_DATA": str(self.data)}), patch.object(sys, "path", [APP, *sys.path]):
            self.u = importlib.import_module("updater")
        u, s = self.u, self.u.setup_pc
        u.FROZEN = s.FROZEN = True
        self.firewall, self.launched, self.asked = True, [], []
        s.is_set_up = lambda: True
        s.firewall_ready = lambda: self.firewall
        s.launch = lambda *args, program=None: self.launched.append((*args, program))
        s.EXE.write_bytes(b"MZ version 1.7.0")

        self.running = self.data / "running.exe"
        self.running.write_bytes(b"MZ version 1.7.0")
        exe = patch.object(sys, "executable", str(self.running))
        exe.start()
        self.addCleanup(exe.stop)

        def version(path):
            name = Path(path).read_bytes().rpartition(b"version ")[2]
            return (*map(int, name.split(b".")), 0) if name[:1].isdigit() else (0, 0, 0, 0)
        s.version = version
        self.file, self.release = NEW, self.make("v1.8.0", NEW)
        u.fetch = self.fetch

    def make(self, tag, file, **more):
        return {"tag_name": tag, "draft": False, "prerelease": False, "assets": [
            {"name": "PC-Remote.exe.sha256", "size": 80, "digest": "sha256:" + "0" * 64},
            {"name": "PC-Remote.exe", "size": len(file), "digest": "sha256:" + hashlib.sha256(file).hexdigest()}], **more}

    def fetch(self, url):
        self.asked.append(url)
        answer = self.release if url == self.u.LATEST else self.file
        if isinstance(answer, Exception):
            raise answer
        return io.BytesIO(answer if isinstance(answer, bytes) else json.dumps(answer).encode())

    def assert_refused(self, message="not the file that was published"):
        with self.assertRaisesRegex(self.u.setup_pc.SetupError, message):
            self.u.download(self.u.check())
        self.assertFalse(self.u.PROGRAM.exists() or self.u.PART.exists())

    # ---- finding ----
    def test_finds_only_a_newer_version(self):
        self.assertEqual(self.u.find().name, "1.8.0")
        for tag in ("v1.7.0", "v1.6.9", "v0.99.0"):
            self.release = self.make(tag, NEW)
            self.assertIsNone(self.u.find(), tag)
        self.release = self.make("v1.10.0", NEW)  # ten is more than eight, also when it is text
        self.assertEqual(self.u.find().number, (1, 10, 0))

    def test_what_is_new_is_only_plain_words(self):
        body = "\ufeff- **Sound** in `Screen`\r\n- \u202eback\x1b[31m\r\n\r\nSHA-256: `00`\r\n- \r\n- " + "x" * 5000
        self.release = self.make("v1.8.0", NEW, body=body)
        self.assertEqual(self.u.find().notes, ["Sound in Screen", "back[31m", "x" * 600])
        self.release = self.make("v1.8.0", NEW, body="- a\n" * 90_000)
        self.assertEqual(len(self.u.find().notes), 40)
        for body in (None, 5, [], {"a": 1}, ""):  # the update itself still works
            self.release = self.make("v1.8.0", NEW, body=body)
            self.assertEqual(self.u.find().notes, [])

    def test_what_is_new_covers_every_skipped_version(self):
        log = self.data / "log.md"
        log.write_text("# Changelog\n\n## 1.10.0\n\n- d\n\n## 1.9.0\n\n- c\n- c2\n\n## 1.8.0\n\n- b\n\n## 1.7.0\n\n- a\n")
        self.u.CHANGELOG = log
        self.assertEqual(self.u.whats_new((1, 7, 0), (1, 9, 0)), [("1.9.0", ["c", "c2"]), ("1.8.0", ["b"])])
        self.assertEqual(self.u.whats_new((1, 9, 0), (1, 9, 0)), [])
        self.assertEqual([v for v, _ in self.u.whats_new((0,), (1, 9, 0))], ["1.9.0", "1.8.0", "1.7.0"])
        log.write_bytes(b"\xff\xfe")
        self.assertEqual(self.u.whats_new((), (9, 9, 9)), [])
        log.unlink()
        self.assertEqual(self.u.whats_new((), (9, 9, 9)), [])

    def test_the_changelog_has_something_to_say_about_its_latest_version(self):
        self.assertTrue(self.u.whats_new((), (99999, 0, 0))[0][1])

    def test_a_version_that_is_just_installing_itself_does_not_offer_itself(self):
        self.running.write_bytes(NEW)
        self.assertIsNone(self.u.find())

    def test_ignores_releases_it_can_not_check(self):
        no_digest = self.make("v1.8.0", NEW)
        no_digest["assets"][1]["digest"] = None
        huge = self.make("v1.8.0", NEW)
        huge["assets"][1]["size"] = 10 ** 12
        for release in (no_digest, huge, self.make("v1.8.0", NEW, prerelease=True), self.make("v1.8.0", NEW, draft=True),
                        self.make("v1.8.0/../../evil", NEW), self.make("v1.8.0-beta", NEW), self.make("v1.8.0", NEW, assets=[]),
                        {}, [], None, b"<html>"):
            self.release = release
            self.assertIsNone(self.u.find())

    def test_no_internet_is_quiet_unless_someone_asks(self):
        self.release = urllib.error.URLError("offline")
        self.assertIsNone(self.u.find())
        with self.assertRaisesRegex(self.u.setup_pc.SetupError, "could not be reached"):
            self.u.check()
        self.release = urllib.error.HTTPError(self.u.LATEST, 404, "", {}, None)
        self.assertIsNone(self.u.check())

    def test_switched_off_means_no_question_to_github(self):
        self.u.set_on(False)
        self.assertIsNone(self.u.find())
        self.assertEqual(self.asked, [])

    def test_switches(self):
        u = self.u
        self.assertEqual((u.is_on(), u.is_automatic()), (True, False))  # nothing is installed without a yes
        u.set_on(False)
        u.set_automatic(True)
        self.assertEqual((u.is_on(), u.is_automatic()), (True, True))
        u.set_on(False)
        self.assertEqual((u.is_on(), u.is_automatic()), (False, False))
        u.set_on(True)
        self.assertEqual((u.is_on(), u.is_automatic()), (True, False))

    # ---- downloading ----
    def test_a_good_download(self):
        told = []
        self.u.download(self.u.check(), told.append)
        self.assertEqual(self.u.PROGRAM.read_bytes(), NEW)
        self.assertEqual(told[-1], 100)
        self.assertEqual(self.asked[-1], "https://github.com/bastam04/pc-remote/releases/download/v1.8.0/PC-Remote.exe")

    def test_a_changed_file_is_never_started(self):
        self.file = NEW.replace(b"MZ", b"XX")
        self.assert_refused()

    def test_a_short_or_endless_file_is_refused(self):
        self.file = NEW[:-3]
        self.assert_refused()
        self.file = NEW + b"x" * 5_000_000
        self.assert_refused()

    def test_an_old_program_under_a_new_number_is_refused(self):
        self.file = b"MZ version 1.2.0"  # a real older version with a known hole, for example
        self.release = self.make("v1.8.0", self.file)
        self.assert_refused()

    def test_lost_connection(self):
        update = self.u.check()
        self.file = ConnectionResetError()
        with self.assertRaisesRegex(self.u.setup_pc.SetupError, "could not be downloaded"):
            self.u.download(update)
        self.assertFalse(self.u.PROGRAM.exists() or self.u.PART.exists())

    def test_only_https_and_only_github(self):
        u = self.u
        for url in ("http://github.com/x", "https://github.com.evil.com/x", "https://evil.com/github.com", "file:///C:/x.exe",
                    "https://github.com@evil.com/x", "https://github.com:8443/x", "https://user.github.io/x"):
            self.assertFalse(u.allowed(url), url)
            with self.assertRaises(urllib.error.URLError):
                u.OnlyGitHub().redirect_request(urllib.request.Request(u.LATEST), None, 302, "", {}, url)
        self.assertTrue(u.allowed("https://release-assets.githubusercontent.com/x?y=z"))

    # ---- automatic updates ----
    def look(self, in_use=False):
        told = []
        answers = iter(in_use if isinstance(in_use, list) else [in_use] * 9)
        return self.u.look(told.append, lambda: next(answers)), [update.name for update in told]

    def test_without_automatic_it_only_tells_once(self):
        self.assertEqual(self.look(), (True, ["1.8.0"]))
        self.assertEqual(self.look(), (True, []))
        self.assertEqual(self.launched, [])

    def test_automatic_installs_when_nobody_uses_it(self):
        self.u.set_automatic(True)
        self.assertEqual(self.look(in_use=True), (False, []))
        self.assertEqual(self.look(in_use=[False, True]), (False, []))  # a phone connected during the download
        self.assertEqual(self.launched, [])
        self.assertEqual(self.look(), (True, []))
        self.assertEqual(self.launched, [("--update-quietly", self.u.PROGRAM)])

    def test_automatic_never_starts_a_bad_file(self):
        self.u.set_automatic(True)
        self.file = NEW.replace(b"MZ", b"XX")
        self.assertEqual(self.look(), (True, []))
        self.assertEqual(self.launched, [])

    def test_automatic_leaves_windows_questions_to_the_user(self):
        self.u.set_automatic(True)
        self.firewall = False
        self.assertEqual(self.look(), (True, ["1.8.0"]))
        self.assertEqual(self.launched, [])

    def test_the_tray_tries_again_after_an_hour_and_then_waits_a_day(self):
        waits, now, looks = [], [1_000_000.0], []

        class Stopped:
            def wait(self, seconds):
                waits.append(seconds)
                now[0] += seconds
                return len(waits) > 30
        self.u.look = lambda *args: looks.append(now[0]) or len(looks) > 1  # the first time it is in use
        with patch.object(self.u.time, "time", lambda: now[0]):
            self.u.watch(Stopped(), None, None)
        self.assertEqual([b - a for a, b in zip(looks, looks[1:])], [3600, self.u.DAY])

    def test_says_once_that_it_was_updated(self):
        self.assertEqual(self.u.just_done(), "")
        self.u.setup_pc.is_update = lambda: True
        self.u.setup_pc.set_up = lambda tell, announce: announce()
        self.u.install_quietly()
        self.assertEqual(self.u.just_done(), "1.7.0")
        self.assertEqual(self.u.just_done(), "")


if __name__ == "__main__":
    unittest.main()

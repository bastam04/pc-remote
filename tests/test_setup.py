"""Tests for setup and uninstall. They use temp folders and a throwaway registry key, and never
touch the firewall, the network settings or a copy of PC Remote that is really running."""
import importlib
import os
import queue
import subprocess
import sys
import tempfile
import unittest
import winreg
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

APP = str(Path(__file__).resolve().parent.parent / "app")
MINE = ("paths", "certmaker", "client", "setup_pc")
KEY = r"Software\PC Remote tests"


class SetupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.data = self.tmp / "O'Brien & Боб" / "PC Remote"
        env = {"PCREMOTE_DATA": str(self.data), "APPDATA": str(self.tmp / "Roaming")}
        for name in MINE:
            sys.modules.pop(name, None)
        with patch.dict(os.environ, env), patch.object(sys, "path", [APP, *sys.path]):
            self.s = importlib.import_module("setup_pc")
            self.s.certmaker = importlib.import_module("certmaker")
        for name in MINE:
            self.addCleanup(sys.modules.pop, name, None)
        s = self.s
        s.RUN_KEY, s.APPS_KEY, s.FROZEN = KEY + r"\Run", KEY + r"\App", True
        (s.PROGRAMS / "Startup").mkdir(parents=True)
        self.rule, self.admin, self.launched = False, [], []
        s.stop = lambda: None
        s.powershell = lambda *a, **k: ""
        s.launch = lambda *a: self.launched.append(a)
        s.client.is_running = lambda wait=0: False
        s.certmaker.local_ip = lambda: "192.168.1.50"
        s.firewall_ready = lambda: self.rule
        s.version = lambda path: (Path(path).read_bytes().count(b"+"),)  # one + is version 1
        s.as_admin = self.as_admin
        self.says_yes = True
        self.exe = self.tmp / "download.exe"
        self.exe.write_bytes(b"program+")
        exe = patch.object(sys, "executable", str(self.exe))
        exe.start()
        self.addCleanup(exe.stop)
        self.popen = MagicMock()
        s.subprocess = SimpleNamespace(Popen=self.popen, list2cmdline=subprocess.list2cmdline)
        self.addCleanup(self.drop_key)

    def as_admin(self, line):
        self.admin.append(line)
        if self.says_yes:
            self.rule = "add rule" in line
        return self.says_yes

    def drop_key(self):
        for k in (r"\Run", r"\App", ""):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, KEY + k)
            except FileNotFoundError:
                pass

    def test_setup_then_uninstall_leaves_only_other_peoples_files(self):
        s, steps = self.s, []
        self.assertFalse(s.is_set_up())
        s.set_up(steps.append)
        self.assertTrue(s.is_set_up())
        self.assertTrue(s.autostart_on())
        self.assertEqual(self.launched, [("--pcremote",)])
        self.assertEqual(s.EXE.read_bytes(), b"program+")
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, s.RUN_KEY) as key:
            self.assertEqual(winreg.QueryValueEx(key, "PC Remote")[0], f'"{s.EXE}" --pcremote')
        (self.data / "thesis.docx").write_text("mine")
        for name in ("PC-Remote-update.exe", "PC-Remote-update.part", "updates-off", "updates-automatic", "update-told", "update-done"):
            (self.data / name).write_text("x")
        self.assertTrue(s.uninstall())
        self.assertFalse(s.autostart_on())
        left = sorted(p.name for p in self.data.rglob("*"))
        self.assertEqual(left, ["thesis.docx"])

    def test_saying_no_to_windows_stops_with_a_clear_message(self):
        self.says_yes = False
        with self.assertRaisesRegex(self.s.SetupError, "click Yes"):
            self.s.set_up(lambda text: None)
        self.assertEqual(self.launched, [])
        self.assertFalse(self.s.is_set_up())  # so the window offers setup again
        self.says_yes = True
        self.s.set_up(lambda text: None)
        self.assertTrue(self.s.is_set_up())

    def test_a_full_disk_during_an_update_keeps_the_old_version(self):
        s = self.s
        s.set_up(lambda text: None)

        def full(source, target):
            Path(target).write_bytes(b"x")
            raise OSError(28, "No space left on device")
        self.launched.clear()
        with patch.object(s.shutil, "copyfile", full), patch.object(s.time, "sleep"), self.assertRaises(s.SetupError):
            s.set_up(lambda text: None)
        self.assertEqual(s.EXE.read_bytes(), b"program+")
        self.assertEqual(self.launched, [("--pcremote",)])

    def test_uninstall_works_when_temp_is_on_another_drive(self):
        s, replace = self.s, os.replace
        s.set_up(lambda text: None)

        def move(source, target):
            if Path(target).parent != s.DATA:
                raise OSError(17, "The system cannot move the file to a different disk drive")
            replace(source, target)
        real = Path.unlink
        in_use = lambda path, **k: (_ for _ in ()).throw(PermissionError()) if path == s.EXE else real(path, **k)
        with patch.object(s.os, "replace", move), patch.object(Path, "unlink", in_use):
            self.assertTrue(s.uninstall())
        self.assertFalse(s.EXE.exists())
        self.assertEqual(s.moved.parent, s.DATA)

    def test_shortcut_works_for_any_name(self):
        for name in ("plain", "O’Brien & 50%", "Боб 山田"):
            link = self.tmp / f"{name}.lnk"
            target = self.tmp / f"{name}.exe"
            target.write_bytes(b"program")
            self.s.make_shortcut(link, target)
            self.assertIn(target.name.encode("utf-16-le"), link.read_bytes())

    def test_setting_up_again_keeps_the_token_and_does_not_ask_twice(self):
        self.s.set_up(lambda text: None)
        token = self.s.certmaker.TOKEN_FILE.read_text()
        self.s.set_up(lambda text: None)
        self.assertEqual(self.s.certmaker.TOKEN_FILE.read_text(), token)
        self.assertEqual(len(self.admin), 1)

    def test_upgrade_from_the_bat_version_keeps_the_phone_trusted(self):
        s = self.s
        s.certmaker.prepare()
        for name in ("server.py", "tray.py", "index.html"):
            (self.data / name).write_text("old")
        token, ca = s.certmaker.TOKEN_FILE.read_text(), s.certmaker.ca_der()
        self.assertFalse(s.is_set_up())
        s.set_up(lambda text: None)
        self.assertEqual(s.certmaker.ca_der(), ca)
        self.assertNotEqual(s.certmaker.TOKEN_FILE.read_text(), token)  # all phones shared it, so it must stop working
        self.assertFalse(list(self.data.glob("*.py")) + list(self.data.glob("*.html")))

    def test_a_different_version_is_offered_as_an_update(self):
        s = self.s
        self.assertFalse(s.is_update())  # nothing is installed yet
        s.set_up(lambda text: None)
        self.assertFalse(s.is_update())  # the same version
        self.exe.write_bytes(b"older program")
        self.assertFalse(s.is_update())
        self.exe.write_bytes(b"newer program++")
        self.assertTrue(s.is_update())
        s.set_autostart(False)
        token = s.certmaker.TOKEN_FILE.read_text()
        s.set_up(lambda text: None)
        self.assertEqual(s.EXE.read_bytes(), b"newer program++")
        self.assertFalse(s.autostart_on())  # an update keeps the choice
        self.assertEqual(s.certmaker.TOKEN_FILE.read_text(), token)
        self.assertFalse(s.is_update())

    def test_only_one_window(self):
        with patch.object(sys, "path", [APP, *sys.path]):
            w = importlib.import_module("one_window")
        self.addCleanup(sys.modules.pop, "one_window", None)
        self.assertFalse(w.tell("open"))
        self.assertTrue(w.claim_server(wait=0))
        self.assertFalse(w.claim_server(wait=0))
        with patch.object(w.kernel32, "CreateEventW", return_value=None):  # an administrator's window has it
            self.assertIsNone(w.claim())
        first, heard = w.claim("1.0"), queue.Queue()
        self.assertTrue(w.is_open("1.0"))
        self.assertFalse(w.is_open("1.1"))
        self.assertTrue(first)
        self.assertIsNone(w.claim())
        w.listen(first, heard.put)
        for sent, got in (("--pair", "--pair"), ("", "open"), ("close", "close")):
            self.assertTrue(w.tell(sent))
            self.assertEqual(heard.get(timeout=5), got)

    def test_firewall_rule_is_narrow(self):
        self.s.open_firewall()
        self.assertIn("profile=private remoteip=localsubnet", self.admin[0])
        self.assertNotIn("Set-NetConnectionProfile", self.admin[0])

    def test_uninstall_says_when_the_firewall_rule_stays(self):
        self.s.set_up(lambda text: None)
        self.says_yes = False
        self.assertFalse(self.s.uninstall())


if __name__ == "__main__":
    unittest.main()

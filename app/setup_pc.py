"""Everything PC Remote changes on this PC, and how it is undone."""
import ctypes
import os
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
import winreg
from ctypes import wintypes
from pathlib import Path

import client
from paths import DATA, FROZEN, HERE, SERVER_CERT

NAME = "PC Remote"
EXE = DATA / "PC Remote.exe"
NEW = DATA / "PC Remote.exe.new"
UPDATE = DATA / "PC-Remote-update.exe"  # a newer version that updater.py downloaded and checked
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APPS_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\PC Remote"
PROGRAMS = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs"
SYSTEM = Path(os.environ["SystemRoot"]) / "System32"
QUIET = 0x08000000  # no console window
DONE = DATA / "setup-done"  # made last, so a setup that stopped halfway starts over
moved = None  # where uninstall put the running program

# The only files that are ever deleted. OLD is from versions that used .bat files.
FILES = """setup-done screen-on sign-place phones.json phones.json.new token.txt pair.json pair.json.new server.log server.old.log updates-off updates-automatic update-told update-done PC-Remote-update.part allowed_hosts.txt certs/ca.crt certs/server.crt
certs/server.key certs/server.new certs/ca.crt.new certs/server.crt.new""".split()
OLD = "server.py client.py certmaker.py pair.py tray.py autostart.py index.html setup.html requirements.txt".split()


class SetupError(Exception):
    """Something the user can fix. The message says how."""


def powershell(script, timeout=30):
    """Returns what it printed. $env:PCR_EXE is the installed program, so no path has to be quoted."""
    try:
        r = subprocess.run([str(SYSTEM / "WindowsPowerShell/v1.0/powershell.exe"), "-NoProfile", "-Command", script],
                           capture_output=True, text=True, timeout=timeout, creationflags=QUIET,
                           env=dict(os.environ, PCR_EXE=str(EXE)))
        return r.stdout.strip()
    except subprocess.TimeoutExpired:
        return ""


# ---- starting and stopping ----
def command(*args):
    """How to run this program again. Uses the installed copy when there is one."""
    if FROZEN:
        return [str(EXE if EXE.exists() else sys.executable), *args]
    windowless = Path(sys.executable).with_name("pythonw.exe")
    return [str(windowless if windowless.exists() else sys.executable), str(HERE / "launcher.py"), *args]


def launch(*args, program=None):
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")  # or the .exe would share our temp files
    subprocess.Popen([str(program), *args] if program else command(*args), env=env, cwd=tempfile.gettempdir(), close_fds=True,
                     creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)


def start():
    if not client.is_running():
        launch("--pcremote")


def stop():
    """Ask it to quit. Older versions can't be asked, so end those."""
    if client.ask_to_quit():
        for _ in range(20):
            if not client.is_running():
                break
            time.sleep(0.25)
    # This also ends windows of the installed copy, which would keep its file in use. Never this program itself.
    powershell(f"$me=@($PID,{os.getpid()},{os.getppid()}); "
               "(Get-CimInstance Win32_Process).Where({ $_.ProcessId -notin $me -and "
               "($_.ExecutablePath -eq $env:PCR_EXE -or ($_.Name -like 'python*' -and "
               "($_.CommandLine -like '*tray.py* --pcremote*' -or $_.CommandLine -like '*launcher.py* --pcremote*'))) })"
               ".ForEach({ Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue })")


# ---- start at login ----
def set_autostart(on):
    startup = PROGRAMS / "Startup"  # older versions used shortcuts here
    for old in ("PC Remote.lnk", "PCRemote.lnk", "start_hidden.vbs", "start_hidden.lnk"):
        (startup / old).unlink(missing_ok=True)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if on:
            winreg.SetValueEx(key, NAME, 0, winreg.REG_SZ, subprocess.list2cmdline(command("--pcremote")))
        else:
            try:
                winreg.DeleteValue(key, NAME)
            except FileNotFoundError:
                pass


def autostart_on():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return bool(winreg.QueryValueEx(key, NAME)[0])
    except FileNotFoundError:
        return False


# ---- firewall ----
class ShellExecuteInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
                ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                ("dwHotKey", wintypes.DWORD), ("hIcon", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]


def as_admin(line):
    """Run one fixed command line as administrator. PC Remote itself never runs as administrator."""
    info = ShellExecuteInfo(cbSize=ctypes.sizeof(ShellExecuteInfo), fMask=0x40, lpVerb="runas",
                            lpFile=str(SYSTEM / "cmd.exe"), lpParameters="/c " + line, lpDirectory=str(SYSTEM), nShow=0)
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(info)):
        return False  # the user clicked No
    kernel = ctypes.windll.kernel32
    handle = wintypes.HANDLE(info.hProcess)
    kernel.WaitForSingleObject(handle, 60_000)
    kernel.CloseHandle(handle)
    return True


def firewall_ready():
    r = subprocess.run([str(SYSTEM / "netsh.exe"), "advfirewall", "firewall", "show", "rule", "name=PCRemote"],
                       capture_output=True, text=True, errors="replace", creationflags=QUIET)
    return str(client.HTTPS_PORT) in r.stdout and str(client.SETUP_PORT) in r.stdout


def public_network():
    """The number of the current network if Windows treats it as public, which blocks phones. Otherwise None."""
    out = powershell("$i=(Get-NetRoute -DestinationPrefix 0.0.0.0/0 -ErrorAction SilentlyContinue | "
                     "Sort-Object { $_.RouteMetric + $_.InterfaceMetric } | Select-Object -First 1).InterfaceIndex; "
                     "if ($i) { (Get-NetConnectionProfile -InterfaceIndex $i | Where-Object NetworkCategory -eq Public).InterfaceIndex }")
    return int(out) if out.isdigit() else None


def open_firewall(make_private=None):
    line = ("netsh advfirewall firewall delete rule name=PCRemote & netsh advfirewall firewall add rule name=PCRemote "
            f"dir=in action=allow protocol=TCP localport={client.SETUP_PORT},{client.HTTPS_PORT} profile=private remoteip=localsubnet")
    if make_private is not None:
        line += (" & WindowsPowerShell\\v1.0\\powershell.exe -NoProfile -Command Set-NetConnectionProfile "
                 f"-InterfaceIndex {int(make_private)} -NetworkCategory Private")
    as_admin(line)
    if not firewall_ready() or (make_private is not None and public_network() is not None):
        raise SetupError("Windows did not get your permission, so your phone can't connect yet. "
                         "Try again, and click Yes when Windows asks.")


# ---- setup and uninstall ----
def is_set_up():
    return DONE.exists() and SERVER_CERT.exists() and (EXE.exists() or not FROZEN)


def is_update():
    """True if this program is newer than the installed one."""
    return FROZEN and is_set_up() and version(sys.executable) > version(EXE)


def phones_have_own_tokens():
    """False for an installed version up to 1.5, where all phones shared one token."""
    return (DATA / "phones.json").exists()


def version(path):
    """The version number inside an .exe, like (1, 0, 2, 0)."""
    api = ctypes.windll.version
    size = api.GetFileVersionInfoSizeW(str(path), None)
    data, info, length = ctypes.create_string_buffer(size), ctypes.POINTER(wintypes.DWORD)(), wintypes.UINT()
    if not size or not api.GetFileVersionInfoW(str(path), 0, size, data) or \
            not api.VerQueryValueW(data, "\\", ctypes.byref(info), ctypes.byref(length)):
        return (0, 0, 0, 0)
    return (info[2] >> 16, info[2] & 0xFFFF, info[3] >> 16, info[3] & 0xFFFF)


def set_up(tell, make_private=None, announce=None):
    """Do everything. tell(text) reports the current step. announce() runs right before the start."""
    updating = is_set_up()
    try:
        set_up_steps(tell, make_private, start_at_login=not updating or autostart_on(), announce=announce)
    except Exception:
        if updating:
            start()  # the old version still works, so don't leave the user without it
        raise


def set_up_steps(tell, make_private, start_at_login, announce=None):
    tell("Copying PC Remote")
    stop()
    DATA.mkdir(parents=True, exist_ok=True)
    if FROZEN and Path(sys.executable).resolve() != EXE.resolve():
        copy_program()
        delete_old_version()
    tell("Making a certificate")
    import certmaker  # slow to load, and only needed here
    certmaker.prepare(upgrade=True)
    tell("Click Yes when Windows asks")
    if make_private is not None or not firewall_ready():
        open_firewall(make_private)
    tell("Starting")
    set_autostart(start_at_login)
    if FROZEN:
        add_to_windows()
    DONE.touch()
    if announce:
        announce()
    start()


def copy_program():
    for _ in range(20):  # Windows can keep the old file in use for a moment after it is closed
        try:
            # Copied next to it first, so a full disk can't leave half a program. copyfile also
            # leaves the "downloaded from the internet" mark behind.
            shutil.copyfile(sys.executable, NEW)
            os.replace(NEW, EXE)
            return
        except OSError:
            time.sleep(0.25)
    raise SetupError("The files could not be copied. Restart the PC, then try again.")


def add_to_windows():
    """A Start menu entry, and an entry in Settings > Apps so it can be removed like any other app."""
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, APPS_KEY) as key:
        for name, value in (("DisplayName", NAME), ("DisplayIcon", str(EXE)), ("Publisher", NAME),
                            ("InstallLocation", str(DATA)), ("UninstallString", f'"{EXE}" --uninstall')):
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
        for name in ("NoModify", "NoRepair"):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, 1)
    make_shortcut(PROGRAMS / "PC Remote.lnk", EXE)


def make_shortcut(link, target):
    """Uses the Windows shell directly, because the usual script way fails for some non-English user names."""
    ole = ctypes.OleDLL("ole32")
    guid = lambda text: (ctypes.c_char * 16).from_buffer_copy(uuid.UUID(text).bytes_le)
    call = lambda obj, index, *types: ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *types)(
        ctypes.cast(ctypes.cast(obj, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))[index])
    release = lambda obj: ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(
        ctypes.cast(ctypes.cast(obj, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))[2])(obj)
    ole.CoInitialize(None)
    try:
        shell, file = ctypes.c_void_p(), ctypes.c_void_p()
        ole.CoCreateInstance(guid("00021401-0000-0000-C000-000000000046"), None, 1,
                             guid("000214F9-0000-0000-C000-000000000046"), ctypes.byref(shell))
        call(shell, 20, wintypes.LPCWSTR)(shell, str(target))  # IShellLinkW.SetPath
        call(shell, 0, ctypes.c_void_p, ctypes.c_void_p)(
            shell, guid("0000010B-0000-0000-C000-000000000046"), ctypes.byref(file))  # ask for IPersistFile
        call(file, 6, wintypes.LPCWSTR, wintypes.BOOL)(file, str(link), True)  # Save
        release(file)
        release(shell)
    except OSError:
        pass  # only the Start menu entry is missing then
    finally:
        ole.CoUninitialize()


def uninstall():
    """Undo set_up. Returns False if the firewall rule is still there."""
    stop()
    set_autostart(False)
    (PROGRAMS / "PC Remote.lnk").unlink(missing_ok=True)
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, APPS_KEY)
    except FileNotFoundError:
        pass
    if firewall_ready():
        as_admin("netsh advfirewall firewall delete rule name=PCRemote")
    clean = not firewall_ready()
    delete_files()
    return clean


def remove(names, folder):
    for name in names:
        try:
            (DATA / name).unlink(missing_ok=True)
        except OSError:
            pass
    try:
        (DATA / folder).rmdir()  # only works when it is empty
    except OSError:
        pass


def delete_old_version():
    remove(OLD + [f"__pycache__/{f.name}" for f in (DATA / "__pycache__").glob("*.pyc")], "__pycache__")


def delete_files():
    remove(FILES, "certs")
    if FROZEN:
        delete_old_version()
        move_program_out()
        try:
            DATA.rmdir()  # only works when nothing else is in it
        except OSError:
            pass


def move_program_out():
    """Windows can't delete a running program, but it can move it. So it goes to the temp folder first."""
    global moved
    NEW.unlink(missing_ok=True)
    for program in (EXE, UPDATE):  # right after an update, the window still runs from the downloaded file
        try:
            program.unlink(missing_ok=True)
        except OSError:
            name = f"pcremote-removed-{os.getpid()}.exe"
            try:
                moved = Path(tempfile.gettempdir()) / name
                os.replace(program, moved)
            except OSError:  # the temp folder is on another drive
                moved = DATA / name
                os.replace(program, moved)


def delete_moved_program():
    """Called when the window closes. A hidden command deletes the file once this program has ended."""
    if moved:
        subprocess.Popen(f'"{SYSTEM / "cmd.exe"}" /d /c for /l %i in (1,1,20) do '
                         f'(del /f /q "{moved}" & rmdir "{DATA}" & ping -n 2 127.0.0.1 >nul)',
                         cwd=tempfile.gettempdir(), creationflags=QUIET, close_fds=True)

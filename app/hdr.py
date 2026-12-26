"""Takes the picture of a monitor that is in HDR mode.

The usual way to take a picture (GDI) cuts off everything brighter than 80 nits, so HDR video and games
come out far too bright, and orange turns yellow. Here Windows hands over the full range instead (desktop
duplication), and the graphics card turns it into normal colors: what is as bright as normal white or
darker stays exactly as it is, and brighter parts keep their color. Nothing is saved.
"""
import ctypes
import os
import threading
import time
from ctypes import wintypes

from com import Guid, call, release

FLOAT16, BGRA8 = 10, 87        # DXGI picture formats
I_FACTORY, I_OUTPUT5 = "770aae78-f26f-4dba-a829-253c83d1b387", "80a07424-ab52-42eb-833c-0c42fd282d98"
I_TEXTURE = "6f15aaf2-d208-4e89-9ab4-489535d34f9c"
# Always the files that belong to Windows. Without the full path, the build packs copies that other programs left on the PC
SYSTEM = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "")
NOTHING_NEW = "0x887A0027"     # the monitor shows the same as before
LOOK_AGAIN = 1                 # seconds between two looks at the HDR switch of Windows
REST = 5                       # seconds with the usual way after this one failed
SOON, TRIES = .25, 8           # but after it worked, it is tried again this soon, and this many times
UNUSED = 3                     # seconds until a monitor nobody looks at is let go

SHADER = b"""
Texture2D<float4> desk : register(t0);
cbuffer box : register(b0) { uint2 from; uint2 to; float white; uint turned; };

float4 corners(uint i : SV_VertexID) : SV_Position { return float4(i == 1 ? 3 : -1, i == 2 ? -3 : 1, 0, 1); }

float3 look(int2 p) {
    if (turned == 2) p = int2(p.y, from.x - 1 - p.x);
    if (turned == 3) p = int2(from.x - 1 - p.x, from.y - 1 - p.y);
    if (turned == 4) p = int2(from.y - 1 - p.y, p.x);
    float3 c = clamp(desk.Load(int3(p, 0)).rgb, 0, 65504) / white;
    float most = max(c.r, max(c.g, c.b));
    if (most > 1) c = lerp(c / most, 1, .2 * (1 - 1 / most));      // too bright for the phone: keep the color, a little paler
    return c <= .0031308 ? c * 12.92 : 1.055 * pow(abs(c), 1 / 2.4) - .055;
}

float4 paint(float4 at : SV_Position) : SV_Target {
    float2 k = float2(from) / to, a = floor(at.xy) * k, b = min(a + k, from);
    float3 sum = 0; float all = 0;
    [loop] for (int y = (int)a.y; y < b.y - .001; y++)             // the average of everything under this pixel
        [loop] for (int x = (int)a.x; x < b.x - .001; x++) {
            float part = (min(x + 1, b.x) - max(x, a.x)) * (min(y + 1, b.y) - max(y, a.y));
            sum += look(int2(x, y)) * part; all += part;
        }
    return float4(sum / all, 1);
}
"""


# ---- which monitors are in HDR mode ----
class Header(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("size", wintypes.DWORD), ("adapter", ctypes.c_byte * 8), ("id", wintypes.DWORD)]


class SourceName(ctypes.Structure):
    _fields_ = [("header", Header), ("name", wintypes.WCHAR * 32)]


class ColorInfo(ctypes.Structure):     # Windows 10 and 11
    _fields_ = [("header", Header), ("flags", wintypes.DWORD), ("encoding", wintypes.DWORD), ("bits", wintypes.DWORD)]


class ColorInfo2(ctypes.Structure):    # Windows 11 24H2 and later
    _fields_ = ColorInfo._fields_ + [("mode", wintypes.DWORD)]


class WhiteLevel(ctypes.Structure):
    _fields_ = [("header", Header), ("level", wintypes.ULONG)]


class Path(ctypes.Structure):
    _fields_ = [("source_adapter", ctypes.c_byte * 8), ("source", wintypes.DWORD), ("rest", wintypes.DWORD * 2),
                ("target_adapter", ctypes.c_byte * 8), ("target", wintypes.DWORD), ("more", wintypes.DWORD * 10)]


def ask(kind, number, adapter, which):
    info = kind()
    info.header = Header(number, ctypes.sizeof(kind), adapter, which)
    return info if ctypes.windll.user32.DisplayConfigGetDeviceInfo(ctypes.byref(info)) == 0 else None


def white_levels():
    """{"\\\\.\\DISPLAY1": 4.25} for each monitor in HDR mode: how much brighter than 80 nits its normal white is."""
    user32, count, modes = ctypes.windll.user32, ctypes.c_uint32(), ctypes.c_uint32()
    for again in range(3):
        if user32.GetDisplayConfigBufferSizes(2, ctypes.byref(count), ctypes.byref(modes)):
            return {}
        paths, other = (Path * count.value)(), (ctypes.c_byte * (64 * modes.value))()
        bad = user32.QueryDisplayConfig(2, ctypes.byref(count), paths, ctypes.byref(modes), other, None)
        if bad != 122:  # 122: a monitor was plugged in between the two questions
            break
    if bad:
        return {}
    found = {}
    for p in paths[:count.value]:
        new = ask(ColorInfo2, 15, p.target_adapter, p.target)
        old = None if new else ask(ColorInfo, 9, p.target_adapter, p.target)
        # The older question also says yes for wide color without HDR, which has its own flag
        if not (new and new.mode == 2 or old and old.flags & 2 and not old.flags & 4):
            continue
        name, white = ask(SourceName, 1, p.source_adapter, p.source), ask(WhiteLevel, 11, p.target_adapter, p.target)
        if name:
            found[name.name] = white.level / 1000 if white and white.level else 1.0
    return found


# ---- the picture ----
class OutputDesc(ctypes.Structure):
    _fields_ = [("name", wintypes.WCHAR * 32), ("place", wintypes.RECT), ("attached", wintypes.BOOL),
                ("rotation", ctypes.c_uint), ("monitor", wintypes.HANDLE)]


class TextureDesc(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint) for n in ("width", "height", "mips", "layers", "format", "samples", "quality", "usage", "bind", "cpu", "misc")]


class FrameInfo(ctypes.Structure):
    _fields_ = [("presented", ctypes.c_longlong), ("mouse", ctypes.c_longlong), ("frames", ctypes.c_uint), ("rects", ctypes.c_int),
                ("protected", ctypes.c_int), ("pointer", ctypes.c_int * 3), ("metadata", ctypes.c_uint), ("shape", ctypes.c_uint)]


class BufferDesc(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint) for n in ("size", "usage", "bind", "cpu", "misc", "stride")]


class Box(ctypes.Structure):
    _fields_ = [("from_", ctypes.c_uint * 2), ("to", ctypes.c_uint * 2), ("white", ctypes.c_float), ("turned", ctypes.c_uint), ("fill", ctypes.c_uint * 2)]


class Mapped(ctypes.Structure):
    _fields_ = [("data", ctypes.c_void_p), ("row", ctypes.c_uint), ("depth", ctypes.c_uint)]


class Viewport(ctypes.Structure):
    _fields_ = [(n, ctypes.c_float) for n in ("x", "y", "width", "height", "near", "far")]


U = ctypes.c_uint


def compiled(start, kind):
    code, words = ctypes.c_void_p(), ctypes.c_void_p()
    compiler = ctypes.WinDLL(SYSTEM + "d3dcompiler_47.dll")
    compiler.D3DCompile.argtypes = [ctypes.c_char_p, ctypes.c_size_t, *[ctypes.c_void_p] * 3, ctypes.c_char_p, ctypes.c_char_p, U, U, ctypes.c_void_p, ctypes.c_void_p]
    bad = compiler.D3DCompile(SHADER, len(SHADER), None, None, None, start, kind, 0, 0, ctypes.byref(code), ctypes.byref(words))
    release(words)
    if bad:
        raise OSError("the shader does not compile")
    try:
        size = call(code, 4, result=ctypes.c_size_t)
        return ctypes.string_at(call(code, 3, result=ctypes.c_void_p), size)
    finally:
        release(code)


class Painter:
    """The part on the graphics card that makes a small normal picture from a big HDR one."""

    def __init__(self, adapter=None, software=False):
        self.kept, self.sized, self.size = [], [], None
        self.device, self.context = self.keep(), self.keep()
        try:
            make = ctypes.WinDLL(SYSTEM + "d3d11.dll").D3D11CreateDevice
            make.argtypes = [ctypes.c_void_p, U, ctypes.c_void_p, U, ctypes.c_void_p, U, U, *[ctypes.c_void_p] * 3]
            bad = make(adapter, 0 if adapter else 5 if software else 1, None, 0x20, None, 0, 7, ctypes.byref(self.device), None, ctypes.byref(self.context))
            if bad:
                raise OSError(f"0x{bad & 0xFFFFFFFF:08X}")
            size_t, (corners, paint) = ctypes.c_size_t, (compiled(b"corners", b"vs_4_0"), compiled(b"paint", b"ps_4_0"))
            self.corners, self.paint, self.box = self.keep(), self.keep(), self.keep()
            call(self.device, 12, corners, size_t(len(corners)), None, ctypes.byref(self.corners))
            call(self.device, 15, paint, size_t(len(paint)), None, ctypes.byref(self.paint))
            call(self.device, 3, ctypes.byref(BufferDesc(ctypes.sizeof(Box), 0, 4)), None, ctypes.byref(self.box))
        except BaseException:
            self.close()
            raise

    def keep(self):
        self.kept.append(ctypes.c_void_p())
        return self.kept[-1]

    def texture(self, w, h, format, usage, bind, cpu, data=None):
        made = ctypes.c_void_p()
        call(self.device, 5, ctypes.byref(TextureDesc(w, h, 1, 1, format, 1, 0, usage, bind, cpu, 0)), data, ctypes.byref(made))
        return made

    def view(self, texture):
        made = ctypes.c_void_p()
        call(self.device, 7, texture, None, ctypes.byref(made))
        return made

    def copy(self, to, source):
        call(self.context, 47, to, source, result=None)

    def draw(self, view, desk, to, white, turned):
        """The BGRX bytes of the picture. desk is the size of the monitor as people see it, and to the size of the picture."""
        c, none = self.context, ctypes.c_void_p()
        if to != self.size:
            for thing in self.sized:
                release(thing)
            self.sized, self.size = [], None
            target = self.texture(*to, BGRA8, 0, 0x20, 0)
            self.sized = [target, ctypes.c_void_p()]
            call(self.device, 9, target, None, ctypes.byref(self.sized[1]))
            self.sized.append(self.texture(*to, BGRA8, 3, 0, 0x20000))
            self.size = to
        target, target_view, staging = self.sized
        box = Box((U * 2)(*desk), (U * 2)(*to), white, turned)
        call(c, 48, self.box, U(0), None, ctypes.byref(box), U(0), U(0), result=None)
        call(c, 33, U(1), ctypes.byref(target_view), None, result=None)
        call(c, 44, U(1), ctypes.byref(Viewport(0, 0, *to, 0, 1)), result=None)
        call(c, 24, U(4), result=None)
        call(c, 11, self.corners, None, U(0), result=None)
        call(c, 9, self.paint, None, U(0), result=None)
        call(c, 16, U(0), U(1), ctypes.byref(self.box), result=None)
        call(c, 8, U(0), U(1), ctypes.byref(view), result=None)
        call(c, 13, U(3), U(0), result=None)
        call(c, 8, U(0), U(1), ctypes.byref(none), result=None)
        self.copy(staging, target)
        got = Mapped()
        call(c, 14, staging, U(0), U(1), U(0), ctypes.byref(got))
        try:
            w, h = to
            if got.row == w * 4:
                return ctypes.string_at(got.data, w * h * 4)
            return b"".join(ctypes.string_at(got.data + y * got.row, w * 4) for y in range(h))
        finally:
            call(c, 15, staging, U(0), result=None)

    def close(self):
        for thing in reversed(self.kept + self.sized):
            release(thing)
        self.kept, self.sized, self.size = [], [], None


class Monitor:
    """One HDR monitor. Windows tells us when its picture changed, and we keep the last one on the graphics card."""

    def __init__(self, name):
        self.painter = None
        self.feed = self.latest = self.latest_view = ctypes.c_void_p()
        factory, adapter, output, output5 = [ctypes.c_void_p() for _ in range(4)]
        try:
            make = ctypes.WinDLL(SYSTEM + "dxgi.dll").CreateDXGIFactory1
            if make(ctypes.byref(Guid(I_FACTORY)), ctypes.byref(factory)):
                raise OSError("no DXGI")
            desc = self.find(name, factory, adapter, output)
            self.turned = desc.rotation
            self.painter = Painter(adapter)
            call(output, 0, ctypes.byref(Guid(I_OUTPUT5)), ctypes.byref(output5))
            self.feed = ctypes.c_void_p()
            call(output5, 26, self.painter.device, U(0), U(1), ctypes.byref(U(FLOAT16)), ctypes.byref(self.feed))
            self.fresh(500)
            if not self.latest:
                raise OSError("no picture came")
        except BaseException:
            self.close()
            raise
        finally:
            for thing in (output5, output, adapter, factory):
                release(thing)

    @staticmethod
    def find(name, factory, adapter, output):
        """Put the monitor and its graphics card into adapter and output. Raises OSError when there is none."""
        for a in range(16):
            call(factory, 7, U(a), ctypes.byref(adapter))  # raises after the last one
            for o in range(16):
                try:
                    call(adapter, 7, U(o), ctypes.byref(output))
                except OSError:
                    break
                desc = OutputDesc()
                call(output, 7, ctypes.byref(desc))
                if desc.name == name:
                    return desc
                release(output)
            release(adapter)
        raise OSError("no such monitor")

    def fresh(self, patience=0):
        """Get the newest picture if there is one. The first one can need a moment."""
        end = time.monotonic() + patience / 1000
        while True:
            info, found, texture = FrameInfo(), ctypes.c_void_p(), ctypes.c_void_p()
            try:
                call(self.feed, 8, U(50 if patience else 0), ctypes.byref(info), ctypes.byref(found))
            except OSError as e:
                if str(e) != NOTHING_NEW:
                    raise
            else:
                try:
                    if info.presented:  # else only the mouse moved, and the picture can be empty
                        call(found, 0, ctypes.byref(Guid(I_TEXTURE)), ctypes.byref(texture))
                        if not self.latest:
                            desc = TextureDesc()
                            call(texture, 10, ctypes.byref(desc), result=None)
                            self.latest = self.painter.texture(desc.width, desc.height, desc.format, 0, 8, 0)
                            self.latest_view = self.painter.view(self.latest)
                        self.painter.copy(self.latest, texture)
                finally:
                    release(texture)
                    release(found)
                    call(self.feed, 14)
            if self.latest or time.monotonic() >= end:
                return

    def grab(self, desk, to, white):
        self.fresh()
        return self.painter.draw(self.latest_view, desk, to, white, self.turned)

    def close(self):
        for thing in (self.feed, self.latest_view, self.latest):
            release(thing)
        if self.painter:
            self.painter.close()


lock = threading.Lock()  # one at a time, because the graphics card's to do list is shared
open_monitors = {}       # name -> Monitor
used = {}                # name -> when its last picture was taken
failed = {}              # name -> (when to try again, how many quick tries are left)
levels, looked = {}, -LOOK_AGAIN


def white_of(name, now=False):
    """How bright normal white is on this monitor (1 is 80 nits), or None when it is not in HDR mode."""
    global levels, looked
    if now or time.monotonic() - looked >= LOOK_AGAIN:
        looked, levels = time.monotonic(), white_levels()
    return levels.get(name)


def let_go(name):
    monitor = open_monitors.pop(name, None)
    if monitor:
        monitor.close()


def grab(name, desk, to):
    """The picture of an HDR monitor as BGRX bytes, or None when the usual way must be used."""
    white = white_of(name)
    if white is None and not open_monitors:
        return None  # nothing to do with HDR, so no need to wait for others
    with lock:
        now = time.monotonic()
        for other in [n for n in open_monitors if n != name and now - used[n] > UNUSED]:
            let_go(other)
        if white is None:
            let_go(name)
            return None
        again_at, tries = failed.get(name, (0, 0))
        if now < again_at:
            return None
        used[name] = now
        if name in open_monitors:
            try:
                return open_monitors[name].grab(desk, to, white)
            except OSError:  # normal after a change of size or of HDR, a full screen game or the lock screen
                let_go(name)
                tries = TRIES
                white = white_of(name, now=True)
                if white is None:
                    return None
        try:
            open_monitors[name] = Monitor(name)
            picture = open_monitors[name].grab(desk, to, white)
            failed.pop(name, None)
            return picture
        except OSError as e:
            let_go(name)
            if name not in failed:
                print(f"[screen] can't read the HDR picture: {e}", flush=True)
            failed[name] = time.monotonic() + (SOON if tries else REST), max(0, tries - 1)
            return None


def close():
    """Let go of the graphics card. The next picture opens everything again."""
    with lock:
        for name in list(open_monitors):
            let_go(name)

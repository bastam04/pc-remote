"""Calls Windows objects (COM) without any extra package. Used for the sound and for HDR monitors."""
import ctypes
import uuid


class Guid(ctypes.Structure):
    _fields_ = [("bytes", ctypes.c_ubyte * 16)]

    def __init__(self, text):
        super().__init__((ctypes.c_ubyte * 16)(*uuid.UUID(text).bytes_le))


def call(thing, number, *args, result=ctypes.c_long):
    """Call one function of a Windows object by its place in the object's table. Raises OSError when it fails."""
    table = ctypes.cast(thing, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    simple = [isinstance(a, ctypes._SimpleCData) for a in args]
    kinds = [type(a) if s else ctypes.c_void_p for a, s in zip(args, simple)]
    values = [a if s or a is None else ctypes.cast(a, ctypes.c_void_p) for a, s in zip(args, simple)]
    code = ctypes.WINFUNCTYPE(result, ctypes.c_void_p, *kinds)(table[number])(thing, *values)
    if result is ctypes.c_long and code < 0:
        raise OSError(f"0x{code & 0xFFFFFFFF:08X}")
    return code


def release(thing):
    if thing:
        call(thing, 2, result=ctypes.c_ulong)
        thing.value = None

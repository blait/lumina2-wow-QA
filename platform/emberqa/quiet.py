"""Input to a window that stays in the background: your pointer, focus and window order do not change.

A background app ignores clicks because it believes it is inactive. We tell only that app it is active, then post
mouse events addressed to its window. Uses private SkyLight calls, so a macOS update can break it; `available()`
says whether the calls exist. Technique and constants from Cua Driver (github.com/trycua/cua, MIT, (c) 2026 Cua AI,
Inc.), which builds on yabai (MIT).
"""
import ctypes as C
import itertools
import platform
import time

import Quartz as Q

_sky = C.CDLL("/System/Library/PrivateFrameworks/SkyLight.framework/SkyLight")
_app = C.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
Psn = C.c_uint8 * 8


class _Point(C.Structure):
    _fields_ = [("x", C.c_double), ("y", C.c_double)]


def _fn(lib, name, res, *args):
    try:
        f = getattr(lib, name)
    except AttributeError:
        return None
    f.restype, f.argtypes = res, args
    return f


_post = _fn(_sky, "SLEventPostToPid", None, C.c_int, C.c_void_p)
_loc = _fn(_app, "CGEventSetWindowLocation", None, C.c_void_p, _Point) or _fn(_sky, "CGEventSetWindowLocation", None, C.c_void_p, _Point)
_field = _fn(_sky, "SLEventSetIntegerValueField", None, C.c_void_p, C.c_uint32, C.c_int64)
_record = _fn(_sky, "SLPSPostEventRecordTo", C.c_int, C.c_void_p, C.c_void_p)
_front = _fn(_sky, "_SLPSGetFrontProcess", C.c_int, C.c_void_p)
_psn = _fn(_app, "GetProcessForPID", C.c_int, C.c_int, C.c_void_p)
_pid = _fn(_app, "GetProcessPID", C.c_int, C.c_void_p, C.POINTER(C.c_int))
LOCAL = int(platform.mac_ver()[0].split(".")[0] or 0) >= 27  # what CGEventSetWindowLocation expects changed in macOS 27
_gesture = itertools.count(int(time.time()) % 100000)


def available() -> bool:
    return all((_post, _loc, _field, _record, _psn))


def front_pid() -> int | None:
    """The app that really has the user's focus."""
    p, n = Psn(), C.c_int()
    if not _front or not _pid or _front(p) or _pid(p, C.byref(n)):
        return None
    return n.value


def _rec(wid: int, kind: int) -> bytearray:
    r = bytearray(0xF8)
    r[0x04], r[0x08] = 0xF8, kind
    r[0x3C:0x40] = wid.to_bytes(4, "little")
    return r


def _send(pid: int, r: bytearray) -> bool:
    p = Psn()
    return not _psn(pid, p) and not _record(p, (C.c_uint8 * len(r)).from_buffer(r))


def activate(pid: int, wid: int, on: bool = True) -> bool:
    """Make the app believe it is (in)active with this window key. Nobody else is told anything."""
    r = _rec(wid, 0x0D)
    r[0x8A] = 1 if on else 2
    ok = _send(pid, r)
    if on:
        time.sleep(.03)
        for kind in (1, 2):
            k = _rec(wid, kind)
            k[0x3A], k[0x20:0x30] = 0x10, b"\xff" * 16
            ok &= _send(pid, k)
        time.sleep(.03)
    return ok


def new_gesture() -> int:
    return next(_gesture)


def post(ev, pid: int, wid: int, mouse=None) -> None:
    """mouse = (x, y, window_x, window_y, click_state, button_number, gesture) in screen points, or None for a key."""
    ref = C.c_void_p(ev.__c_void_p__().value)
    if mouse:
        x, y, wx, wy, state, button, gesture = mouse
        _loc(ref, _Point(x - wx, y - wy) if LOCAL else _Point(x, y))
        for f, v in ((51, wid), (91, wid), (92, wid), (1, state), (3, button), (7, 0), (58, gesture)):
            _field(ref, f, v)
    _field(ref, 40, pid)
    _post(pid, ref)

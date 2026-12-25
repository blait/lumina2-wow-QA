"""Eyes and hands on one native Mac window. Knows nothing about the game inside it.

Eyes:  bridge/wincap streams the window through ScreenCaptureKit, also while it is covered.
Hands: Freefall's Executor and Quartz backend. Two ways to deliver input:
  background  events go straight to the game's process; your own pointer and focus stay yours
  foreground  real system input, for games that ignore the above; the game must be in front
"""
import asyncio
import io
import math
import os
import signal
import struct
import subprocess
import time

import ApplicationServices as AX
import Quartz as Q
from AppKit import NSRunningApplication
from freefall.act.events import OSEvent
from freefall.act.executor import Executor
from freefall.act.keys import KEY_CODES
from freefall.act.mapping import Mapping
from freefall.act.quartz import QuartzBackend
from freefall.capture.ring import FrameRing
from freefall.clock import SessionClock
from freefall.types import DisplayGeometry, Frame
from PIL import Image, ImageStat

from . import config, quiet


class TargetError(RuntimeError):
    pass


class TakenOver(TargetError):
    pass


async def windows() -> list[dict]:
    """Normal app windows, from Quartz: asking ScreenCaptureKit from a second process can cut a running stream."""
    out = []
    for w in Q.CGWindowListCopyWindowInfo(Q.kCGWindowListExcludeDesktopElements, 0) or []:
        b, pid = w["kCGWindowBounds"], int(w["kCGWindowOwnerPID"])
        if w["kCGWindowLayer"] != 0 or b["Width"] < 300 or b["Height"] < 200 or not w.get("kCGWindowIsOnscreen"):
            continue
        a = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
        if a and a.bundleIdentifier():
            out.append({"id": int(w["kCGWindowNumber"]), "pid": pid, "app": str(a.localizedName()), "bundle": str(a.bundleIdentifier()), "path": str(a.bundleURL().path()) if a.bundleURL() else "", "title": str(w.get("kCGWindowName") or ""), "w": b["Width"], "h": b["Height"]})
    return out


class Hands(QuartzBackend):
    def __init__(self, body):
        super().__init__()
        self.b, self.last, self.cur, self.gesture = body, None, None, 0
        self.quick, self.delta = False, None  # set by lumine.py: it times its own presses, and sends relative movement

    def character_stroke(self, key):  # games read physical keys; also works while a Korean input source is active
        if key not in KEY_CODES:
            raise ValueError(f"없는 키 {key}")
        return KEY_CODES[key], 0

    def _post(self, ev, flags):
        Q.CGEventSetFlags(ev, flags)
        self._tag(ev)
        if self.delta and self.cur and self.cur.kind == "mouse_move":
            Q.CGEventSetIntegerValueField(ev, Q.kCGMouseEventDeltaX, self.delta[0])
            Q.CGEventSetIntegerValueField(ev, Q.kCGMouseEventDeltaY, self.delta[1])
        if self.b.mode == "foreground":
            return Q.CGEventPost(Q.kCGHIDEventTap, ev)
        w, e, g = self.b.win, self.cur, self.b.geo
        if e and e.kind.startswith("mouse"):
            if e.kind == "mouse_down" or not self.gesture:
                self.gesture = quiet.new_gesture()
            x, y = (e.x, e.y) if e.x is not None else self.last or (g.x + g.width_pt / 2, g.y + g.height_pt / 2)
            return quiet.post(ev, w["pid"], w["id"], (x, y, g.x, g.y, 0 if e.kind == "mouse_move" else e.click_state, {"left": 0, "right": 1, "middle": 2}[e.button], self.gesture))
        quiet.post(ev, w["pid"], w["id"])

    def _cursor(self):  # in the background the game has its own idea of where the pointer is, not the user's
        return self.last if self.b.mode == "background" and self.last else super()._cursor()

    def post(self, e: OSEvent):
        if self.b.mode == "foreground" and self.last and e.x is not None:
            c = self._cursor()
            if abs(c[0] - self.last[0]) + abs(c[1] - self.last[1]) > 40:
                self.last = None
                raise TakenOver("사용자가 마우스를 움직여 멈췄습니다")
        if e.kind in ("key_up", "mouse_up") and not self.quick:
            time.sleep(.05)  # games poll input once a frame; a zero-length press can be missed
        self.cur = e
        super().post(e)
        if e.x is not None:
            self.last = (e.x, e.y)
        self.b.sent(e)


class Body:
    def __init__(self, on_frame=None, on_input=None):
        self.on_frame, self.on_input = on_frame, on_input
        self.clock, self.ring = SessionClock(), FrameRing(8)
        self.win: dict | None = None
        self.geo: DisplayGeometry | None = None
        self.mode, self.inputs, self.owned = "background", 0, None
        self.proc = self.reader = self.on_mid = self.awake = None
        self.awake_t = 0.0
        self.video = None  # (title bar points, callback(h264, is_key)): also stream the window as H.264
        self.hands = Hands(self)
        self.ex = Executor(self.hands, self.clock, live=True)

    # ------------------------------------------------------------ attach
    async def open(self, prof: dict, args: list[str] = (), fresh: bool = False) -> None:
        """Attach to the game's window. `fresh` restarts it, but only a copy this platform started itself."""
        self.mode = prof["input"]
        mine = lambda ws: [w for w in ws if w["bundle"] == prof["bundle"]]
        if fresh or not (cur := mine(await windows())):
            await self.close_owned()
            before = {w["pid"] for w in await windows() if w["bundle"] == prof["bundle"]}
            if not prof["app"]:
                raise TargetError(f"{prof['name']} 이(가) 실행 중이 아닙니다. 게임을 먼저 켜 주세요.")
            # -g keeps it behind; -n only when we need our own copy
            r = subprocess.run(["open", *(["-n"] if prof["restart"] else []), *([] if self.mode == "foreground" else ["-g"]), "-a", prof["app"], "--args", "-ApplePersistenceIgnoreState", "YES", *args], capture_output=True, text=True)
            if r.returncode:
                raise TargetError(f"게임을 실행하지 못했습니다: {r.stderr.strip()[:200]}")
            end = time.monotonic() + 40
            while True:
                await asyncio.sleep(.3)
                cur = [w for w in mine(await windows()) if w["pid"] not in before]
                if cur:
                    break
                if time.monotonic() > end:
                    raise TargetError("게임 창이 40초 안에 나타나지 않았습니다")
            if prof["restart"]:
                self.owned = cur[0]["pid"]
            await asyncio.sleep(1)  # games often swap a start-up window for the real one
        pids = {w["pid"] for w in cur}
        for attempt in range(4):
            cur = [w for w in mine(await windows()) if w["pid"] in pids]
            if cur and await self.attach(max(cur, key=lambda w: w["w"] * w["h"])):
                return
            await asyncio.sleep(.6)
        raise TargetError("창 화면을 받지 못했습니다. 창이 최소화되어 있지 않은지 확인하세요.")

    async def attach(self, win: dict) -> bool:
        await self.detach()
        self.win = win
        self.ring = FrameRing(8)
        if not self.refresh():
            return False
        await self._stream()
        return bool(await self.ring.wait_first(3))

    async def _stream(self) -> None:
        self.proc = await asyncio.create_subprocess_exec(str(config.WINCAP), "stream", str(self.win["id"]), str(config.CAPTURE_W), *([str(self.video[0])] if self.video else []), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, limit=2**22)
        self.reader = asyncio.create_task(self._read(self.proc))

    async def _read(self, p) -> None:
        try:
            while True:
                n, w, h = struct.unpack(">III", await p.stdout.readexactly(12))
                j = await p.stdout.readexactly(n & 0x7FFFFFFF)
                if n >> 31:
                    if self.video:
                        self.video[1](j, w == 1)
                    continue
                self.ring.push(Frame(j, w, h, self.clock.now(), display=self.geo))
                if self.on_frame:
                    self.on_frame(j)
        except asyncio.CancelledError:
            pass
        except asyncio.IncompleteReadError:  # the capture service dropped us; if the window is still there, reconnect
            await asyncio.sleep(.5)
            if self.proc is p and self.win and self.refresh():
                await self._stream()

    async def detach(self) -> None:
        if self.proc and self.proc.returncode is None:
            self.proc.kill(); await self.proc.wait()
        if self.reader:
            self.reader.cancel()
        self.win = self.proc = self.reader = None

    async def close_owned(self) -> None:
        """Quit the copy we launched. A game the user started is never closed."""
        await self.detach()
        if self.owned:
            try:
                os.kill(self.owned, signal.SIGTERM)
            except ProcessLookupError:
                pass
            self.owned = None
            await asyncio.sleep(.3)

    # ------------------------------------------------------------ state of the window
    def alive(self) -> bool:
        return self.running() and self.refresh()

    async def follow(self) -> bool:
        """Watch whichever window of the game is on top: dialogs, launchers and new-game windows are separate windows."""
        pid = self.win["pid"]
        for w in Q.CGWindowListCopyWindowInfo(Q.kCGWindowListOptionOnScreenOnly | Q.kCGWindowListExcludeDesktopElements, 0) or []:
            b = w["kCGWindowBounds"]
            if w["kCGWindowOwnerPID"] == pid and 0 <= w["kCGWindowLayer"] <= 8 and w.get("kCGWindowAlpha", 1) > .5 and b["Width"] >= 200 and b["Height"] >= 90:
                n = int(w["kCGWindowNumber"])
                if n != self.win["id"]:
                    return await self.attach({**self.win, "id": n, "w": b["Width"], "h": b["Height"]})
                return self.refresh()
        return False

    def running(self) -> bool:
        try:
            os.kill(self.win["pid"], 0)
        except (ProcessLookupError, TypeError):
            return False
        except PermissionError:
            pass
        return True

    def refresh(self) -> bool:
        L = Q.CGWindowListCopyWindowInfo(Q.kCGWindowListOptionIncludingWindow, self.win["id"]) or []
        w = next((x for x in L if x["kCGWindowNumber"] == self.win["id"]), None)
        if not w:
            return False
        b = w["kCGWindowBounds"]
        self.geo = DisplayGeometry(0, float(b["X"]), float(b["Y"]), float(b["Width"]), float(b["Height"]), 1.0)
        return True

    def black(self) -> bool:
        im = Image.open(io.BytesIO(self.shot())); im.draft("L", (200, 200))
        im = im.convert("L")
        im = im.crop((0, im.height // 12, im.width, im.height))  # without the title bar
        return ImageStat.Stat(im).extrema[0][1] < 14

    def shot(self) -> bytes:
        f = self.ring.newest()
        return f.jpeg if f else b""

    def view(self, width: int = config.MODEL_W) -> Frame:
        """The newest frame, scaled for the model. Its pixels map back to the window."""
        f = self.ring.newest()
        # Above 1568 visual tokens (28 px patches) the API shrinks the picture and answers in the shrunken coordinates.
        width = min(width, f.width)
        while math.ceil(width / 28) * math.ceil(width * f.height / f.width / 28) > 1568 or width * f.height / f.width > 1568:
            width -= 4
        if f.width <= width:
            return Frame(f.jpeg, f.width, f.height, f.t, display=self.geo)
        im = Image.open(io.BytesIO(f.jpeg)); h = round(f.height * width / f.width)
        o = io.BytesIO(); im.resize((width, h), Image.BILINEAR).save(o, "JPEG", quality=80)
        return Frame(o.getvalue(), width, h, f.t, display=self.geo)

    def crop(self, box: tuple[float, float, float, float]) -> bytes:
        """Part of the newest frame at captured sharpness; box in fractions of the window."""
        im = Image.open(io.BytesIO(self.shot()))
        x0, y0, x1, y1 = box
        im = im.crop((int(x0 * im.width), int(y0 * im.height), max(int(x1 * im.width), int(x0 * im.width) + 16), max(int(y1 * im.height), int(y0 * im.height) + 16)))
        im.thumbnail((900, 700))
        o = io.BytesIO(); im.convert("RGB").save(o, "JPEG", quality=85)
        return o.getvalue()

    # ------------------------------------------------------------ hands
    async def ready(self) -> None:
        """Called before every command: the window must exist and, for real input, really be the one that gets it."""
        if not self.win or not (self.alive() or (self.running() and await self.follow())):
            raise TargetError("게임 창이 사라졌습니다")
        if self.mode != "foreground":
            if not quiet.available():
                raise TargetError("이 macOS에서는 백그라운드 입력을 쓸 수 없습니다. 게임 정보에서 '실제 입력'을 고르세요.")
            if quiet.front_pid() != self.win["pid"] and not (self.awake == self.win["id"] and time.monotonic() - self.awake_t < 1.5):
                quiet.activate(self.win["pid"], self.win["id"])
                self.awake = self.win["id"]
            self.awake_t = time.monotonic()
            return
        if not self.is_front():
            self.hands.last = None
            self.raise_()
            for _ in range(20):
                await asyncio.sleep(.05)
                if self.is_front():
                    await asyncio.sleep(.15)
                    break
            else:
                raise TargetError("게임을 앞으로 가져오지 못해 입력하지 않았습니다")

    def is_front(self, pid: int | None = None) -> bool:
        return quiet.front_pid() == (pid or self.win["pid"])

    def sleep_target(self) -> None:
        """Background mode: let the game know it is in the background again."""
        if self.awake and self.win:
            quiet.activate(self.win["pid"], self.awake, on=False)
        self.awake = None

    def raise_(self, pid: int | None = None) -> None:
        """Bring an app forward through Accessibility; macOS declines plain activation from a background tool."""
        app = AX.AXUIElementCreateApplication(pid or self.win["pid"])
        AX.AXUIElementSetAttributeValue(app, "AXFrontmost", True)
        err, w = AX.AXUIElementCopyAttributeValue(app, "AXMainWindow", None)
        if not err and w is not None:
            AX.AXUIElementPerformAction(w, "AXRaise")

    def window_button(self, x: float, y: float) -> bool:
        """Is this point on the window's own close / minimise / full-screen button? Those are never part of a test."""
        err, wins = AX.AXUIElementCopyAttributeValue(AX.AXUIElementCreateApplication(self.win["pid"]), "AXWindows", None)
        for w in wins or [] if not err else []:
            for name in ("AXCloseButton", "AXMinimizeButton", "AXFullScreenButton"):
                e, b = AX.AXUIElementCopyAttributeValue(w, name, None)
                if e or b is None:
                    continue
                e1, p = AX.AXUIElementCopyAttributeValue(b, "AXPosition", None)
                e2, z = AX.AXUIElementCopyAttributeValue(b, "AXSize", None)
                if e1 or e2:
                    continue
                p, z = AX.AXValueGetValue(p, AX.kAXValueCGPointType, None)[1], AX.AXValueGetValue(z, AX.kAXValueCGSizeType, None)[1]
                if p.x - 5 <= x <= p.x + z.width + 5 and p.y - 5 <= y <= p.y + z.height + 5:
                    return True
        return False

    @staticmethod
    def _hit(x: float, y: float) -> int | None:
        """The process that would really receive a click here."""
        err, el = AX.AXUIElementCopyElementAtPosition(AX.AXUIElementCreateSystemWide(), x, y, None)
        return None if err or el is None else AX.AXUIElementGetPid(el, None)[1]

    def covered(self, x: float, y: float) -> str | None:
        """Name of another app's window on top of this point (real input would land there)."""
        for w in Q.CGWindowListCopyWindowInfo(Q.kCGWindowListOptionOnScreenOnly | Q.kCGWindowListExcludeDesktopElements, 0):
            b = w["kCGWindowBounds"]
            if w.get("kCGWindowOwnerName") == "Window Server":
                continue  # the pointer itself and other system layers let clicks through
            if w.get("kCGWindowAlpha", 1) > 0 and b["X"] <= x < b["X"] + b["Width"] and b["Y"] <= y < b["Y"] + b["Height"]:
                if w["kCGWindowOwnerPID"] == self.win["pid"]:
                    return None
                if w["kCGWindowLayer"] > 0 and self._hit(x, y) != w["kCGWindowOwnerPID"]:
                    continue  # a floating layer that lets clicks through (screenshot tool, Dock's backing window, overlays)
                return str(w.get("kCGWindowOwnerName", "다른 창"))
        return "바탕화면"

    def sent(self, e: OSEvent) -> None:
        self.inputs += e.kind in ("mouse_down", "key_down")
        if self.on_input and self.geo:
            g = self.geo
            self.on_input(e, None if e.x is None else ((e.x - g.x) / g.width_pt, (e.y - g.y) / g.height_pt))

    async def run(self, cmd, frame: Frame) -> str | None:
        await self.ready()
        frame.display = self.geo
        for kx, ky in (("x", "y"), ("x1", "y1")):
            if kx in cmd.args and cmd.verb != "move" and self.window_button(self.geo.x + cmd.args[kx] * self.geo.width_pt / frame.width, self.geo.y + cmd.args[ky] * self.geo.height_pt / frame.height):
                return "창의 닫기·최소화·전체 화면 버튼은 누르지 않음"
        if self.mode == "foreground":
            a = cmd.args
            for kx, ky in (("x", "y"), ("x1", "y1"), ("x2", "y2")):
                if kx in a and (who := self.covered(self.geo.x + a[kx] * self.geo.width_pt / frame.width, self.geo.y + a[ky] * self.geo.height_pt / frame.height)):
                    return f"그 위치를 '{who}' 창이 가리고 있어 입력하지 않음"
        if cmd.verb == "drag":
            return await self._drag(cmd.args, frame)
        return (await self.ex.execute(cmd, frame)).error

    async def _drag(self, a: dict, frame: Frame) -> None:
        """A drag at human speed: many games drop one that lasts a few frames. A picture is taken half way."""
        m = Mapping.for_frame(frame)
        (x1, y1), (x2, y2) = m.to_global(a["x1"], a["y1"]), m.to_global(a["x2"], a["y2"])
        self.hands.post(OSEvent("mouse_move", x1, y1)); await asyncio.sleep(.06)
        self.hands.post(OSEvent("mouse_down", x1, y1)); await asyncio.sleep(.1)
        n = 16
        try:
            for i in range(1, n + 1):
                self.hands.post(OSEvent("mouse_drag", x1 + (x2 - x1) * i / n, y1 + (y2 - y1) * i / n))
                await asyncio.sleep(.025)
                if i == n - 3 and self.on_mid:
                    await asyncio.sleep(.12); self.on_mid()
        finally:
            self.hands.post(OSEvent("mouse_up", x2, y2))

    async def hold_key(self, key: str, ms: int) -> None:
        await self.ready()
        self.hands.post(OSEvent("key_down", key=key, keycode=KEY_CODES[key]))
        try:
            await asyncio.sleep(ms / 1000)
        finally:
            self.hands.post(OSEvent("key_up", key=key, keycode=KEY_CODES[key]))

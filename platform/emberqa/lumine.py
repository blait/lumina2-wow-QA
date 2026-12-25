"""Lumine 2 (github.com/LumineResearch/Lumine2, Apache-2.0) plays from live video.

The window is streamed as 15 fps H.264 to the GPU server (infra/relay.py there, through the SSM tunnel on localhost).
Five times a second, the rate the model was trained for, it takes the newest video frame and answers with 200 ms of keys and mouse.
lumine_prompt.txt and the action format below come from that project.
"""
import asyncio
import json
import re
import time
from pathlib import Path

import Quartz as Q
import websockets
from freefall.act.events import OSEvent
from freefall.act.keys import KEY_CODES

from . import quiet
from .body import TakenOver, TargetError

URL, STEP, SLICES = "ws://127.0.0.1:8100", .2, 6
PROMPT = Path(__file__).with_name("lumine_prompt.txt").read_text()
NAMES = {"esc": "escape", "ctrl": "control", "alt": "option", "backspace": "delete", "delete": "forwarddelete", "caps": "capslock", "enter": "return",
         "rshift": "rightshift", "rctrl": "rightcontrol", "ralt": "rightoption", **{w: str(n) for n, w in enumerate("zero one two three four five six seven eight nine".split())}}
BUTTONS = {"lb": "left", "rb": "right", "mb": "middle"}
FLAGS = {"shift": Q.kCGEventFlagMaskShift, "rightshift": Q.kCGEventFlagMaskShift, "control": Q.kCGEventFlagMaskControl, "rightcontrol": Q.kCGEventFlagMaskControl,
         "option": Q.kCGEventFlagMaskAlternate, "rightoption": Q.kCGEventFlagMaskAlternate}
NEVER = {"return", "/", "capslock", "printscreen", "insert"}  # chat and system keys; a profile can add more in "never_keys"
WALK = {"w", "a", "s", "d", "q", "e", "up", "down", "left", "right"}  # let go at once when the next answer is late
TITLE = 32  # height of a window's title bar


def parse(raw: str) -> tuple[str, tuple[int, int, int], list[set[str]]]:
    """(thought, (dx, dy, wheel), six sets of held keys). Raises ValueError rather than guess."""
    m = re.fullmatch(r"(.*?)<\|action_start\|>(.*?)<\|action_end\|>\s*", raw, re.S)
    if not m or "<|action_start|>" in m[2]:
        raise ValueError("no single complete action")
    mouse, *keys = m[2].split("<|action_sep|>")
    d = [int(v) for v in mouse.split()]
    if len(d) != 3 or not 1 <= len(keys) <= SLICES or abs(d[0]) > 10000 or abs(d[1]) > 10000 or abs(d[2]) > 120:
        raise ValueError(f"bad action {m[2][:80]!r}")
    held = []
    for k in keys:
        s = {n if n in BUTTONS else NAMES.get(n, n) for n in k.lower().split()}
        if bad := [n for n in s if n not in BUTTONS and n not in KEY_CODES and n not in NEVER]:
            raise ValueError(f"unknown key {bad[0]}")
        held.append(s)
    thought = re.sub(r"<think>.*?</think>|<\|\w+\|>|</?think>", "", m[1], flags=re.S).strip()
    return thought, tuple(d), held + [set()] * (SLICES - len(held))


def share(total: int, i: int) -> int:
    """Part i of total split into SLICES whole numbers."""
    a = abs(total)
    return (1 if total >= 0 else -1) * (a // SLICES + (i < a % SLICES))


class Player:
    def __init__(self, agent):
        self.a, self.b, self.prof = agent, agent.b, agent.prof
        self.held: set[str] = set()
        self.never = NEVER | set(self.prof.get("chat_keys", [])) | set(self.prof.get("never_keys", []))
        self.never_lead = NEVER | set(self.prof.get("chat_keys", []))
        self.goal, self.goal_t, self.end, self.thoughts, self.health = "", time.monotonic(), "", [], None
        self.holds, self.resting = 0, asyncio.Event()  # how many others have the hands now; set once the player has let go
        self.log: list[tuple[float, str]] = []
        self.pos = self.anchor = None  # pointer, in points from the top left of the picture area
        self.ms, self.model, self.age, self.bad, self.steps, self.count = [], [], [], 0, 0, {}
        self.out: asyncio.Queue = asyncio.Queue()
        self.wait_key, self.bytes, self.dropped = True, 0, 0

    # ---------------------------------------------------------------- eyes
    def area(self) -> tuple[float, float, float, float]:
        g = self.b.geo
        return g.x, g.y + self.top, g.width_pt, g.height_pt - self.top

    def video(self, h264: bytes, key: bool) -> None:
        """Called for every encoded frame. If the network falls behind, skip to the next key frame instead of building up delay."""
        if self.out.qsize() > 8:
            self.wait_key = True
        if self.wait_key and not key:
            self.dropped += 1
            return
        self.wait_key = False
        self.out.put_nowait(h264)

    async def upload(self, ws) -> None:
        while True:
            m = await self.out.get()
            await ws.send(m); self.bytes += len(m)

    # ---------------------------------------------------------------- hands
    def send(self, kind: str, delta=(0, 0), **k) -> None:
        self.b.hands.delta = delta
        flags = 0
        for h in self.held:
            flags |= FLAGS.get(h, 0)
        x, y, _, _ = self.area()
        if kind.startswith("mouse"):
            k |= {"x": x + self.pos[0], "y": y + self.pos[1]}
        self.b.hands.post(OSEvent(kind, flags=flags, **k))

    def hold(self, want: set[str]) -> None:
        for k in self.held - want:
            self.held = self.held - {k}
            if k in BUTTONS:
                self.send("mouse_up", button=BUTTONS[k])
                if self.anchor and not self.held & set(BUTTONS):
                    self.pos, self.anchor = self.anchor, None
            else:
                self.send("key_up", key=k, keycode=KEY_CODES[k])
        for k in want - self.held:
            self.held = self.held | {k}
            self.count[k] = self.count.get(k, 0) + 1
            self.log.append((time.monotonic(), k)); del self.log[:-60]
            if k in BUTTONS:
                if k == "rb":  # games hide the pointer while the right button turns the view, then put it back
                    self.anchor = self.pos
                self.send("mouse_down", button=BUTTONS[k])
            else:
                self.send("key_down", key=k, keycode=KEY_CODES[k])

    def slide(self, dx: int, dy: int) -> None:
        if not (dx or dy):
            return
        _, _, w, h = self.area()
        # The pointer moves in 1080p pixels, so it scales with the window. Turning the view does not: games turn by the raw amount.
        u = 1.0 if self.held & {"rb", "lb"} else w / 1920
        x, y = self.pos[0] + dx * u, self.pos[1] + dy * u
        if not self.anchor:  # while the right button turns the view the pointer may leave the window: games follow its position, and a
            x, y = min(w - 3, max(2, x)), min(h - 3, max(2, y))  # pointer stopped at the edge stops the turn (measured in WoW)
        self.pos = x, y
        self.send("mouse_move", (round(dx * u), round(dy * u)), button=next((BUTTONS[k] for k in BUTTONS if k in self.held), "left"))

    async def play(self, act) -> None:
        (dx, dy, wheel), held = act
        t = time.monotonic()
        for i in range(SLICES):
            if self.holds:
                return
            self.guard()
            self.hold(held[i] - self.never)  # keys and buttons first, then the movement, as in the original client: a click lands where the pointer is
            self.slide(share(dx, i), share(dy, i))
            if n := share(wheel, i):
                self.send("scroll", dy=n)
            await asyncio.sleep(max(0, t + (i + 1) * STEP / SLICES - time.monotonic()))

    def guard(self) -> None:
        if self.a.stop:
            return
        if quiet.front_pid() == self.b.win["pid"] and min(Q.CGEventSourceSecondsSinceLastEventType(Q.kCGEventSourceStateHIDSystemState, t) for t in (Q.kCGEventKeyDown, Q.kCGEventLeftMouseDown, Q.kCGEventRightMouseDown)) < .25:
            raise TakenOver("직접 조작하셔서 멈췄습니다")

    # ---------------------------------------------------------------- being led
    def set_goal(self, text: str) -> None:
        """Takes effect at the next step. An empty goal means: stand by."""
        self.goal, self.goal_t = text, time.monotonic()

    def recent(self) -> str:
        n: dict = {}
        for t, k in self.log:
            if time.monotonic() - t < 5:
                n[k] = n.get(k, 0) + 1
        return ", ".join(f"{k} x{v}" for k, v in n.items()) or "none"

    @property
    def paused(self) -> bool:
        return self.holds > 0

    async def pause(self) -> None:
        self.holds += 1
        await asyncio.wait_for(self.resting.wait(), 5)

    def resume(self) -> None:
        self.holds -= 1

    # ---------------------------------------------------------------- loop
    async def run(self, goal: str, sec: float, until=None) -> dict:
        """Play for `sec` seconds or until `until()` returns text. Returns what happened, with timings."""
        await self.b.ready()
        self.top = TITLE if self.b.window_button(self.b.geo.x + 18, self.b.geo.y + TITLE / 2) else 0
        _, _, w, h = self.area()
        self.pos = (w / 2, h / 2)
        self.set_goal(goal or self.goal)
        base = PROMPT.replace("<game>", self.prof.get("play_name") or self.prof["name"]).replace("<controls>", (self.prof.get("play_controls") or self.prof["controls"]) + ("\n\n" + self.prof["play_guide"] if self.prof.get("play_guide") else "")).replace("<history_rounds>", "15")
        self.b.video = (self.top, self.video)
        try:
            ws = await websockets.connect(URL, max_size=2**22, compression=None, open_timeout=8)
        except (OSError, TimeoutError, websockets.WebSocketException):
            self.b.video = None
            raise TargetError("Lumine 서버에 연결되지 않음 (infra/lumine.py tunnel 이 켜져 있는지 확인)")
        await self.b.attach(self.b.win)  # start the video
        up, act, why, self.b.hands.quick = asyncio.create_task(self.upload(ws)), None, "시간 끝", True
        async with ws:
            await ws.send('{"reset": true}'); await ws.recv()
            t0, b0 = time.monotonic(), self.bytes
            try:
                while time.monotonic() - t0 < sec:
                    await self.a.tick()
                    if self.steps % 5 == 0:
                        await self.b.ready()
                    if self.end:
                        why = self.end; break
                    if self.holds or not self.goal:
                        self.hold(set()); act = None
                        self.b.hands.quick = False; self.resting.set()
                        await asyncio.sleep(.03); continue
                    self.resting.clear(); self.b.hands.quick = True
                    if until and (why2 := until()):
                        why = why2; break
                    ask = asyncio.create_task(self.ask(ws, base.replace("<instruction>", self.goal)))
                    try:
                        if act:
                            await self.play(act)
                        if not ask.done():  # late: do not run on blindly while the model thinks
                            self.hold(self.held - WALK)
                            await asyncio.wait({ask}, timeout=.1)
                            if not ask.done():
                                self.hold(set())
                        raw = await ask
                    finally:
                        ask.cancel()
                    act = None
                    try:
                        thought, mouse, held = parse(raw)
                        act = mouse, held
                        if thought:
                            self.thoughts = (self.thoughts + [thought])[-5:]
                            self.a.emit("say", text=thought)
                    except ValueError as e:
                        self.bad += 1; self.hold(set())
                        self.a.emit("feedback", text=f"잘못된 응답: {e}")
                        if self.bad > 20:
                            why = "모델 응답을 해석할 수 없음"; break
                    self.steps += 1
            finally:
                self.hold(set())
                self.b.hands.quick, self.b.hands.delta, self.b.video = False, None, None
                up.cancel()
        took = time.monotonic() - t0
        await self.b.attach(self.b.win)
        s, mid = sorted(self.ms) or [0], lambda v: sorted(v)[len(v) // 2] if v else 0
        return {"why": why, "seconds": round(took, 1), "steps": self.steps, "bad": self.bad, "ms_median": s[len(s) // 2], "ms_p90": s[int(len(s) * .9)], "model_ms": mid(self.model), "frame_age_ms": mid(self.age), "mbit_s": round((self.bytes - b0) * 8e-6 / took, 1), "dropped": self.dropped, "keys": self.count}

    async def ask(self, ws, system: str) -> str:
        t = time.monotonic()
        _, _, w, h = self.area()
        await ws.send(json.dumps({"system": system, "pos": None if self.anchor else [self.pos[0] / w, self.pos[1] / h]}))
        r = json.loads(await asyncio.wait_for(ws.recv(), 30))
        if e := r.get("error"):
            if e == "no video yet" and self.steps == 0:
                await asyncio.sleep(.1)
                return await self.ask(ws, system)
            raise TargetError(f"Lumine 서버 오류: {e}")
        ms = round((time.monotonic() - t) * 1000)
        self.ms.append(ms); self.model.append(r["model_ms"]); self.age.append(r["frame_age_ms"])
        if self.steps % 10 == 0:
            self.a.emit("latency", ms=ms, calls=self.steps)
        return r["text"]


async def reachable() -> bool:
    """Is the GPU server there? Without it the slower Claude actor plays."""
    try:
        async with await websockets.connect(URL, compression=None, open_timeout=4) as ws:
            await ws.send('{"reset": true}')
            return "ok" in await asyncio.wait_for(ws.recv(), 6)
    except (OSError, TimeoutError, websockets.WebSocketException):
        return False

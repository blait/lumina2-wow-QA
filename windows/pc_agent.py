"""Runs on the Windows PC, in the session where the game is: eyes, hands and the official Lumine 2 loop. Listens on loopback only.

The loop is LumineResearch's own (lumine2_client.run.run_loop), unchanged. Added around it: the order can change while it plays, the
picture and the thoughts go to the dashboard, and some keys are never pressed. The Mac reaches this through an SSM tunnel.
"""
import asyncio
import ctypes
import json
import os
import sys
import threading
import time
import traceback
from ctypes import wintypes

LOG = open(r"C:\qa\agent.log", "a", encoding="utf8", buffering=1)
sys.stdout = sys.stderr = LOG
os.chdir(r"C:\Lumine2\client"); sys.path.insert(0, r"C:\Lumine2\client")

import cv2  # noqa: E402
import websockets  # noqa: E402
from lumine2_client import cli  # noqa: E402
from lumine2_client.env import windows_desktop as desktop  # noqa: E402
from lumine2_client.env.game_env import GeneralGameEnv  # noqa: E402
from lumine2_client.model.client import make_model_client  # noqa: E402
from lumine2_client.run import run_loop  # noqa: E402

PORT, u = 8200, ctypes.windll.user32
never: set[str] = set()
_step = GeneralGameEnv._execute_one_step
GeneralGameEnv._execute_one_step = lambda self, a: _step(self, (a[0], [k for k in a[1] if k.lower() not in never]))


def windows() -> list[dict]:
    out = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(h, _):
        t = ctypes.create_unicode_buffer(200); u.GetWindowTextW(h, t, 200)
        r = wintypes.RECT(); u.GetWindowRect(h, ctypes.byref(r))
        if u.IsWindowVisible(h) and t.value and r.right - r.left >= 400 and r.bottom - r.top >= 300:
            p = wintypes.DWORD(); u.GetWindowThreadProcessId(h, ctypes.byref(p))
            k = ctypes.windll.kernel32.OpenProcess(0x1000, False, p); b = ctypes.create_unicode_buffer(500); n = wintypes.DWORD(500)
            ctypes.windll.kernel32.QueryFullProcessImageNameW(k, 0, b, ctypes.byref(n)); ctypes.windll.kernel32.CloseHandle(k)
            exe = b.value.rsplit("\\", 1)[-1]
            if exe.lower() not in ("explorer.exe", "textinputhost.exe", "applicationframehost.exe", "searchhost.exe"):
                out.append({"title": t.value, "exe": exe, "w": r.right - r.left, "h": r.bottom - r.top})
        return True
    u.EnumWindows(each, 0)
    return out


def front(h) -> None:
    if u.GetForegroundWindow() != h:
        u.keybd_event(0x12, 0, 0, 0); u.keybd_event(0x12, 0, 2, 0)  # Windows only lets a process with recent input do this
        if u.IsIconic(h):
            u.ShowWindow(h, 9)
        u.SetForegroundWindow(h); time.sleep(.4)


class Model:
    """The official model client, with the system prompt that is current at every step."""
    def __init__(self, c):
        self._c, self.system = c, ""

    def __getattr__(self, n):
        return getattr(self._c, n)

    def complete(self, messages, *a, **k):
        return self._c.complete([{"role": "system", "content": self.system}, *messages[1:]], *a, **k)


class Agent:
    def __init__(self):
        self.env = self.thread = self.model = None
        self.exe, self.stop, self.out, self.loop = "", threading.Event(), None, None
        self.held, self.count, self.ms = set(), {}, []

    def tell(self, **d) -> None:
        if self.loop:
            self.loop.call_soon_threadsafe(self.out.put_nowait, json.dumps(d, ensure_ascii=False))

    # -------------------------------------------------------------- game
    def open(self, exe: str) -> None:
        if self.env and exe == self.exe and u.IsWindow(self.env.game_hwnd):
            return
        self.halt()
        if self.env:
            self.env.close()
        u.SystemParametersInfoW(4, 0, (ctypes.c_int * 3)(0, 0, 0), 3); u.SystemParametersInfoW(0x71, 0, ctypes.c_void_p(10), 3)  # no pointer acceleration
        self.stop.clear()
        self.env = GeneralGameEnv(process_name=exe, stop_event=self.stop, crop_to_window=True); self.env.reset(); self.exe = exe

    def picture(self, width: int, q=80) -> bytes:
        e = self.env
        f = e._crop_frame_to_window(e.frame_buffer)
        h, w = f.shape[:2]
        if w > width:
            f = cv2.resize(f, (width, round(h * width / w)), interpolation=cv2.INTER_AREA)
        return cv2.imencode(".jpg", f[:, :, :3], [cv2.IMWRITE_JPEG_QUALITY, q])[1].tobytes()

    def hover(self, x: float, y: float) -> None:
        h = self.env.game_hwnd; front(h)
        l, t, r, b = desktop._client_rect(u, h) or (0, 0, 1920, 1080)
        px, py = int(l + x * (r - l)), int(t + y * (b - t))
        u.SetCursorPos(px - 3, py); time.sleep(.08); u.SetCursorPos(px, py); u.mouse_event(1, 1, 0, 0, 0); time.sleep(.45)

    # -------------------------------------------------------------- play
    def play(self, system: str) -> None:
        if self.thread and self.thread.is_alive():
            self.model.system = system  # takes effect at the next step, five times a second
            return
        self.stop.clear(); self.count, self.ms = {}, []
        self.thread = threading.Thread(target=self._play, args=(system,), daemon=True); self.thread.start()

    def _play(self, system: str) -> None:
        why = "멈춤"
        try:
            a = cli.parse_args(["--game", "genshin_impact_en", "--instruction", "-", "--process-name", self.exe]); g = cli.list_games()
            cli.select_game(a, g); cli.apply_config(a, g)  # only the loop's settings are used; the prompt is ours
            with make_model_client() as c:
                c.check_server_config(log_path=None)
                self.model = Model(c); self.model.system = system
                run_loop(self.env, self.model, a, self, system_prompt=system)
        except BaseException as e:
            if not self.stop.is_set():
                traceback.print_exc(); why = f"{type(e).__name__}: {e}"[:300]
        finally:
            s = sorted(self.ms) or [0]
            self.tell(type="ended", text=why, keys=self.count, ms=round(s[len(s) // 2]), steps=len(self.ms))
            self.held = set()

    def halt(self) -> None:
        if self.thread and self.thread.is_alive():
            self.stop.set(); self.thread.join(8)
        if self.env:
            self.stop.clear()

    # the loop writes its log here, one JSON line per step
    def write(self, s: str) -> None:
        for l in s.splitlines():
            try:
                j = json.loads(l)
            except ValueError:
                continue
            if "action_string" not in j:
                continue
            new = []
            for _, ks in j["action_string"] or []:
                ks = {k.lower() for k in ks} - never
                new += sorted(ks - self.held); self.held = ks
            for k in new:
                self.count[k] = self.count.get(k, 0) + 1
            if j.get("inference_latency_ms"):
                self.ms.append(j["inference_latency_ms"])
            if j.get("thought") or new or len(self.ms) % 25 == 0:
                self.tell(type="step", thought=j.get("thought") or "", keys=new, ms=round(j.get("inference_latency_ms") or 0), error=(j.get("error") or "")[:200])

    def flush(self) -> None:
        pass


A = Agent()


async def serve(ws) -> None:
    global never
    A.loop, A.out = asyncio.get_running_loop(), asyncio.Queue(); mine = A.out
    run = lambda f, *a: asyncio.get_running_loop().run_in_executor(None, f, *a)

    async def frames():
        last = -1
        while True:
            e = A.env
            if e is not None and e.frame_buffer is not None and e.frame_num != last:
                last = e.frame_num
                await ws.send(b"V" + await run(A.picture, 1120, 60))
            await asyncio.sleep(.14)

    async def talk():
        while True:
            await ws.send(await mine.get())

    side = [asyncio.create_task(frames()), asyncio.create_task(talk())]
    try:
        async for m in ws:
            m = json.loads(m); k = m["cmd"]
            try:
                if k == "windows":
                    r = {"windows": windows()}
                elif k == "open":
                    never = set(m.get("never", [])); await run(A.open, m["exe"]); r = {"ok": True}
                elif k == "play":
                    never = set(m.get("never", [])); await run(front, A.env.game_hwnd); A.play(m["system"]); r = {"ok": True}
                elif k == "halt":
                    await run(A.halt); r = {"ok": True}
                elif k == "shot":
                    if "x" in m:
                        await run(A.hover, m["x"], m["y"])
                    j = await run(A.picture, m.get("width", 1456), 88)
                    await ws.send(b"S" + int(m["id"]).to_bytes(4, "big") + j); continue
                else:
                    r = {"error": "unknown"}
            except Exception as e:
                traceback.print_exc(); r = {"error": f"{type(e).__name__}: {e}"[:300]}
            await ws.send(json.dumps({"type": "reply", "id": m.get("id"), **r}, ensure_ascii=False))
    except websockets.ConnectionClosed:
        pass
    finally:
        for t in side:
            t.cancel()
        if A.out is mine:  # the newest watcher left: nobody is watching any more
            await run(A.halt)


async def main() -> None:
    async with websockets.serve(serve, "127.0.0.1", PORT, max_size=2**22, compression=None):
        print("listening", PORT); await asyncio.Future()

if __name__ == "__main__":
    asyncio.run(main())

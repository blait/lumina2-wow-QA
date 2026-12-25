"""Windows game QA platform, dashboard side. Runs on the Mac at http://localhost:7799, next to and independent of the Mac platform (7788).

  this program  <-- SSM tunnel -->  pc_agent.py on the Windows PC (game, capture, input, Lumine's official loop)  <-->  Lumine 2 on the H100
"""
import asyncio
import io
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import uvicorn
import websockets
from PIL import Image
from starlette.applications import Starlette
from starlette.responses import FileResponse, PlainTextResponse
from starlette.routing import Route, WebSocketRoute

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import brain  # noqa: E402

PORT, AGENT, GAMES, RUNS = 7799, "ws://127.0.0.1:8200", HERE / "games", HERE.parent / "runs" / "windows"
ALLOWED = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
CHAT, NEVER = {"enter", "/", "r"}, "enter, /, r, b, delete"  # chat (real people read it) and bags (the model once destroyed an item); editable per game


class LocalOnly:
    """Host must be ours (DNS rebinding) and so must the page a browser sends (cross-site)."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            h = {k.decode().lower(): v.decode("latin1") for k, v in scope["headers"]}; o = h.get("origin")
            if h.get("host") not in ALLOWED or (o and o.split("://")[-1] not in ALLOWED) or (scope["type"] == "websocket" and not o):
                if scope["type"] == "websocket":
                    await receive(); return await send({"type": "websocket.close", "code": 1008})
                return await PlainTextResponse("forbidden", 403)(scope, receive, send)
        await self.app(scope, receive, send)


def game(exe: str) -> dict:
    if not re.fullmatch(r"[\w .()-]{1,80}\.exe", exe, re.I):
        raise ValueError("잘못된 게임 이름")
    f = GAMES / f"{exe}.json"
    return json.loads(f.read_text()) if f.exists() else {"exe": exe, "name": exe[:-4], "controls": "", "never": NEVER, "names_ko": "", "learned": None}


def save(g: dict) -> None:
    GAMES.mkdir(exist_ok=True); (GAMES / f"{g['exe']}.json").write_text(json.dumps(g, ensure_ascii=False, indent=1))


class Platform:
    def __init__(self):
        self.pages: dict = {}
        self.pc = None
        self.wait: dict[int, asyncio.Future] = {}
        self.n, self.g, self.order, self.said = 0, None, "", []
        self.playing, self.reading, self.lines, self.dir, self.t0, self.film_t, self.frame = False, False, [], None, 0.0, 0.0, b""
        self.job = None

    def emit(self, type_: str, **d) -> None:
        if type_ in ("say", "told", "order", "status", "error", "learned", "ended") and self.dir:
            self.lines.append(f"{time.monotonic() - self.t0:7.1f} {type_:8} {d.get('text', '')}")
        s = json.dumps({"type": type_, **d}, ensure_ascii=False)
        for q in self.pages.values():
            q["q"].append(s); q["ev"].set()

    # ------------------------------------------------------------ the PC
    async def link(self) -> None:
        while True:
            try:
                async with websockets.connect(AGENT, max_size=2**24, compression=None, open_timeout=6) as ws:
                    self.pc = ws; self.emit("pc", ok=True)
                    async for m in ws:
                        self.receive(m)
            except (OSError, TimeoutError, websockets.WebSocketException):
                pass
            if self.pc:
                self.playing = False; self.emit("pc", ok=False)
            self.pc = None
            for f in self.wait.values():
                f.done() or f.set_exception(RuntimeError("윈도우와 연결이 끊김"))
            self.wait.clear(); await asyncio.sleep(2)

    def receive(self, m) -> None:
        if isinstance(m, bytes):
            if m[:1] == b"V":
                self.frame = m[1:]
                for q in self.pages.values():
                    q["frame"] = self.frame; q["ev"].set()
                if self.dir and self.playing and time.monotonic() - self.film_t > 1:
                    self.film_t = time.monotonic(); (self.dir / f"{int(self.film_t - self.t0):04d}.jpg").write_bytes(self.frame)
            elif (f := self.wait.pop(int.from_bytes(m[1:5], "big"), None)) and not f.done():
                f.set_result(m[5:])
            return
        m = json.loads(m)
        if m["type"] == "reply":
            f = self.wait.pop(m["id"], None)
            if f and not f.done():
                f.set_exception(RuntimeError(m["error"])) if m.get("error") else f.set_result(m)
        elif m["type"] == "step":
            if m["thought"]:
                self.emit("say", text=m["thought"])
            self.emit("step", keys=m["keys"], ms=m["ms"])
        elif m["type"] == "ended":
            self.playing = False
            self.emit("ended", text=f"{m['text']} · 판단 {m['steps']}회, 응답 {m['ms']}ms, 누른 키 {m['keys']}", why=m["text"])
            self.write()

    async def call(self, cmd: str, wait=40.0, **k):
        if not self.pc:
            raise RuntimeError("윈도우 PC에 연결되지 않았습니다. windows/start.sh 가 켜져 있는지 확인하세요")
        self.n += 1; i, f = self.n, asyncio.get_running_loop().create_future(); self.wait[i] = f
        await self.pc.send(json.dumps({"cmd": cmd, "id": i, **k}))
        return await asyncio.wait_for(f, wait)

    # ------------------------------------------------------------ learn the controls
    async def read(self) -> None:
        g, t = self.g, time.monotonic(); self.reading = True
        self.emit("status", text="게임 화면에서 조작법을 읽는 중")
        try:
            a = await self.call("shot"); w, h = size(a)
            r = await brain.ask(brain.FIND, [brain.img(a), {"type": "text", "text": f"App: {g['name']} ({g['exe']}). Picture {w}x{h}."}], brain.LAYOUT, smart=True)
            slots = [{"id": str(i), "key": s["key"], "at": [(s["x"] + s["w"] / 2) / w, (s["y"] + s["h"] / 2) / h], "box": [s["x"] / w, s["y"] / h, s["w"] / w, s["h"] / h]} for i, s in enumerate(r["slots"][:24], 1)]
            seen = GAMES / f"{g['exe']}-slots"; seen.mkdir(parents=True, exist_ok=True)
            for s in slots:
                s["look"] = look(a, s["box"])
            jobs = []
            if slots:
                self.emit("status", text=f"칸 {len(slots)}개에 마우스를 올려 설명을 읽는 중")
            for i in range(0, len(slots), 4):
                c = []
                for s in slots[i:i + 4]:
                    j = await self.call("shot", x=s["at"][0], y=s["at"][1]); (seen / f"{s['id']}.jpg").write_bytes(j)  # kept, so that what was read can be checked
                    c += [{"type": "text", "text": f"slot {s['id']} (key {s['key'] or 'not printed'}):"}, brain.img(j)]
                jobs.append((slots[i:i + 4], asyncio.create_task(brain.ask(brain.READ, c, brain.TIPS, smart=True))))
            for part, j in jobs:
                for s, x in zip(part, (await j)["tips"]):
                    s.update({k: x[k] for k in ("name", "does", "use_on", "stand_still_s", "cooldown_s", "range", "cost")})
            await self.call("shot", x=.5, y=.35)
            old = g.get("learned") or {}
            facts = {"game": g["name"], "slots": [{k: v for k, v in s.items() if k not in ("id", "at", "box", "look")} for s in slots], "known": r["known"]}
            if old.get("text") and g["controls"].strip() != old["text"].strip():
                facts["corrections"] = g["controls"]
            o = await brain.ask(brain.WRITE.replace("{keys}", brain.KEYS), str(facts), brain.SHEET, smart=True)
            text = o["controls"].strip() + "\n\nHow to play\n" + o["guide"].strip()
            g.update(controls=text, names_ko=o["names_ko"], learned={"slots": slots, "text": text})
            if not r["playing"]:
                self.emit("status", text="지금은 플레이 화면이 아닌 것 같습니다. 게임에 들어간 뒤 다시 읽는 것이 좋습니다")
            save(g); self.emit("learned", text=f"조작법을 {time.monotonic() - t:.0f}초 만에 읽음. {o['summary_ko']}", game=pub(g))
        finally:
            self.reading = False

    async def changed(self) -> bool:
        """Before play starts: has nothing been read yet, or does a slot show another icon than when it was read?"""
        slots = (self.g.get("learned") or {}).get("slots", [])
        if not self.g["controls"] or (slots and "look" not in slots[0]):
            return True
        a = await self.call("shot"); new = [s["key"] or s["name"] for s in slots if differs(s["look"], look(a, s["box"]))]
        if new:
            self.emit("status", text=f"바뀐 칸이 있어 다시 읽습니다: {', '.join(new)}")
        return bool(new)

    # ------------------------------------------------------------ play
    async def say(self, text: str) -> None:
        self.emit("told", text=text); self.said.append(text); mine = len(self.said)
        if not self.g:
            raise RuntimeError("먼저 게임을 고르세요")
        t = time.monotonic()
        if re.fullmatch(r"\W*(잠깐|야|좀)?\W*(멈춰|멈춤|정지|중지|스톱|스탑|그만|stop)( ?(줘|해|하자|좀))?\W*", text.strip(), re.I):
            return await self.halt()
        if not self.dir or not self.playing:
            self.t0 = time.monotonic(); self.lines = []; self.dir = RUNS / datetime.now().strftime("%Y%m%d-%H%M%S"); self.dir.mkdir(parents=True)
            self.emit("told", text=text) if False else self.lines.append(f"    0.0 told     {text}")
        if not self.playing and await self.changed():
            await self.read()
        for last in (False, True):
            try:
                r = await brain.relay(text, self.g, self.order, self.said[:-1]); break
            except Exception as e:
                if last:
                    print("relay failed", repr(e)[:300], flush=True); r = {"kind": "wish", "order": text}
        if mine != len(self.said):
            return  # they have already said something newer
        if r["kind"] == "stop":
            return await self.halt()
        self.emit("order", text=r["order"] or "지시 아님", seconds=round(time.monotonic() - t, 1))
        if r["order"]:
            self.order, never = r["order"], keys(self.g["never"])
            # what the user asks for in so many words is allowed while that order lasts; the chat never is
            free = [k for k in never if k in {x.strip().lower() for x in r.get("opens", [])} - CHAT]
            if free:
                self.emit("status", text=f"막아 둔 {', '.join(free).upper()} 키를 이 지시 동안만 풉니다")
            await self.call("play", system=brain.player_prompt(self.g, self.order), never=[k for k in never if k not in free]); self.playing = True

    async def halt(self) -> None:
        self.order = ""; await self.call("halt"); self.playing = False; self.emit("status", text="멈췄습니다"); self.write()

    def write(self) -> None:
        if self.dir:
            (self.dir / "log.txt").write_text("\n".join(self.lines))

    async def handle(self, m: dict) -> None:
        k = m.get("cmd")
        if k == "windows":
            self.emit("windows", list=(await self.call("windows"))["windows"], chosen=self.g and self.g["exe"])
        elif k == "open":
            await self.halt() if self.playing else None
            g = game(str(m["exe"])); await self.call("open", exe=g["exe"], never=keys(g["never"])); self.g = g; self.emit("game", game=pub(g))
        elif k == "say" and str(m.get("text", "")).strip():
            await self.say(str(m["text"]).strip()[:600])
        elif k == "halt":
            await self.halt()
        elif k == "read" and self.g and not self.reading:
            await self.halt() if self.playing else None
            await self.read()
        elif k == "save" and self.g:
            self.g.update(name=str(m["name"])[:80] or self.g["name"], controls=str(m["controls"])[:8000], never=str(m["never"])[:200]); save(self.g); self.emit("game", game=pub(self.g)); self.emit("status", text="저장했습니다. 다음 지시부터 적용됩니다")


keys = lambda s: sorted({k.strip().lower() for k in s.split(",") if k.strip()})
pub = lambda g: {k: g[k] for k in ("exe", "name", "controls", "never")}


def look(j: bytes, box) -> list[int]:
    """What a slot looks like, small enough to keep; the middle only, so that counters and borders matter little."""
    im = Image.open(io.BytesIO(j)).convert("RGB"); x, y, w, h = box
    return [int(v) for v in np.asarray(im.crop((int((x + w * .15) * im.width), int((y + h * .15) * im.height), int((x + w * .85) * im.width), int((y + h * .85) * im.height))).resize((6, 6), Image.BOX)).reshape(-1)]


def differs(a: list[int], b: list[int]) -> bool:
    """Another icon? Brightness is taken out: slots go dark when they cannot be used."""
    p, q = (np.asarray(v, float).reshape(-1, 3) for v in (a, b)); p, q = p - p.mean(0), q - q.mean(0)
    n = np.linalg.norm(p) * np.linalg.norm(q)
    return bool(n and (p * q).sum() / n < .6)


def size(j: bytes) -> tuple[int, int]:
    i = 2
    while True:  # the size stands in the first SOF segment
        if 0xC0 <= j[i + 1] <= 0xC2:
            return int.from_bytes(j[i + 7:i + 9], "big"), int.from_bytes(j[i + 5:i + 7], "big")
        i += 2 + int.from_bytes(j[i + 2:i + 4], "big")


P = Platform()


async def ws(sock) -> None:
    await sock.accept(); c = P.pages[sock] = {"q": [], "frame": P.frame or None, "ev": asyncio.Event()}
    c["q"].append(json.dumps({"type": "hello", "pc": bool(P.pc), "playing": P.playing, "game": P.g and pub(P.g)}, ensure_ascii=False)); c["ev"].set()

    async def pump():
        while True:
            await c["ev"].wait(); c["ev"].clear(); q, c["q"] = c["q"], []
            for s in q:
                await sock.send_text(s)
            if f := c["frame"]:
                c["frame"] = None; await sock.send_bytes(f)

    async def do(m):
        try:
            await P.handle(m)
        except Exception as e:
            P.emit("error", text=str(e) if isinstance(e, (RuntimeError, ValueError)) else f"{type(e).__name__}: {str(e)[:200]}")

    p, jobs = asyncio.create_task(pump()), set()
    try:
        while True:
            t = asyncio.create_task(do(json.loads(await sock.receive_text()))); jobs.add(t); t.add_done_callback(jobs.discard)
    except Exception:
        pass
    finally:
        p.cancel(); P.pages.pop(sock, None)


async def page(_):
    return FileResponse(HERE / "web" / "index.html", headers={"Cache-Control": "no-cache"})


async def start() -> None:
    P.job = asyncio.create_task(P.link())

if __name__ == "__main__":
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def life(_):
        await start(); yield
        if P.playing:
            await P.halt()
    print(f"윈도우 게임 QA: http://localhost:{PORT}")
    uvicorn.run(LocalOnly(Starlette(lifespan=life, routes=[Route("/", page), WebSocketRoute("/ws", ws)])), host="127.0.0.1", port=PORT, log_level="warning")

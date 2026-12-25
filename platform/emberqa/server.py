"""Dashboard server. Loopback only; other origins and rebinding hostnames are refused."""
import asyncio
import json
import time
from contextlib import asynccontextmanager

import uvicorn
from freefall.act.events import OSEvent
from starlette.applications import Starlette
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.routing import Mount, Route, WebSocketRoute
from starlette.staticfiles import StaticFiles
from starlette.websockets import WebSocketDisconnect

from . import bedrock, config, profiles
from .body import Body, windows
from .runner import Runner

ALLOWED = {f"127.0.0.1:{config.PORT}", f"localhost:{config.PORT}"}


class LocalOnly:
    """Host must be ours (DNS rebinding) and, when a browser sends Origin, so must the page (cross-site)."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            hd = {k.decode().lower(): v.decode("latin1") for k, v in scope["headers"]}
            origin = hd.get("origin")
            if hd.get("host") not in ALLOWED or (origin and origin.split("://")[-1] not in ALLOWED) or (scope["type"] == "websocket" and not origin):
                if scope["type"] == "websocket":
                    await receive()
                    return await send({"type": "websocket.close", "code": 1008})
                return await PlainTextResponse("forbidden", 403)(scope, receive, send)
        await self.app(scope, receive, send)


class Fresh(StaticFiles):
    """The browser must ask for the dashboard's files every time, or an update leaves an old page running."""
    def file_response(self, *a, **k):
        r = super().file_response(*a, **k)
        r.headers["Cache-Control"] = "no-cache"
        return r


class Hub:
    def __init__(self):
        self.clients: dict = {}  # ws -> {"q": queue, "frame": latest}
        self.history: list[str] = []

    def emit(self, type_: str, **d) -> None:
        s = json.dumps({"type": type_, "ts": time.time(), **d}, ensure_ascii=False)
        for c in self.clients.values():
            c["q"].append(s); c["ev"].set()

    def frame(self, jpeg: bytes) -> None:  # slow viewers just skip frames
        for c in self.clients.values():
            c["frame"] = jpeg; c["ev"].set()


hub = Hub()
_mv = 0.0


def on_input(ev: OSEvent, pos) -> None:
    global _mv
    if ev.kind in ("mouse_down", "key_down") or (ev.kind.startswith("mouse") and time.monotonic() - _mv > .03):
        _mv = time.monotonic()
        hub.emit("input", kind=ev.kind, x=pos and pos[0], y=pos and pos[1], key=ev.key, button=ev.button)


body = Body(hub.frame, on_input)
runner = Runner(body, hub.emit)


async def ws(sock):
    await sock.accept()
    c = hub.clients[sock] = {"q": [], "frame": body.shot() or None, "ev": asyncio.Event()}
    c["q"].append(json.dumps({"type": "hello", "busy": runner.busy, "run": runner.run, "attached": bool(body.win), "models": {"fast": config.FAST_MODEL.split(".")[-1], "smart": config.SMART_MODEL.split(".")[-1]}}, ensure_ascii=False))
    c["ev"].set()

    async def pump():
        while True:
            await c["ev"].wait(); c["ev"].clear()
            q, c["q"] = c["q"], []
            for s in q:
                await sock.send_text(s)
            if f := c["frame"]:
                c["frame"] = None
                await sock.send_bytes(f)

    p = asyncio.create_task(pump())
    try:
        while True:
            m = json.loads(await sock.receive_text())
            await handle(m)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        p.cancel(); hub.clients.pop(sock, None)


async def handle(m: dict) -> None:
    k, game, build = m.get("cmd"), str(m.get("game", "")), str(m.get("build", ""))[:40]
    if k == "stop":
        return await runner.stop()
    if runner.busy:
        if k == "command" and str(m.get("text", "")).strip():
            runner.tell(str(m["text"]).strip()[:600])
        return
    if k in ("run", "command", "connect", "save", "learn"):
        try:
            profiles.load(game)
        except (ValueError, OSError):
            return hub.emit("error", text="등록되지 않은 게임입니다")
    if k == "run":
        tests = [str(t).strip()[:600] for t in m.get("tests", []) if str(t).strip()][:60]
        if tests:
            runner.launch(runner.suite(game, tests, build, bool(m.get("reproduce", True))))
    elif k == "command" and str(m.get("text", "")).strip():
        runner.launch(runner.command(str(m["text"]).strip()[:600], game, "light" if m.get("lead") == "light" else "off"))
    elif k == "connect":
        runner.launch(runner.connect(game, build))
    elif k == "learn":
        runner.launch(runner.learn(game, m.get("touch") is True))
    elif k == "save":
        profiles.update(game, str(m.get("controls", ""))[:6000], str(m.get("spec", ""))[:60000], str(m.get("input", "")), str(m.get("pace", "")), m.get("combat") is True, m.get("approved") is True)
        hub.emit("games")
    elif k == "add":  # only an app that is running right now can be registered, by its window
        w = next((w for w in await windows() if w["id"] == m.get("window")), None)
        if w:
            p = profiles.add(str(m.get("name") or w["app"])[:80], w["path"], w["bundle"], str(m.get("controls", ""))[:6000], str(m.get("spec", ""))[:60000])
            hub.emit("games", select=p["id"])


async def games(_):
    return JSONResponse([{k: p[k] for k in ("id", "name", "bundle", "restart", "input", "pace", "combat", "approved_env", "controls", "spec", "suites", "builds")} for p in profiles.all_()])


async def open_windows(_):
    known = {p["bundle"]: p["id"] for p in profiles.all_()}
    return JSONResponse([{**{k: w[k] for k in ("id", "app", "title", "bundle", "w", "h")}, "game": known.get(w["bundle"])} for w in await windows()])


async def runs(_):
    out = []
    for f in sorted(config.RUNS.glob("*/run.json"), reverse=True)[:30]:
        r = json.loads(f.read_text())
        out.append({"id": r["id"], "game": r.get("game", {}).get("name"), "build": r["build"]["label"], "status": r["status"], "total": len(r["cases"]), "pass": sum(c.get("verdict") == "PASS" for c in r["cases"]), "defects": len(r["defects"])})
    return JSONResponse(out)


@asynccontextmanager
async def life(_):
    yield
    await body.close_owned()


def main() -> None:
    if not config.WINCAP.exists():
        raise SystemExit("platform/bridge/wincap 이 없습니다. ./start.sh 로 실행하세요.")
    config.RUNS.mkdir(exist_ok=True)
    bedrock.register()
    app = Starlette(lifespan=life, routes=[
        Route("/api/games", games), Route("/api/windows", open_windows), Route("/api/runs", runs), WebSocketRoute("/ws", ws),
        Mount("/runs", StaticFiles(directory=config.RUNS)), Mount("/", Fresh(directory=config.WEB, html=True))])
    print(f"게임 QA 플랫폼: http://localhost:{config.PORT}")
    uvicorn.run(LocalOnly(app), host=config.HOST, port=config.PORT, log_level="warning", ws_max_size=2**20)


if __name__ == "__main__":
    main()

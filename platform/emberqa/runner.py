"""Run orchestration: design -> start game -> act -> judge from pictures -> reproduce -> report. Game-agnostic."""
import asyncio
import io
import json
import time
import traceback
from datetime import datetime

from freefall.providers.base import ProviderError
from PIL import Image

from . import combat, config, design, learn, live, lumine, profiles, study
from .agent import Agent, Stopped
from .bedrock import explain
from .body import Body, TargetError, windows
from .report import write_report

MAX_SHOTS = 16  # pictures per judgement


def small(j: bytes) -> bytes:
    im = Image.open(io.BytesIO(j)); im.thumbnail((1568, 1000))
    o = io.BytesIO(); im.save(o, "JPEG", quality=82)
    return o.getvalue()


class Crashed(RuntimeError):
    pass


class Runner:
    def __init__(self, body: Body, emit):
        self.body, self.emit = body, emit
        self.agent = Agent(body, emit)
        self.task: asyncio.Task | None = None
        self.run: dict | None = None
        self.user_front = None
        self.live: live.Live | None = None
        self.heard: list[str] = []  # said while the game was still being studied
        self.studying = False

    @property
    def busy(self) -> bool:
        return bool(self.task and not self.task.done())

    def launch(self, coro) -> None:
        if self.busy:
            coro.close()
            return self.emit("error", text="이미 실행 중입니다. 먼저 중지하세요.")
        self.agent.stop = False
        self.task = asyncio.create_task(self._guard(coro))

    async def _guard(self, coro) -> None:
        self.user_front = next((w["pid"] for w in await windows() if self.body.is_front(w["pid"])), None)
        try:
            await coro
        except Stopped:
            self.emit("status", text="중지됨")
        except Exception as e:
            if not isinstance(e, (TargetError, ProviderError)):
                traceback.print_exc()
            self.emit("error", text=str(e) if isinstance(e, RuntimeError) else explain(e))
        finally:
            self.agent.monitor = self.agent.on_acted = None
            if self.body.win and (self.body.ex.held.keys or self.body.ex.held.button):
                self.body.ex.release_all()
            self.body.sleep_target()
            if self.body.mode == "foreground" and self.user_front:
                self.body.raise_(self.user_front)  # give the screen back
            self.emit("idle")

    async def stop(self) -> None:
        self.agent.stop = True

    async def boot(self, prof: dict, args: list[str], fresh: bool) -> None:
        """Attach, then wait until the picture has settled: loading screens differ from game to game."""
        await self.body.open(prof, args, fresh)
        if fresh:
            await asyncio.sleep(prof.get("boot_seconds", 3.5))

    async def connect(self, pid: str, build: str) -> None:
        prof = profiles.load(pid)
        self.emit("status", text=f"{prof['name']} 창에 연결하는 중")
        await self.boot(prof, self._build(prof, build)["args"], fresh=prof["restart"])
        self.emit("target", game=pid, build=build, name=prof["name"])

    def _build(self, prof: dict, build: str) -> dict:
        return next((b for b in prof["builds"] if b["id"] == build), {"id": "", "label": "현재 설치본", "args": []})

    async def learn(self, pid: str, touch: bool) -> None:
        """Fill in the controls from the game as it is on screen now. The user reviews the text before saving it."""
        prof = profiles.load(pid)
        self.emit("status", text="게임 화면을 보고 파악하는 중")
        await self.boot(prof, self._build(prof, "")["args"], fresh=False)
        await asyncio.sleep(.5)
        if touch:
            text = await learn.probe(self.agent, prof, self.emit)
        else:
            text = learn.to_text(await learn.look(self.body, prof))
        self.emit("learned", game=pid, controls=text)

    def tell(self, text: str) -> None:
        """The user speaks while something is running."""
        self.emit("told", text=text)
        if self.live:
            self.live.tell(text)
        elif self.studying:
            self.heard.append(text)
        elif self.agent.acting:
            self.agent.inbox.append(text)
        else:
            self.emit("feedback", text="테스트 목록을 실행하는 중에는 지시로 내용을 바꿀 수 없습니다. 중지한 뒤 다시 시키세요")

    async def command(self, text: str, pid: str, lead: str = "off") -> None:
        prof = self.agent.prof = profiles.load(pid)
        if not self.body.win or not self.body.alive():
            await self.connect(pid, "")
        t = time.monotonic()
        self.emit("cmd_start", text=text)
        d = config.RUNS / "commands" / datetime.now().strftime("%Y%m%d-%H%M%S")
        d.mkdir(parents=True)
        emit, lines = self.agent.emit, [f"{text}  ({prof['name']})"]

        def tee(kind, **k):
            if kind in ("action", "say", "feedback", "status", "lead", "finding", "learned_now"):
                lines.append(f"{time.monotonic() - t:6.1f} {kind:8} {k.get('line') or k.get('text') or k.get('title')}")
            emit(kind, **k)

        async def film():
            for n in range(3600):
                if j := self.body.shot():  # empty for a moment while the picture is being switched
                    (d / f"{n:03d}.jpg").write_bytes(small(j))
                await asyncio.sleep(1)

        self.agent.emit, filmer = tee, asyncio.create_task(film())
        ok, why, self.studying, self.heard = False, "중단됨", True, []
        try:
            fast = prof["pace"] == "realtime" and combat.allowed(prof)
            for n in range(40):  # the model needs about two minutes after a start
                if not fast or await lumine.reachable():
                    break
                if n == 0:
                    tee("status", text="Lumine 2 서버가 준비되기를 기다리는 중 (최대 3분)")
                await self.agent.rest(4)
            else:
                fast = False; tee("feedback", text="Lumine 2 서버에 연결되지 않아 느린 Claude 방식으로 진행합니다")
            if fast:
                await self.body.follow()
                await live.Live(self.agent, prof, d, lead).fit_window()  # first, so that what is learned stays where it was read
                try:
                    prof = self.agent.prof = study.apply({**prof, "learned": await study.refresh(self.agent, prof, tee)})
                except (RuntimeError, ValueError) as e:  # fall back to what the profile says
                    tee("feedback", text=f"게임에서 조작법을 읽지 못해 저장된 조작법을 씀: {e}")
                    prof = self.agent.prof = {**prof, "play_controls": prof.get("play_controls") or prof["controls"] or "Not documented: work it out from the screen."}
                self.live, self.studying = live.Live(self.agent, prof, d, lead), False
                self.live.early(self.heard); self.heard = []
                why = await self.live.run(text); ok = True
            else:
                self.studying, self.agent.acting = False, True
                self.agent.inbox += self.heard
                ok, why = await self.agent.act(text, timeout=240, max_turns=90)
        finally:
            filmer.cancel(); self.agent.emit = emit; self.live = None; self.agent.acting = self.studying = False
            (d / "log.txt").write_text("\n".join([*lines, f"{time.monotonic() - t:6.1f} end      {ok} {why}"]))
        self.emit("cmd_end", ok=ok, text=why, seconds=round(time.monotonic() - t, 1))

    # ------------------------------------------------------------ suite
    async def suite(self, pid: str, tests: list[str], build: str, reproduce: bool = True) -> None:
        prof = self.agent.prof = profiles.load(pid)
        b = self._build(prof, build)
        rid = datetime.now().strftime("%Y%m%d-%H%M%S")
        d = config.RUNS / rid
        (d / "evidence").mkdir(parents=True)
        run = self.run = {"id": rid, "game": {"id": pid, "name": prof["name"]}, "build": {"key": b["id"], "label": b["label"]}, "input": prof["input"], "started": datetime.now().isoformat(timespec="seconds"), "status": "running",
                          "engine": {"actor": config.FAST_MODEL, "judge": config.SMART_MODEL}, "cases": [{"id": f"TC-{i:03d}", "request": t, "title": t, "status": "queued"} for i, t in enumerate(tests, 1)]}
        self.emit("run", run=run)
        gate, judging = asyncio.Semaphore(4), {}

        async def plan(c):
            async with gate:
                c["status"] = "designing"; self.emit("case", case=c)
                try:
                    c.update(await design.compile_case(c["request"], prof)); c["status"] = "ready"
                except Exception as e:
                    c.update(status="done", verdict="BLOCKED", reason="테스트 설계 실패: " + (str(e) if isinstance(e, RuntimeError) else explain(e)))
                self.emit("case", case=c)

        plans = [asyncio.create_task(plan(c)) for c in run["cases"]]
        try:
            for c, p in zip(run["cases"], plans):
                while not p.done():
                    await self.agent.tick(); await asyncio.wait({p}, timeout=.2)
                if c["status"] != "done":
                    shots = await self._act(c, prof, b, d)
                    if shots:  # pictures are judged while the next test is already playing
                        judging[c["id"]] = asyncio.create_task(self._judge(c, prof, shots))
            await self._settle(judging)
            for c in run["cases"]:
                if c["verdict"] == "FAIL" and reproduce:
                    self.emit("status", text=f"{c['id']} 결함 재현 확인 중")
                    again = {k: c[k] for k in ("id", "request", "title", "category", "priority", "preset", "expected")} | {"steps": [{"text": s["text"], "fast": s["fast"], "seconds": s["seconds"]} for s in c["steps"]]}
                    shots = await self._act(again, prof, b, d, retry=True)
                    if shots:
                        t = asyncio.create_task(self._judge(again, prof, shots, quiet=True))
                        await self._settle({"r": t})
                    c["reproduced"] = {"FAIL": True, "PASS": False}.get(again["verdict"])
                    if again["verdict"] == "PASS":
                        c["verdict"], c["reason"] = "FLAKY", c["reason"] + " (재실행에서는 통과: 간헐적 결함이거나 판정 착오일 수 있음)"
                    self.emit("case", case=c)
            run["status"] = "finished"
        except BaseException as e:
            run["status"] = "stopped"
            for c in run["cases"]:
                if c["status"] != "done":
                    c.update(status="done", verdict="SKIPPED", reason="사용자가 실행을 중지함" if isinstance(e, Stopped) else str(e) or "실행 중단")
                    self.emit("case", case=c)
            raise
        finally:
            for t in [*plans, *judging.values()]:
                t.cancel()
            run["finished"] = datetime.now().isoformat(timespec="seconds")
            run["defects"] = [{**c["defect"], "case": c["id"], "reproduced": c.get("reproduced")} for c in run["cases"] if c.get("verdict") in ("FAIL", "FLAKY") and c.get("defect")]
            run["defects"].sort(key=lambda x: x["severity"])
            for i, x in enumerate(run["defects"], 1):
                x["id"] = f"BUG-{i:03d}"
            lat = sorted(x for c in run["cases"] for x in c.get("metrics", {}).get("latencies", []))
            run["latency_p50"] = lat[len(lat) // 2] if lat else None
            write_report(run, d)
            self.emit("run", run=run)

    async def _settle(self, tasks: dict) -> None:
        while pend := [t for t in tasks.values() if not t.done()]:
            if self.agent.stop:
                raise Stopped
            await asyncio.wait(pend, timeout=.2)

    @staticmethod
    def _where(c: dict, i: int) -> str:
        """The whole plan with the current step marked: without it the tester runs ahead or forgets what is done."""
        L = [f"{c['title']}. Steps of this test:"]
        for j, s in enumerate(c["steps"]):
            L.append(f"{j + 1}. {s['text']}" + (f" [DONE: {s.get('note') or 'keys pressed'}]" if j < i else " [NOW: do this one only]" if j == i else " [LATER: not yet]"))
        return "\n".join(L)

    # ------------------------------------------------------------ one test
    async def _act(self, c: dict, prof: dict, b: dict, d, retry: bool = False) -> list | None:
        """Play the test. Returns the pictures to judge, or None when the verdict is already clear."""
        a, t0, n0 = self.agent, time.monotonic(), self.body.inputs
        tag = c["id"] + ("-retry" if retry else "")
        c.update(status="running", log=[], step=-1, shots=[], retrying=retry)
        self.emit("case", case=c)
        shots, reel, dark, tasks = [], [], [0.0], []

        def snap(label, key):
            f = f"{tag}-{len(shots):02d}.jpg"
            j = self.body.shot()
            (d / "evidence" / f).write_bytes(j)
            shots.append((label, j, key, time.monotonic()))
            c["shots"].append({"file": f, "label": label})

        def watch():
            if self.body.win and not self.body.running():
                raise Crashed

        async def film():
            while True:
                if len(reel) < 300:
                    reel.append(self.body.shot())
                if reel and len(reel) % 2 == 0:
                    dark[0] = dark[0] + 1 if self.body.black() else 0
                await asyncio.sleep(.5)

        async def after(line):
            for s in (.35, .9):
                await asyncio.sleep(s)
                snap(f"'{line}' 입력 {'직후' if s < .5 else '1초 뒤'}", False)

        a.lat, a.calls = [], 0
        start = next((p for p in prof["presets"] if p["id"] == c["preset"]), {"args": []})
        filmer = None
        try:
            await self.boot(prof, [*b["args"], *start["args"]], fresh=prof["restart"])
            a.monitor, a.on_acted = watch, lambda line: tasks.append(asyncio.create_task(after(line)))
            a.on_line = lambda t: c["log"].append(f"[{c['step'] + 1}] {t}")
            self.body.on_mid = lambda: snap("드래그 도중", False)
            filmer = asyncio.create_task(film())
            snap("시작 상태", True)
            for i, s in enumerate(c["steps"]):
                ts = time.monotonic(); c["step"] = i
                self.emit("step", case=c["id"], index=i, text=s["text"], status="running")
                how, ok, why = "fast", True, ""
                if s["fast"]:
                    for line in s["fast"]:
                        await self.body.follow()
                        await a.run_line(line, self.body.view(), "fast")
                    await a.rest(.6)
                else:
                    how = "actor"
                    ok, why = await a.act(s["text"], timeout=max(20, min(240, s.get("seconds", 60))), context=self._where(c, i))
                    c["log"].append(f"[{i + 1}] tester's note: {why}")
                await self.body.follow()
                snap(f"{i + 1}단계 끝: {s['text']}", True)
                s.update(ok=bool(ok), how=how, seconds=round(time.monotonic() - ts, 1), note=why)
                self.emit("step", case=c["id"], index=i, text=s["text"], status="ok" if ok else "fail", how=how, seconds=s["seconds"])
                if not ok:
                    break
            await a.rest(1)
            snap("종료 상태", True)
            crash = None
        except Crashed:
            crash = {"title": "게임이 갑자기 종료됨", "severity": "S1", "expected": "게임이 계속 실행된다", "actual": "테스트 중 게임 프로세스가 사라졌다", "repro": [s["text"] for s in c["steps"][:c["step"] + 1]], "suspect": "알 수 없음 (콘솔 앱의 충돌 보고서 확인 필요)"}
        finally:
            a.monitor = a.on_acted = a.on_line = self.body.on_mid = None
            for t in tasks:
                t.cancel()
            if filmer:
                filmer.cancel()
            for j, f in enumerate(reel):
                (d / "evidence" / f"{tag}-r{j:03d}.jpg").write_bytes(f)
            c["reel"] = {"prefix": tag + "-r", "count": len(reel)}
            c["metrics"] = {"seconds": round(time.monotonic() - t0, 1), "inputs": self.body.inputs - n0, "model_calls": a.calls, "latencies": a.lat}
        if not crash and dark[0] >= 5:
            crash = {"title": "화면이 검게 멈춤", "severity": "S1", "expected": "게임 화면이 보인다", "actual": "5초 넘게 검은 화면", "repro": [s["text"] for s in c["steps"][:c["step"] + 1]], "suspect": "렌더링 또는 로딩"}
        if crash:
            c.update(status="done", verdict="FAIL", confidence="high", reason=crash["actual"], defect=crash, judged_by="실행 감시", checks=[])
            if not retry:
                self.emit("case", case=c)
            return None
        c["status"] = "judging"; self.emit("case", case=c)
        must = [s for s in shots if s[2]]
        extra = [s for s in shots if not s[2]]
        room = max(0, MAX_SHOTS - len(must))
        if len(extra) > room:
            extra = [extra[round(k * (len(extra) - 1) / max(1, room - 1))] for k in range(room)]
        return [(s[0], small(s[1])) for s in sorted(must[-MAX_SHOTS:] + extra, key=lambda s: s[3])]

    async def _judge(self, c: dict, prof: dict, shots: list, quiet: bool = False) -> None:
        try:
            v = await design.judge(c, prof, shots)
            if v["verdict"] == "FAIL" and v["confidence"] == "low":
                v["verdict"], v["defect"], v["reason"] = "BLOCKED", None, "확신이 낮아 결함으로 올리지 않음: " + v["reason"]
            c.update(v)
        except Exception as e:
            c.update(verdict="BLOCKED", confidence="low", defect=None, checks=[], reason="판정하지 못함: " + (str(e) if isinstance(e, RuntimeError) else explain(e)))
        c.update(status="done", judged_by=f"화면 {len(shots)}장")
        if not quiet:
            self.emit("case", case=c)

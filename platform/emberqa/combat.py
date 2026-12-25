"""Find, reach and fight enemies in a tab-target 3D game, from the picture alone.

A model looks once to find the bars on the HUD and the keys to use (`calibrate`). After that a local loop reads those
pixels many times a second and reacts without a model; the slow actor is only asked for the way when no enemy is near.
"""
import asyncio
import io
import re
import time

import numpy as np
from freefall.act.events import OSEvent
from freefall.act.keys import KEY_CODES, normalize_key
from PIL import Image

from .bedrock import structured
from .design import ARR, ENUM, S, STR
from .learn import img

ONLINE = re.compile(r"blizzard|battle|worldofwarcraft|riotgames|valve|steam|epicgames|roblox|ncsoft|nexon|krafton", re.I)
NUM, BOOL = {"type": "number"}, {"type": "boolean"}
BOX = S(x=NUM, y=NUM, w=NUM, h=NUM)
OPT = lambda t: {"anyOf": [t, {"type": "null"}]}
HUD = S(player_hp=BOX, player_mp=OPT(BOX), target_hp=OPT(BOX), target_selected=BOOL, plate_colors=ARR(ENUM("red", "yellow", "green", "blue")), target_dead=BOOL, selected_mark=ENUM("yellow", "white", "none"),
        keys=S(target=STR, attack=ARR(S(key=STR, kind=ENUM("melee", "ranged", "area"), cooldown=NUM, cast=NUM)), heal=OPT(STR), mana=OPT(STR), loot=OPT(STR), forward=STR, back=STR, turn_left=STR, turn_right=STR, jump=OPT(STR)))
CAL = """You set up a screen-reading combat helper for a 3D game with target selection. Coordinates are pixels in the screenshot.
player_hp / player_mp / target_hp: the tight inner rectangle of each bar's full extent (filled and empty part, without border or name) on the HUD unit frames, not the small bars over characters' heads. null if not shown.
target_selected: a target frame is shown now. target_dead: the selected target is dead (empty bar, or a word for dead on it). plate_colors: colours of the health bars floating over creatures that can be attacked; include the usual ones of this game even if not visible now (often red = hostile, yellow = neutral), never the colour of friendly ones. selected_mark: colour of the outline that marks the selected creature's floating bar.
keys, from the documented controls and the action bar: attack = every attack worth using against one enemy, best opener first, with cooldown in seconds (0 for a basic or repeating attack) and cast = seconds the character must stand still for it (0 if instant; most caster spells in online RPGs take 1.5 to 2.5; use 0 when neither the screen, the controls nor your knowledge of this very game says it has a cast time). area = hits everything around the character. Single key names like 1, tab, w, space."""
HUE = {"red": 0, "orange": 28, "yellow": 52, "green": 120, "blue": 220}


def allowed(prof: dict) -> bool:
    return not ONLINE.search(prof["bundle"] + prof["name"]) or prof.get("approved_env") is True


def hsv(a: np.ndarray) -> tuple:
    a = a.astype(np.float32) / 255
    mx, mn = a.max(-1), a.min(-1)
    d = np.maximum(mx - mn, 1e-6)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    h = np.where(mx == r, (g - b) / d % 6, np.where(mx == g, (b - r) / d + 2, (r - g) / d + 4)) * 60
    return h, (mx - mn) / np.maximum(mx, 1e-6), mx


near = lambda h, ref, tol: np.abs((h - ref + 180) % 360 - 180) < tol


async def calibrate(body, prof: dict) -> dict:
    f = body.view()
    r = await structured(CAL, [img(f.jpeg), {"type": "text", "text": f"Screenshot {f.width}x{f.height}. Game: {prof['name']}\nControls: {prof['controls']}"}], HUD, effort="medium")
    for k in ("player_hp", "player_mp", "target_hp"):
        if r[k]:
            b = r[k]; r[k] = [b["x"] / f.width, b["y"] / f.height, b["w"] / f.width, b["h"] / f.height]
    return r


class Combat:
    def __init__(self, agent, hud: dict):
        self.a, self.b, self.hud = agent, agent.b, hud
        k = hud["keys"]
        self.k = {n: (normalize_key(v) if v else None) for n, v in k.items() if n != "attack"}
        self.attacks = [{**x, "key": normalize_key(x["key"]), "t": 0.0} for x in k["attack"] if normalize_key(x["key"]) in KEY_CODES]
        self.held: set[str] = set()
        self.ref: dict = {}
        self.turn_ms = 550.0  # key time that moves the view by one screen width; measured before the hunt
        self.turned = 0.0     # seconds spent turning, for the log
        self.frames = 0
        self.findings: list[str] = []

    # ------------------------------------------------------------ eyes
    def look(self) -> np.ndarray:
        im = Image.open(io.BytesIO(self.b.shot())); im.draft("RGB", (1000, 500))
        self.frames += 1
        return np.asarray(im.convert("RGB"))

    def bar(self, a: np.ndarray, name: str) -> float | None:
        """Filled share of a HUD bar, or None when the bar is not on screen."""
        box = self.hud.get(name)
        if not box:
            return None
        H, W = a.shape[:2]
        x0, x1 = int(box[0] * W), int((box[0] + box[2]) * W)
        y0, h = box[1] * H, box[3] * H
        px = a[int(y0 + h * .1):max(int(y0 + h * .9), int(y0 + h * .1) + 1), x0:x1]
        h_, sat, v = hsv(px)
        lit = (sat > .45) & (v > .22)
        if name not in self.ref:
            # learn the bar's colour only from something that is a bar: even, solid and starting at the left edge
            for part in (slice(0, max(6, px.shape[1] // 4)), slice(None)):  # text may hide the left end: then the whole bar
                l, hues = lit[:, part], h_[:, part][lit[:, part]]
                if (l.mean(0) > .3).mean() > (.75 if part.stop else .5) and np.percentile(np.abs((hues - np.median(hues) + 180) % 360 - 180), 80) <= 14:
                    break
            else:
                return self._empty(a, box, px) if name == "target_hp" else None
            self.ref[name] = float(np.median(hues))
        on = (lit & near(h_, self.ref[name], 24)).mean(0) > .3  # numbers on the bar cover only part of a column
        n = len(on)
        if not on[: max(3, int(n * .34))].any():
            return self._empty(a, box, px) if name == "target_hp" else 0.0
        gap = max(4, int(n * .34)); last = 0  # bridge the width of a number, not more
        for i in np.nonzero(on)[0]:
            if i - last > gap:
                break
            last = i
        return min(1.0, (last + 1) / n)

    def _empty(self, a, box, px) -> float | None:
        """0 for an empty bar in a target frame, None when no frame is there."""
        dark = (px.mean(-1) < 70).mean() > .6
        return 0.0 if dark and self._framed(a, box) else None

    def _framed(self, a, box) -> bool:
        """Is a frame drawn around this box (a dead target's frame), or is it just the scene?"""
        H, W = a.shape[:2]
        x0, x1, y0, y1 = int(box[0] * W), int((box[0] + box[2]) * W), int(box[1] * H), int((box[1] + box[3]) * H)
        inside = a[y0:y1, x0:x1].mean((0, 1)); line = a[max(0, y1):y1 + 3, x0:x1].mean((0, 1))
        return bool(np.abs(inside - line).sum() > 1.5 and np.median(np.abs(a[y0:y1, x0:x1].astype(int) - inside)) < 14)

    def plates(self, a: np.ndarray) -> list[dict]:
        """Floating health bars in the world: flat horizontal strips in the enemy colour."""
        H, W = a.shape[:2]
        h, s, v = hsv(a)
        res = []
        for c in self.hud["plate_colors"]:  # one colour at a time: the mark around the selected bar may have another's colour
            m = near(h, HUE[c], 11) & (s > .78) & (v > .23)
            m[: int(H * .05)] = False
            for k in ("player_hp", "player_mp", "target_hp"):
                if b := self.hud.get(k):
                    m[int((b[1] - .03) * H):int((b[1] + b[3] + .02) * H), int((b[0] - .02) * W):int((b[0] + b[2] + .02) * W)] = False
            out = []
            for y in range(int(H * .05), int(H * .86)):
                row = m[y]
                if row.sum() < W * .012:
                    continue
                d = np.diff(np.concatenate(([0], row.view(np.int8), [0])))
                for x0, x1 in zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]):
                    w = x1 - x0
                    if w < W * .012 or w > W * .2:
                        continue
                    for p in out:
                        if abs(p["x0"] - x0) < 5 and y - p["y1"] <= 2 and abs(p["w"] - w) < max(6, w * .3):
                            p["y1"], p["w"] = y, max(p["w"], w)
                            break
                    else:
                        out.append({"x0": x0, "y0": y, "y1": y, "w": w})
            for p in out:
                t = p["y1"] - p["y0"] + 1
                if not 3 <= t <= H * .03 or p["w"] < t * 1.6 or p["w"] < W * .012:
                    continue
                strip = a[p["y0"]:p["y1"] + 1, p["x0"]:p["x0"] + p["w"]]
                sh, ss, sv = hsv(strip)
                ref = np.median(sh)
                if np.abs((sh - ref + 180) % 360 - 180).mean() > 6 or ss.std() > .13 or np.abs(np.diff(sv.mean(0))).mean() > .035:
                    continue  # flames, leaves and cloth are never this even along a line
                cols = slice(p["x0"], p["x0"] + p["w"])
                if m[max(0, p["y0"] - 3), cols].mean() > .6 or m[min(H - 1, p["y1"] + 3), cols].mean() > .6:
                    continue  # part of something bigger, like the red edge of a hurt screen
                cx, cy = (p["x0"] + p["w"] / 2) / W, p["y0"] / H
                if abs(cx - .5) < .07 and cy > .45 and p["w"] < W * .035:
                    continue  # our own character stands here
                pad = a[max(0, p["y0"] - 5):p["y1"] + 7, max(0, p["x0"] - 5):p["x0"] + p["w"] + 7]
                hh, ss, vv = hsv(pad)
                mark = {"yellow": near(hh, 48, 14) & (ss > .5) & (vv > .7), "white": (ss < .18) & (vv > .8)}.get(self.hud["selected_mark"])
                res.append({"x": (p["x0"] + p["w"] / 2) / W, "y": p["y0"] / H, "w": p["w"] / W, "sel": bool(mark is not None and mark.mean() > .1)})
        if box := self.marked(h, s, v):
            res = [q for q in res if abs(q["x"] - box["x"]) > .02 or abs(q["y"] - box["y"]) > .02] + [box]
        return res

    def marked(self, h, s, v) -> dict | None:
        """The outline around the selected creature's bar: two level lines of the same length, one just above the other."""
        mk = self.hud["selected_mark"]
        if mk == "none":
            return None
        m = near(h, HUE["yellow"] - 6, 14) & (s > .45) & (v > .75) if mk == "yellow" else (s < .16) & (v > .82)
        H, W = m.shape
        for b in (self.hud.get(k) for k in ("player_hp", "player_mp", "target_hp")):
            if b:
                m[int((b[1] - .06) * H):int((b[1] + b[3] + .03) * H), int((b[0] - .03) * W):int((b[0] + b[2] + .03) * W)] = False
        lines = []
        for y in np.nonzero(m[int(H * .05):int(H * .8)].sum(1) > W * .03)[0] + int(H * .05):
            d = np.diff(np.concatenate(([0], m[y].view(np.int8), [0])))
            for x0, x1 in zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]):
                if W * .03 < x1 - x0 < W * .2:
                    for y0, a0, a1 in lines:
                        if H * .006 < y - y0 < H * .035 and abs(a0 - x0) < 4 and abs(a1 - x1) < 4:
                            return {"x": (x0 + x1) / 2 / W, "y": y0 / H, "w": (x1 - x0) / W, "sel": True}
                    lines.append((y, x0, x1))
        return None

    # ------------------------------------------------------------ hands
    async def down(self, *keys) -> None:
        """Hold exactly these keys."""
        want = {k for k in keys if k}
        if want != self.held:
            await self.b.ready()
        for k in self.held - want:
            self.b.hands.post(OSEvent("key_up", key=k, keycode=KEY_CODES[k]))
        for k in want - self.held:
            self.b.hands.post(OSEvent("key_down", key=k, keycode=KEY_CODES[k]))
        self.held = want

    async def tap(self, key: str | None) -> None:
        if key:
            await self.b.ready()
            self.b.hands.post(OSEvent("key_down", key=key, keycode=KEY_CODES[key])); self.b.hands.post(OSEvent("key_up", key=key, keycode=KEY_CODES[key]))

    async def turn(self, e: float, moving: bool = False) -> None:
        """Turn by e screen widths (right is positive), then wait for a picture taken after the turn."""
        sec = min(.9, max(.03, abs(e) * self.turn_ms / 1000 * .85))  # a little short: overshooting makes it swing
        self.turned += sec
        await self.down(self.k["turn_right"] if e > 0 else self.k["turn_left"], self.k["forward"] if moving else None)
        await self.a.rest(sec)
        await self.down(self.k["forward"] if moving else None)
        await self.fresh()

    async def fresh(self) -> None:
        t = self.b.clock.now() + .07
        for _ in range(12):
            f = self.b.ring.newest()
            if f and f.t > t:
                return
            await asyncio.sleep(.025)

    async def measure_turn(self) -> None:
        """Tap the turn key and see how far the scenery slides, so later turns end where they should."""
        def profile():
            a = self.look().mean(-1); H = a.shape[0]
            g = np.diff(a[int(H * .12):int(H * .45)], axis=1)
            return (g - g.mean(1, keepdims=True)) / (g.std(1, keepdims=True) + 1e-3)
        got = []
        for key in ("turn_right", "turn_left"):
            p0 = profile(); W = p0.shape[1]
            await self.down(self.k[key]); await self.a.rest(.1); await self.down(); await self.fresh(); await asyncio.sleep(.08)
            p1 = profile(); best = (0.0, 0)
            for d in range(int(W * .02), int(W * .5), 3):
                x, y = (p0[:, d:], p1[:, :-d]) if key == "turn_right" else (p0[:, :-d], p1[:, d:])
                c = float((x * y).mean())
                if c > best[0]:
                    best = (c, d)
            if best[0] > .12:
                got.append(100 / (best[1] / W))
        if got:
            self.turn_ms = float(np.clip(np.mean(got), 250, 1500))

    # ------------------------------------------------------------ the hunt
    async def hunt(self, goal: int, sec: float) -> str:
        t0 = time.monotonic(); end = t0 + sec
        kills = fails = heals = 0
        try:
            await self.measure_turn()
            while kills < goal and time.monotonic() < end:
                await self.rest_up(end)
                if not await self.acquire():
                    fails += 1
                    self.a.emit("feedback", text="주변에 적이 안 보여 길을 찾는 중")
                    await self.down()
                    ok, why = await self.a.act("적(적대적 이름표가 붙은 몬스터)이 가까이 보이는 곳까지 이동한다. 미니맵과 지형을 참고하고, 화면에 적 이름표가 보이면 바로 done.", timeout=min(30, end - time.monotonic()), max_turns=9)
                    if fails >= 4:
                        break
                    continue
                r = await self.fight(end)
                if r == "dead":
                    kills += 1; fails = 0
                    self.a.emit("feedback", text=f"처치 {kills}/{goal}")
                    if self.a.on_acted:
                        self.a.on_acted(f"{kills}번째 처치")
                    await self.loot()
                elif r == "player_dead":
                    return self.report(kills, goal, t0, heals, "주인공 사망으로 중단")
        finally:
            await self.down()
        return self.report(kills, goal, t0, heals, "")

    def report(self, kills, goal, t0, heals, why) -> str:
        s = time.monotonic() - t0
        return f"사냥: 대상으로 잡은 적 {kills}/{goal}마리 처치(범위 공격에 함께 죽은 적은 세지 않음), {s:.0f}초, 화면 판독 초당 {self.frames / max(s, 1):.0f}회, 회전 {self.turned:.0f}초" + (f", {why}" if why else "") + ("; 확인이 필요한 장면(조작 실패일 수 있음): " + " / ".join(self.findings) if self.findings else "")

    async def rest_up(self, end) -> None:
        """Between fights: drink rather than start the next one half dead."""
        hp = self.bar(self.look(), "player_hp")
        if hp is not None and hp < .5 and self.k["heal"]:
            await self.tap(self.k["heal"]); await self.a.rest(.6)

    async def acquire(self) -> bool:
        for i in range(9):
            await self.tap(self.k["target"]); await self.a.rest(.22)
            a = self.look(); hp = self.bar(a, "target_hp")
            if hp is not None and hp > .01:
                return True
            p = self.plates(a)
            if p:  # seen but out of reach: face it once, then walk to it
                e = max(p, key=lambda q: q["w"])["x"] - .5
                if abs(e) > .12:
                    await self.turn(e, moving=True)
                await self.down(self.k["forward"]); await self.a.rest(.8); await self.down()
            elif i in (2, 5, 8):  # nothing around: some steps, then look again
                await self.down(self.k["forward"]); await self.a.rest(1.3); await self.down()
            else:
                await self.turn(.8)
        return False

    async def fight(self, end) -> str:
        start = hit_t = time.monotonic(); low = 1.0; gone = 0; last_img = None; stuck = 0; casting = 0.0; patience = .9 + max([x.get("cast", 0) for x in self.attacks] + [0]) * 1.6; heal_t = mana_t = 0.0; engaged = False
        for x in self.attacks:
            x["on"] = False
        unseen_t, sweep = None, 0
        while time.monotonic() < end:
            await self.a.tick()
            now = time.monotonic(); a = self.look(); me, hp = self.bar(a, "player_hp"), self.bar(a, "target_hp")
            if me is not None and me <= .005:
                return "player_dead"
            if me is not None and me < .42 and self.k["heal"] and now - heal_t > 1.6:
                await self.tap(self.k["heal"]); heal_t = now
            mp = self.bar(a, "player_mp")
            if mp is not None and mp < .15 and self.k["mana"] and now - mana_t > 4:
                await self.tap(self.k["mana"]); mana_t = now
            if hp is None or hp <= .012:
                gone += 1
                if gone >= 3:
                    return "dead" if engaged and low < .55 else "lost"
                await asyncio.sleep(.05); continue
            gone = 0
            if hp < low - .008:
                low, hit_t, engaged, sweep = hp, now, True, 0
            pl = self.plates(a); sel = [p for p in pl if p["sel"]]
            self.marks = getattr(self, "marks", False) or bool(sel)
            # once this game has shown us its selection mark, an unmarked bar is somebody else
            t = sel[0] if sel else None if self.marks or not pl else min(pl, key=lambda p: abs(p["x"] - .5))
            quiet = now - hit_t  # how long the target has taken no damage
            # --- face it
            if t:
                unseen_t, sweep = None, 0; e = t["x"] - .5
                if abs(e) > (.06 if quiet > .8 else .13):
                    await self.turn(e, moving=quiet > patience + .3 and abs(e) < .3 and now > casting)
            else:
                # The target frame is there but its bar in the world is not: usually dark, close or hidden, seldom behind us.
                # Keep attacking while damage lands; then a step forward; only then look right, left, and behind, once each.
                unseen_t = unseen_t or now
                if now - max(unseen_t, hit_t) > patience + .5 and now > casting:
                    if sweep >= 5 or (sweep and pl):
                        return "lost"  # the target key picks one we can see
                    if sweep == (2 if engaged else 0):
                        await self.down(self.k["forward"]); await self.a.rest(.5); await self.down()
                    else:
                        await self.turn([.6, -1.2, .3, 1.5, 1.2][sweep] if engaged else [0, .5, -1.0, 1.7, 1.0][sweep])
                    sweep += 1; unseen_t = time.monotonic() - patience + .1
            # --- close in while nothing lands
            if t and abs(t["x"] - .5) < .2 and quiet > patience and now > casting:
                await self.down(self.k["forward"])
                small = a[::24, ::24].astype(np.int16)
                if last_img is not None and last_img.shape == small.shape and np.abs(small - last_img).mean() < 2.2:
                    stuck += 1
                    if stuck > 5:
                        await self.tap(self.k["jump"]); await self.turn(.3 if int(now) % 2 else -.3, moving=True); await self.a.rest(.5); stuck = 0
                last_img = small
            elif self.held:
                await self.down()
            # --- attack
            many = len([p for p in pl if p["y"] > .3 and abs(p["x"] - .5) < .4]) >= 2
            for s in self.attacks:
                if now < casting or now - s["t"] < max(1.2, s["cooldown"]) or (s["kind"] == "area" and (not many or quiet > 1.5)):
                    continue
                if s["kind"] == "melee" and not s["cooldown"] and s["on"] and quiet < 4:
                    continue  # auto-attack runs by itself; in some games a second press turns it off
                if s.get("cast"):
                    await self.down()  # moving would cancel it
                    casting = now + s["cast"] + .15
                s["t"], s["on"] = now, True; await self.tap(s["key"]); break
            if now - start > 9 + patience * 2 and not engaged:
                self.findings.append(f"대상을 {now - start:.0f}초간 공격했지만 체력이 줄지 않음")
                return "lost"
            if engaged and quiet > 9:
                self.findings.append(f"전투 중 대상 체력이 9초간 {low * 100:.0f}%에서 멈춤"); return "lost"
            await self.a.rest(.03)
        return "timeout"

    async def loot(self) -> None:
        if self.k["loot"]:
            await self.down(self.k["forward"]); await self.a.rest(.35); await self.down()
            for _ in range(3):
                await self.tap(self.k["loot"]); await self.a.rest(.25)

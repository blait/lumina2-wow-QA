"""Test design and judgement. Everything about the game comes from its profile; verdicts come from the pictures."""
import base64
import hashlib
import json

from . import config
from .bedrock import structured

S = lambda **p: {"type": "object", "properties": p, "required": list(p), "additionalProperties": False}
STR = {"type": "string"}
ENUM = lambda *v: {"type": "string", "enum": list(v)}
ARR = lambda x: {"type": "array", "items": x}


def case_schema(presets):
    return S(title=STR, category=ENUM("smoke", "functional", "combat", "ui", "economy", "progression", "save", "boundary"), priority=ENUM("P0", "P1", "P2"),
             preset=ENUM(*[p["id"] for p in presets] or ["none"]), steps=ARR(S(text=STR, fast=ARR(STR), seconds={"type": "integer"})), expected=ARR(STR))


PLAN = """You are a senior game QA engineer. Turn one natural-language test request into one test case that a tester who can only see the game window and use mouse and keyboard can run.

Game: {name}
Controls: {controls}
Expected behaviour (the only source of expected values; the build under test may be wrong):
<spec>
{spec}
</spec>
Starting situations (preset): {presets}

preset: the starting situation that makes the test shortest. "none" when there are none: then the game is in whatever state it starts in and the steps must get to the precondition themselves.
steps: 1-7 in Korean, each one thing to do, with what to look for so the tester can find it. Never put the expected outcome in as something the tester must achieve: a bug would then look like a failure to act. Screenshots are taken automatically at the start, right after every input and at the end of each step, so never write a step that only looks, checks or confirms; but if a number is only shown inside a panel, do add steps that open that panel before and after.
fast: command lines that carry the step out without looking, only when keys alone do it and the state is certain: press KEY (e.g. press q, press escape, press cmd+n), holdkey KEY MS, wait MS. After a key that opens or triggers something add wait 400. [] whenever a mouse or judgement is needed. Two quick presses go in one step.
seconds: how long the step may take, 20-240: 30 for a click or two, 60 to find and reach something near, 120-240 for a fight, a long walk or a quest objective. The tester stops as soon as it is done, so be generous. An open-ended request ("keep levelling") becomes one bounded goal that fits in 240 s, never a loop.
expected: 1-4 results in Korean that can be read off the screen, with exact values where the spec gives them. Allow for regeneration and randomness.
title: short Korean. priority: P0 core loop, P1 main feature, P2 the rest."""

VERDICT = S(checks=ARR(S(expected=STR, result=ENUM("ok", "ng", "unseen"), observed=STR)),
            verdict=ENUM("PASS", "FAIL", "BLOCKED"), confidence=ENUM("high", "medium", "low"), reason=STR,
            defect={"anyOf": [S(title=STR, severity=ENUM("S1", "S2", "S3", "S4"), expected=STR, actual=STR, repro=ARR(STR), suspect=STR), {"type": "null"}]})

JUDGE = """You are a game QA lead deciding one test run from its screenshots. Write in Korean, plainly and briefly.

Game: {name}
Controls: {controls}
<spec>
{spec}
</spec>

The images are in time order, each with a label: the start, moments right after an input, and the end of each step. Read the actual numbers and texts on them; do not assume. `inputs` lists every command and whether it was delivered. The tester's own notes can be wrong, the images decide.
checks: one per expected result, in order. ok = the images show it. ng = the images show something else. unseen = the images do not settle it. observed = what you read, with values before and after.
A `hunt` line reports only enemies it had targeted, so more may have died; take real totals from the game's own counters and messages on the images. Its 'needs checking' remarks are hints about the tester, not defects.
PASS: every check ok. FAIL: the action was really performed and at least one check is ng against the spec. A result of the kind 'nothing happens' or 'it is refused' only counts as ok when it is certain that the input reached the right object: `inputs` says it was delivered AND the images show it was taken (the piece or object lifted during the drag, a button reacting, a message). Without that it is unseen and the verdict is BLOCKED.
BLOCKED: the action was not carried out, or what matters was never visible. When unsure between FAIL and BLOCKED choose BLOCKED: a false defect costs more than a rerun.
Also report a clear defect you notice in the images that the test did not ask about (wrong number, broken display), as the defect of a FAIL, if the spec rules it out.
defect: null unless FAIL. severity S1 crash or progress impossible, S2 core feature broken, S3 minor malfunction, S4 cosmetic. repro: steps a person can follow from the start. suspect: likeliest cause area, as a guess."""

_cache: dict[str, dict] = {}


def _fmt(t: str, prof: dict) -> str:
    pre = "; ".join(f"{p['id']} = {p['desc']}" for p in prof["presets"]) or "none"
    if prof.get("combat"):
        t = t.replace("\nexpected: 1-4", "\nThis game also has the fast command `hunt N` (finds, fights and loots N enemies by itself). Use it, alone in its step with seconds 240, for every request that needs fighting; plan the number so it finishes in about 3 minutes (at most 12).\nexpected: 1-4")
    for k, v in {"name": prof["name"], "controls": prof["controls"] or "(not documented)", "spec": prof["spec"].strip() or "(not documented: use what any player would expect from this kind of game)", "presets": pre}.items():
        t = t.replace("{" + k + "}", v)
    return t


async def compile_case(text: str, prof: dict) -> dict:
    sys = _fmt(PLAN, prof)
    key = hashlib.sha256((text + sys).encode()).hexdigest()[:24]
    f = config.RUNS / ".cache" / f"{key}.json"
    if key not in _cache:
        if f.exists():
            _cache[key] = json.loads(f.read_text())
        else:
            c = await structured(sys, f"Test request:\n{text}", case_schema(prof["presets"]))
            for s in c["steps"]:  # coordinates cannot be known in advance
                s["fast"] = [x for x in s["fast"] if x.split()[:1] and x.split()[0] in ("press", "holdkey", "wait", *(["hunt"] if prof.get("combat") else []))]
            _cache[key] = c
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(c, ensure_ascii=False, indent=1))
    return json.loads(json.dumps(_cache[key]))


async def judge(case: dict, prof: dict, shots: list[tuple[str, bytes]]) -> dict:
    content = []
    for label, b in shots:
        content += [{"type": "text", "text": label}, {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(b).decode()}}]
    start = next((p["desc"] for p in prof["presets"] if p["id"] == case["preset"]), "게임을 켠 상태")
    content.append({"type": "text", "text": json.dumps({"request": case["request"], "title": case["title"], "start": start, "steps": [{k: s.get(k) for k in ("text", "ok", "note")} for s in case["steps"]], "inputs": case["log"][-60:], "expected": case["expected"]}, ensure_ascii=False)})
    return await structured(_fmt(JUDGE, prof), content, VERDICT, effort="medium", max_tokens=12000)

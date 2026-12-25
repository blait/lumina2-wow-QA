"""A game is data: how to start it, how it is controlled, what it should do. No engine code knows any game."""
import json
import re

from . import config

FIELDS = {"name": "", "app": "", "bundle": "", "restart": False, "input": "foreground", "pace": "realtime", "controls": "", "combat": False, "approved_env": False, "builds": [], "presets": []}


def _dir(pid: str):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,40}", pid):
        raise ValueError("잘못된 게임 ID")
    return config.PROFILES / pid


def load(pid: str) -> dict:
    d = _dir(pid)
    p = {**FIELDS, **json.loads((d / "profile.json").read_text()), "id": pid}
    p["spec"] = (d / "spec.md").read_text() if (d / "spec.md").exists() else ""
    if p["app"] and not p["app"].startswith("/"):
        p["app"] = str((config.PLATFORM / p["app"]).resolve())
    p["suites"] = []
    for f in sorted((d / "suites").glob("*.txt")):
        L = f.read_text().splitlines()
        p["suites"].append({"id": f.stem, "name": L[0].lstrip("# "), "tests": [x for x in L[1:] if x.strip() and not x.startswith("#")]})
    return p


def all_() -> list[dict]:
    return [load(f.parent.name) for f in sorted(config.PROFILES.glob("*/profile.json"))]


def add(name: str, app: str, bundle: str, controls: str, spec: str) -> dict:
    base = re.sub(r"[^a-z0-9]+", "-", bundle.split(".")[-1].lower()).strip("-") or "game"
    pid, n = base, 2
    while _dir(pid).exists():
        pid, n = f"{base}-{n}", n + 1
    d = _dir(pid)
    (d / "suites").mkdir(parents=True)
    (d / "profile.json").write_text(json.dumps({**FIELDS, "name": name, "app": app, "bundle": bundle, "controls": controls}, ensure_ascii=False, indent=1))
    (d / "spec.md").write_text(spec)
    return load(pid)


def patch(pid: str, **kw) -> None:
    f = _dir(pid) / "profile.json"
    f.write_text(json.dumps({**json.loads(f.read_text()), **kw}, ensure_ascii=False, indent=1))


def update(pid: str, controls: str, spec: str, input_: str, pace: str, combat: bool, approved: bool) -> dict:
    d = _dir(pid)
    p = json.loads((d / "profile.json").read_text())
    p["controls"], p["input"] = controls, input_ if input_ in ("background", "foreground") else "foreground"
    p["combat"], p["approved_env"] = combat, approved
    p.pop("hud", None)  # read the screen again after any change
    p["pace"] = pace if pace in ("realtime", "turn") else "realtime"
    (d / "profile.json").write_text(json.dumps(p, ensure_ascii=False, indent=1))
    (d / "spec.md").write_text(spec)
    return load(pid)

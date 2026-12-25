"""Standalone HTML + JSON + JUnit report for one run."""
import json
from html import escape as h
from xml.sax.saxutils import quoteattr

V = {"PASS": ("통과", "#1f8f5f"), "FAIL": ("실패", "#c8402f"), "FLAKY": ("불안정", "#b07a12"), "BLOCKED": ("보류", "#6b7280"), "SKIPPED": ("건너뜀", "#6b7280")}
CSS = """body{font:15px/1.6 'Apple SD Gothic Neo','Noto Sans KR',system-ui,sans-serif;color:#1d2126;background:#fff;max-width:1040px;margin:40px auto;padding:0 24px}h1{font-size:26px;margin:0 0 4px}h2{font-size:19px;margin:38px 0 12px}h3{font-size:16px;margin:0}table{border-collapse:collapse;width:100%}td,th{text-align:left;padding:7px 10px;border-bottom:1px solid #e4e6ea;vertical-align:top}td:first-child,th,.v{white-space:nowrap}th{color:#5b6470;font-weight:600;font-size:13px}.mut{color:#5b6470}.v{font-weight:700}.sum{display:flex;gap:34px;margin:22px 0;flex-wrap:wrap}.sum b{display:block;font-size:26px}.case{border:1px solid #dfe2e7;border-radius:8px;padding:16px 18px;margin:14px 0}.shots{display:flex;gap:8px;overflow-x:auto;margin-top:10px}.shots figure{margin:0;flex:0 0 220px}.shots img{width:220px;border-radius:4px;display:block}.shots figcaption{font-size:12px;color:#5b6470}code{font:12.5px ui-monospace,monospace;background:#f3f4f6;padding:1px 5px;border-radius:3px;word-break:break-all}"""


def write_report(run: dict, d) -> None:
    (d / "run.json").write_text(json.dumps(run, ensure_ascii=False, indent=1))
    cs, n = run["cases"], lambda v: sum(c.get("verdict") == v for c in run["cases"])
    judged = n("PASS") + n("FAIL") + n("FLAKY")
    rate = f"{100 * n('PASS') / judged:.0f}%" if judged else "–"
    verdict = "출시 보류 권고" if any(x["severity"] in ("S1", "S2") for x in run["defects"]) else "조건부 통과" if run["defects"] or n("BLOCKED") or n("SKIPPED") else "통과"
    o = [f"<!doctype html><html lang=ko><meta charset=utf-8><title>{h(run['game']['name'])} QA 리포트</title><style>{CSS}</style><h1>{h(run['game']['name'])} QA 리포트</h1><div class=mut>빌드 {h(run['build']['label'])} · {h(run['started'])} – {h(run['finished'])} · 실행 {h(run['id'])}</div>",
         f"<div class=sum><div><b>{verdict}</b>종합 의견</div><div><b>{n('PASS')}/{len(cs)}</b>통과</div><div><b>{rate}</b>통과율(판정된 테스트 기준)</div><div><b>{len(run['defects'])}</b>결함</div><div><b>{run['latency_p50'] or '–'}{'ms' if run['latency_p50'] else ''}</b>행동 모델 첫 응답(중앙값)</div></div>"]
    o.append("<h2>결함</h2>")
    if run["defects"]:
        o.append("<table><tr><th>ID<th>심각도<th>제목<th>기대 / 실제<th>발견</tr>")
        for x in run["defects"]:
            rep = {True: "재현됨 (2/2)", False: "재실행에서 재현 안 됨"}.get(x.get("reproduced"), "")
            o.append(f"<tr><td>{x['id']}<td>{x['severity']}<td><b>{h(x['title'])}</b><br><span class=mut>{'<br>'.join(h(r) for r in x['repro'])}</span><td>기대: {h(x['expected'])}<br>실제: {h(x['actual'])}<td>{x['case']}<br><span class=mut>{rep}</span></tr>")
        o.append("</table>")
    else:
        o.append("<p>발견된 결함이 없습니다.</p>")
    o.append("<h2>테스트 결과</h2><table><tr><th>ID<th>테스트<th>우선순위<th>판정<th>근거<th>시간</tr>")
    for c in cs:
        t, col = V[c.get("verdict", "SKIPPED")]
        o.append(f"<tr><td>{c['id']}<td>{h(c['title'])}<td>{c.get('priority', '')}<td class=v style='color:{col}'>{t}<td>{h(c.get('reason', ''))}<td>{c.get('metrics', {}).get('seconds', '–')}초</tr>")
    o.append("</table><h2>상세 증거</h2>")
    for c in cs:
        if not c.get("shots") or not c.get("metrics"):  # stopped before it finished
            continue
        t, col = V[c["verdict"]]
        m = c["metrics"]
        o.append(f"<div class=case><h3>{c['id']} {h(c['title'])} <span style='color:{col}'>{t}</span></h3><div class=mut>요청: {h(c['request'])}<br>입력 {m['inputs']}회 · 모델 호출 {m['model_calls']}회 · 판정: {h(c.get('judged_by', ''))}</div><table style='margin-top:8px'>")
        for k in c.get("checks", []):
            o.append(f"<tr><td>{ {'ok': '✓', 'ng': '✗'}.get(k['result'], '?') }<td>{h(k['expected'])}<td class=mut>{h(k['observed'])}</tr>")
        o.append("</table><div class=shots>" + "".join(f"<figure><img loading=lazy src='evidence/{h(s['file'])}'><figcaption>{h(s['label'])}</figcaption></figure>" for s in c["shots"]) + "</div></div>")
    o.append(f"<h2>방법과 한계</h2><p class=mut>게임 내부 정보는 쓰지 않았다. 게임 창의 화면만 보고 {'실제 마우스·키보드 입력' if run['input'] == 'foreground' else '게임 창으로 보낸 마우스·키보드 입력'}으로 조작했고, 판정은 AI가 화면 기록을 읽어 내렸다. 화면에 나타나지 않는 값은 확인할 수 없으며 AI가 화면을 잘못 읽을 수 있으므로, 결함은 첨부한 화면으로 한 번 확인하는 것이 좋다. 소리, 프레임 속도, 장시간 안정성은 검증하지 않았다.</p></html>")
    (d / "report.html").write_text("\n".join(o))
    x = [f"<?xml version='1.0' encoding='UTF-8'?><testsuite name={quoteattr(run['game']['name'] + ' ' + run['build']['label'])} tests='{len(cs)}' failures='{n('FAIL') + n('FLAKY')}' skipped='{n('BLOCKED') + n('SKIPPED')}'>"]
    for c in cs:
        inner = f"<failure message={quoteattr(c.get('reason', ''))}/>" if c.get("verdict") in ("FAIL", "FLAKY") else f"<skipped message={quoteattr(c.get('reason', ''))}/>" if c.get("verdict") != "PASS" else ""
        x.append(f"<testcase name={quoteattr(c['id'] + ' ' + c['title'])} time='{c.get('metrics', {}).get('seconds', 0)}'>{inner}</testcase>")
    (d / "junit.xml").write_text("\n".join(x) + "</testsuite>")

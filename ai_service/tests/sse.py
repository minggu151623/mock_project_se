"""Đọc endpoint `.../stream` (text/event-stream) trong test."""

import json


def stream_post(ai, path, headers, json_body=None):
    """Trả (mã HTTP, danh sách sự kiện). Endpoint trả JSON (bị chặn trước khi chạy) thì trả (mã HTTP, body)."""
    events = []
    kwargs = {"json": json_body} if json_body is not None else {}
    with ai.stream("POST", path, headers=headers, **kwargs) as r:
        if not r.headers["content-type"].startswith("text/event-stream"):
            r.read()
            return r.status_code, r.json()
        for line in r.iter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
    return r.status_code, events


def check_progress(events, end_status):
    """Sự kiện của một lần chạy Agent đầy đủ: start → từng bước (start rồi end) → end → result. Trả tên tool."""
    types = [e["type"] for e in events]
    assert types[0] == "start" and types[-2:] == ["end", "result"], types
    assert events[-2]["status"] == end_status and events[-2]["trace_code"] == events[0]["trace_code"]
    open_steps = {}
    tools = []
    for e in events:
        if e["type"] == "step_start":
            open_steps[e["seq"]] = e["tool"]
            assert e["label"]
        elif e["type"] == "step_end":
            assert open_steps.pop(e["seq"]) == e["tool"] and e["duration_ms"] >= 0
            tools.append(e["tool"])
    assert not open_steps
    return tools

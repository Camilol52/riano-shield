"""Optional observability: one Langfuse trace per call turn, with one span per shield layer and tool call.
Uses Langfuse's public ingestion API directly (no SDK) and runs in a background thread, so a slow or missing
Langfuse never slows the call. Without keys it does nothing."""
from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone

import httpx

from . import config


def enabled() -> bool:
    return bool(config.LANGFUSE_PUBLIC_KEY and config.LANGFUSE_SECRET_KEY)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def send_turn(session, text: str, events: list[dict]):
    if not enabled():
        return
    trace_id = uuid.uuid4().hex
    result = next((e for e in events if e["type"] == "result"), {})
    answer = next((e["text"] for e in events if e["type"] == "assistant"), "")
    batch = [{
        "id": uuid.uuid4().hex, "type": "trace-create", "timestamp": _now(),
        "body": {
            "id": trace_id, "name": f"level-{session.level}", "sessionId": session.id,
            "input": text, "output": answer,
            "tags": [f"level:{session.level}", "shield:on" if session.protected else "shield:off", session.lang],
            "metadata": {"blocked_by": result.get("blocked_by"), "won": result.get("reason"), "call_no": session.call_no},
        },
    }]
    for e in events:
        if e["type"] in ("layer", "tool"):
            name = e.get("layer") or f"tool:{e.get('name')}"
            batch.append({
                "id": uuid.uuid4().hex, "type": "span-create", "timestamp": _now(),
                "body": {"id": uuid.uuid4().hex, "traceId": trace_id, "name": name, "startTime": _now(),
                         "endTime": _now(), "output": e.get("verdict") or e.get("decision"),
                         "metadata": e.get("detail") or {"args": e.get("args"), "reason": e.get("reason")},
                         "level": "WARNING" if (e.get("verdict") or e.get("decision")) in ("block", "deny") else "DEFAULT"},
            })

    def post():
        try:
            httpx.post(f"{config.LANGFUSE_HOST}/api/public/ingestion", json={"batch": batch},
                       auth=(config.LANGFUSE_PUBLIC_KEY, config.LANGFUSE_SECRET_KEY), timeout=10)
        except httpx.HTTPError:
            pass

    threading.Thread(target=post, daemon=True).start()

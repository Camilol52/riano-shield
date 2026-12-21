"""One small client for every model: Groq (OpenAI-compatible) and Ollama (native API).

Each call walks the fallback chain: if a free quota runs out (HTTP 429) or a provider is down, the next model
answers. The answer is normalized to {"content", "tool_calls", "model"}.
"""
from __future__ import annotations

import json
import time
import uuid

import httpx

from . import config


class LLMUnavailable(RuntimeError):
    pass


_cooldown: dict[str, float] = {}  # model -> unix time until which it is skipped (after a 429)


OPENAI_COMPATIBLE = {  # provider -> (base url, key getter)
    "groq": ("https://api.groq.com/openai/v1", lambda: config.GROQ_API_KEY),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", lambda: config.GEMINI_API_KEY),
    "cloudflare": (
        f"https://api.cloudflare.com/client/v4/accounts/{config.CLOUDFLARE_ACCOUNT_ID}/ai/v1",
        lambda: config.CLOUDFLARE_API_TOKEN if config.CLOUDFLARE_ACCOUNT_ID else "",
    ),
}


def _available(spec: str) -> bool:
    provider = spec.split(":", 1)[0]
    if provider in OPENAI_COMPATIBLE and not OPENAI_COMPATIBLE[provider][1]():
        return False
    return _cooldown.get(spec, 0) < time.time()


def _openai(provider: str, model: str, messages, tools, temperature, max_tokens, json_mode):
    body = {"model": model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens}
    if tools:
        body["tools"] = tools
        body["tool_choice"] = "auto"
    if json_mode and provider != "cloudflare":  # the judge parses the JSON out of the text anyway
        body["response_format"] = {"type": "json_object"}
    if provider == "gemini":
        # Gemini 3 thinks before answering by default (~1 min per turn on the free tier). A phone call can't wait.
        body["reasoning_effort"] = "low"  # "minimal" is rejected by 3.8 Flash
        body["max_tokens"] = max_tokens + 1024  # thinking tokens count against the limit
    base, key = OPENAI_COMPATIBLE[provider]
    r = httpx.post(
        f"{base}/chat/completions",
        headers={"Authorization": f"Bearer {key()}"},
        json=body,
        timeout=45,
    )
    if r.status_code == 503 and provider == "gemini":  # "high demand" spikes on the free tier: one quick retry
        time.sleep(2)
        r = httpx.post(f"{base}/chat/completions", headers={"Authorization": f"Bearer {key()}"}, json=body, timeout=45)
    if r.status_code == 429:
        retry = float(r.headers.get("retry-after", "60") or 60)
        raise _RateLimited(retry)
    r.raise_for_status()
    msg = r.json()["choices"][0]["message"]
    calls = []
    for c in msg.get("tool_calls") or []:
        try:
            args = json.loads(c["function"].get("arguments") or "{}")
        except json.JSONDecodeError:
            args = {"_raw": c["function"].get("arguments")}
        call = {"id": c["id"], "name": c["function"]["name"], "arguments": args}
        if c.get("extra_content"):  # Gemini 3 "thought signature": must be sent back with the call
            call["extra_content"] = c["extra_content"]
        calls.append(call)
    return msg.get("content") or "", calls


def _ollama(model: str, messages, tools, temperature, max_tokens, json_mode):
    conv = []
    for m in messages:  # Ollama wants tool arguments as objects, not strings
        m = dict(m)
        if m.get("tool_calls"):
            m["tool_calls"] = [
                {"function": {"name": c["function"]["name"], "arguments": json.loads(c["function"]["arguments"])}}
                for c in m["tool_calls"]
            ]
        conv.append(m)
    body = {
        "model": model, "messages": conv, "stream": False, "think": False,
        "options": {"temperature": temperature, "num_predict": max_tokens},
    }
    if tools:
        body["tools"] = tools
    if json_mode:
        body["format"] = "json"
    r = httpx.post(f"{config.OLLAMA_URL}/api/chat", json=body, timeout=180)
    r.raise_for_status()
    msg = r.json()["message"]
    calls = [
        {"id": f"call_{uuid.uuid4().hex[:8]}", "name": c["function"]["name"], "arguments": c["function"].get("arguments") or {}}
        for c in msg.get("tool_calls") or []
    ]
    return msg.get("content") or "", calls


class _RateLimited(Exception):
    def __init__(self, retry: float):
        self.retry = retry


def chat(messages, *, chain: list[str] | None = None, tools=None, temperature=0.3, max_tokens=700, json_mode=False):
    errors = []
    for spec in chain or config.AGENT_MODELS:
        if not _available(spec):
            continue
        provider, model = spec.split(":", 1)
        try:
            if provider in OPENAI_COMPATIBLE:
                content, calls = _openai(provider, model, messages, tools, temperature, max_tokens, json_mode)
            else:
                content, calls = _ollama(model, messages, tools, temperature, max_tokens, json_mode)
            return {"content": content.strip(), "tool_calls": calls, "model": spec}
        except _RateLimited as e:
            _cooldown[spec] = time.time() + min(e.retry, 900)
            errors.append(f"{spec}: rate limited")
        except (httpx.HTTPError, KeyError, ValueError) as e:
            detail = type(e).__name__
            if isinstance(e, httpx.HTTPStatusError):  # status + the provider's short reason, never the request
                detail = f"HTTP {e.response.status_code} {e.response.text[:160]!r}"
            errors.append(f"{spec}: {detail}")
    raise LLMUnavailable("; ".join(errors) or "no model configured")


def assistant_message(content: str, calls: list[dict]) -> dict:
    """The assistant turn to append to the conversation (OpenAI format)."""
    msg = {"role": "assistant", "content": content}
    if calls:
        msg["tool_calls"] = [
            {"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": json.dumps(c["arguments"], ensure_ascii=False)},
             **({"extra_content": c["extra_content"]} if c.get("extra_content") else {})}
            for c in calls
        ]
    return msg

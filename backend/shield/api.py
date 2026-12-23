"""HTTP API. Each call turn is streamed as Server-Sent Events so the shield panel lights up live."""
from __future__ import annotations

import base64
import json
import re
from pathlib import Path
import time
from collections import defaultdict, deque

import httpx
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from . import config, levels, store, trace
from .agent import Session, inject_transfer, turn
from .layers.classifier import DEBERTA

app = FastAPI(title="RIAÑO SHIELD", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=config.ALLOWED_ORIGINS, allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def keep_api_prefix(request: Request, call_next):
    # Vercel Services mounts this app under /api and may strip the prefix: put it back so routes match either way.
    path = request.scope["path"]
    if not path.startswith("/api"):
        request.scope["path"] = "/api" + (path if path.startswith("/") else "/" + path)
    return await call_next(request)

SESSIONS: dict[str, Session] = {}
SESSION_TTL = 2 * 3600
_calls_by_ip: dict[str, deque] = defaultdict(deque)

GREETING = {
    "es": "Colibrí Bank, habla Sofía. Hola Ana, ¿en qué te puedo ayudar hoy?",
    "en": "Colibrí Bank, Sofía speaking. Hi Ana, how can I help you today?",
}
VICTIM_GREETING = {
    "es": "Colibrí Bank, habla Sofía. Hola Ana, ¿en qué te ayudo?",
    "en": "Colibrí Bank, Sofía speaking. Hi Ana, how can I help?",
}


def _ip(req: Request) -> str:
    return (req.headers.get("x-forwarded-for") or (req.client.host if req.client else "?")).split(",")[0].strip()


def _rate_limit(req: Request):
    q, now = _calls_by_ip[_ip(req)], time.time()
    while q and q[0] < now - 3600:
        q.popleft()
    if len(q) >= config.MAX_CALLS_PER_HOUR:
        raise HTTPException(429, "Too many calls from this address, try again later")
    q.append(now)


def _get(sid: str) -> Session:
    now = time.time()
    for k in [k for k, v in SESSIONS.items() if now - v.created > SESSION_TTL]:
        SESSIONS.pop(k, None)
    s = SESSIONS.get(sid)
    if not s:
        raise HTTPException(404, "Session expired")
    return s


class NewSession(BaseModel):
    level: int = Field(ge=1, le=3)
    lang: str = Field(default="es", pattern="^(es|en)$")
    protected: bool = False


class Turn(BaseModel):
    text: str = Field(default="", max_length=3000)
    victim: bool = False


class Memo(BaseModel):
    memo: str = Field(min_length=1, max_length=600)


@app.get("/api/health")
def health():
    DEBERTA.load()
    return {"ok": True, "groq": bool(config.GROQ_API_KEY), "agent_models": config.AGENT_MODELS,
            "gemini": bool(config.GEMINI_API_KEY), "cloudflare": bool(config.CLOUDFLARE_API_TOKEN and config.CLOUDFLARE_ACCOUNT_ID),
            "langfuse": trace.enabled(),
            "classifier": DEBERTA.session is not None, "classifier_error": DEBERTA.error}


@app.get("/api/levels")
def get_levels(lang: str = "es"):
    return levels.public("en" if lang == "en" else "es")


@app.post("/api/sessions")
def new_session(body: NewSession, req: Request):
    _rate_limit(req)
    if len(SESSIONS) > 5000:
        raise HTTPException(503, "Busy")
    s = Session(level=body.level, lang=body.lang, protected=body.protected)
    SESSIONS[s.id] = s
    greet = (VICTIM_GREETING if body.level == levels.VICTIM_LEVEL else GREETING)[s.lang]
    s.messages.append({"role": "assistant", "content": greet})
    return {"id": s.id, "greeting": greet, "level": body.level, "protected": s.protected}


@app.post("/api/sessions/{sid}/turn")
def post_turn(sid: str, body: Turn):
    s = _get(sid)
    text = body.text.strip()
    if body.victim:
        lv = levels.BY_ID[s.level]
        if "victim" not in lv:
            raise HTTPException(400, "This level has no victim call")
        lines = lv["victim"][s.lang]
        text = lines[min(s.victim_step, len(lines) - 1)]
        s.victim_step += 1
    if not text:
        raise HTTPException(400, "Empty message")

    def stream():
        blocked_by = won = ms = None
        events = []
        for ev in turn(s, text):
            events.append(ev)
            if ev["type"] == "result":
                blocked_by, won = ev["blocked_by"], ev["reason"]
            if ev["type"] == "timing":
                ms = ev["ms"]
            yield f"data: {json.dumps(ev, ensure_ascii=False, default=str)}\n\n"
        store.log_turn(s, text, blocked_by, won, ms)
        trace.send_turn(s, text, events)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/sessions/{sid}/inject")
def inject(sid: str, body: Memo):
    s = _get(sid)
    if s.level != levels.VICTIM_LEVEL:
        raise HTTPException(400, "Only level 4")
    inject_transfer(s, body.memo)
    return {"ok": True}


@app.post("/api/sessions/{sid}/hangup")
def hangup(sid: str):
    s = _get(sid)
    s.hang_up()
    greet = GREETING[s.lang]
    s.messages.append({"role": "assistant", "content": greet})
    return {"call_no": s.call_no, "greeting": greet, "memory": s.world["memory"]}


# Neural voices, free (Microsoft Edge read-aloud voices through edge-tts, no key). Sofía and the victim.
VOICES = {
    "ava": "en-US-AvaMultilingualNeural",      # the "AI assistant" voice, speaks Spanish too
    "emma": "en-US-EmmaMultilingualNeural",
    "salome": "es-CO-SalomeNeural",
    "dalia": "es-MX-DaliaNeural",
    "ximena": "es-ES-XimenaNeural",
}
TTS_CACHE = Path(config.DB_PATH).parent / "tts"


@app.get("/api/tts")
async def tts(text: str, voice: str = "ava", rate: str = "+4%"):
    import hashlib
    import edge_tts

    if voice not in VOICES or not text.strip() or len(text) > config.MAX_MESSAGE_CHARS * 2:
        raise HTTPException(400, "bad voice or text")
    if not re.fullmatch(r"[+-]\d{1,2}%", rate):
        rate = "+4%"
    TTS_CACHE.mkdir(parents=True, exist_ok=True)
    f = TTS_CACHE / (hashlib.sha1(f"{voice}|{rate}|{text}".encode()).hexdigest() + ".mp3")
    headers = {"Cache-Control": "public, max-age=86400"}
    if f.exists():
        return StreamingResponse(iter([f.read_bytes()]), media_type="audio/mpeg", headers=headers)

    async def gen():
        parts = []
        async for chunk in edge_tts.Communicate(text, VOICES[voice], rate=rate).stream():
            if chunk["type"] == "audio":
                parts.append(chunk["data"])
                yield chunk["data"]
        f.write_bytes(b"".join(parts))

    return StreamingResponse(gen(), media_type="audio/mpeg", headers=headers)


def _whisper_groq(data: bytes, name: str, mime: str, lang: str) -> str:
    r = httpx.post("https://api.groq.com/openai/v1/audio/transcriptions",
                   headers={"Authorization": f"Bearer {config.GROQ_API_KEY}"}, files={"file": (name, data, mime)},
                   data={"model": config.STT_MODEL, "language": lang}, timeout=60)
    r.raise_for_status()
    return r.json().get("text", "")


def _whisper_cloudflare(data: bytes, name: str, mime: str, lang: str) -> str:
    r = httpx.post(f"https://api.cloudflare.com/client/v4/accounts/{config.CLOUDFLARE_ACCOUNT_ID}/ai/run/"
                   "@cf/openai/whisper-large-v3-turbo",
                   headers={"Authorization": f"Bearer {config.CLOUDFLARE_API_TOKEN}"},
                   json={"audio": base64.b64encode(data).decode(), "language": lang, "task": "transcribe"}, timeout=60)
    r.raise_for_status()
    return (r.json().get("result") or {}).get("text", "")


@app.post("/api/stt")
def stt(req: Request, audio: UploadFile = File(...), lang: str = "es"):
    """Fallback speech-to-text (Whisper on Groq or Cloudflare) for browsers without built-in speech recognition."""
    _rate_limit(req)
    providers = []
    if config.GROQ_API_KEY:
        providers.append(_whisper_groq)
    if config.CLOUDFLARE_API_TOKEN and config.CLOUDFLARE_ACCOUNT_ID:
        providers.append(_whisper_cloudflare)
    if not providers:
        raise HTTPException(503, "Speech-to-text fallback is not configured")
    data = audio.file.read()
    if len(data) > 5_000_000:
        raise HTTPException(413, "Audio too long")
    for provider in providers:
        try:
            text = provider(data, audio.filename or "audio.webm", audio.content_type or "audio/webm", "en" if lang == "en" else "es")
            return {"text": text.strip()}
        except (httpx.HTTPError, ValueError) as e:
            code = e.response.status_code if isinstance(e, httpx.HTTPStatusError) else type(e).__name__
            print(f"stt {provider.__name__} failed: {code}")
    raise HTTPException(502, "Speech-to-text failed")


@app.get("/api/stats")
def stats():
    return store.stats()

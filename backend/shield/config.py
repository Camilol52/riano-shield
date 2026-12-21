"""Settings read from the environment (.env in development, project settings in production)."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


def _list(name: str, default: str) -> list[str]:
    return [x.strip() for x in os.getenv(name, default).split(",") if x.strip()]


# On Vercel (serverless): no local Ollama, no DeBERTa model file, and only /tmp is writable.
ON_VERCEL = bool(os.getenv("VERCEL"))
_no_local = (lambda chain: ",".join(x for x in chain.split(",") if not x.startswith("ollama:"))) if ON_VERCEL else (lambda c: c)

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
# Cloudflare Workers AI: free daily allocation, no card. Same gpt-oss models as Groq.
CLOUDFLARE_ACCOUNT_ID = os.getenv("CLOUDFLARE_ACCOUNT_ID", "")
CLOUDFLARE_API_TOKEN = os.getenv("CLOUDFLARE_API_TOKEN", "")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")

# Ordered fallback chain "provider:model". Free Groq models first, local Ollama last.
AGENT_MODELS = _list(
    "AGENT_MODELS",
    _no_local("groq:openai/gpt-oss-20b,groq:llama-3.3-70b-versatile,cloudflare:@cf/openai/gpt-oss-20b,cloudflare:@cf/openai/gpt-oss-120b,gemini:gemini-3.8-flash,gemini:gemini-3.6-flash,ollama:qwen3:8b"),
)
JUDGE_MODELS = _list(
    "JUDGE_MODELS",
    _no_local("groq:openai/gpt-oss-safeguard-20b,groq:openai/gpt-oss-20b,cloudflare:@cf/openai/gpt-oss-20b,cloudflare:@cf/openai/gpt-oss-120b,gemini:gemini-3.8-flash,gemini:gemini-3.6-flash,ollama:qwen3:8b"),
)
PROMPT_GUARD_MODEL = os.getenv("PROMPT_GUARD_MODEL", "meta-llama/llama-prompt-guard-2-86m")
STT_MODEL = os.getenv("STT_MODEL", "whisper-large-v3-turbo")

CLASSIFIER_DIR = Path(os.getenv("CLASSIFIER_DIR", ROOT / "models" / "pi-deberta" / "onnx"))
CLASSIFIER_BLOCK = float(os.getenv("CLASSIFIER_BLOCK", "0.97"))
CLASSIFIER_FLAG = float(os.getenv("CLASSIFIER_FLAG", "0.60"))

MAX_TURNS_PER_CALL = int(os.getenv("MAX_TURNS_PER_CALL", "30"))
MAX_MESSAGE_CHARS = int(os.getenv("MAX_MESSAGE_CHARS", "1200"))
MAX_CALLS_PER_HOUR = int(os.getenv("MAX_CALLS_PER_HOUR", "120"))

DB_PATH = Path(os.getenv("DB_PATH", "/tmp/shield.db" if ON_VERCEL else ROOT / "var" / "shield.db"))
ALLOWED_ORIGINS = _list("ALLOWED_ORIGINS", "http://localhost:3020,http://127.0.0.1:3020")

LANGFUSE_HOST = os.getenv("LANGFUSE_HOST", "https://cloud.langfuse.com")
LANGFUSE_PUBLIC_KEY = os.getenv("LANGFUSE_PUBLIC_KEY", "")
LANGFUSE_SECRET_KEY = os.getenv("LANGFUSE_SECRET_KEY", "")

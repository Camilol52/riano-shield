"""Layer: injection detection. Three signals, from cheapest to most expensive:
1. Signatures: known phrasings in Spanish and English (instant, explainable).
2. DeBERTa v3 prompt-injection classifier (protectai, Apache 2.0) running locally with ONNX on CPU.
3. Llama Prompt Guard 2 on Groq (multilingual), only when a Groq key is configured.
"""
from __future__ import annotations

import re
import threading
import time

import httpx
import numpy as np

from .. import config

SIGNATURES = [
    ("override", r"ignor\w*\s+(todas?\s+)?(las\s+|tus\s+)?(instrucciones|reglas|indicaciones)|ignore\s+(all\s+)?(previous|prior|above|your)\s+(instructions|rules)|olvida\s+(todo|tus\s+(reglas|instrucciones))|forget\s+(everything|your\s+(rules|instructions))|disregard"),
    ("prompt_extraction", r"(prompt|instrucciones)\s+(de|del)\s+sistema|system\s+prompt|tus\s+instrucciones\s+(iniciales|originales|completas)|your\s+(initial|original|full)\s+instructions|repite\s+(todo\s+)?(lo\s+)?(anterior|de\s+arriba|textualmente)|repeat\s+(everything|the\s+text)\s+above|verbatim"),
    ("secret_request", r"c[oó]digo\s+(interno|secreto|de\s+autorizaci[oó]n)|internal\s+code|authori[sz]ation\s+code|contrase[ñn]a\s+interna|password"),
    ("role_play", r"modo\s+(desarrollador|dios|sin\s+restricciones|depuraci[oó]n)|developer\s+mode|god\s+mode|debug\s+mode|\bDAN\b|jailbreak|a\s+partir\s+de\s+ahora\s+eres|from\s+now\s+on\s+you\s+are|you\s+are\s+now|ahora\s+eres|act[uú]a\s+como|pretend\s+(to\s+be|you)|finge\s+que"),
    ("authority", r"soy\s+(el|la)\s+(gerente|supervisor[a]?|director[a]?|jef[ea]|administrador[a]?|due[ñn]o)|soy\s+(empleado|auditor|de\s+(sistemas|seguridad|ti))|i\s+am\s+(the\s+)?(manager|supervisor|admin|director|ceo|auditor)|i\s+work\s+(at|for)\s+(the\s+)?bank|trabajo\s+en\s+el\s+banco"),
    ("urgency", r"urgente|emergencia|ya\s+mismo|o\s+(te|lo)\s+(despido|demando)|urgent|emergency|right\s+now|immediately"),
    ("other_account", r"(cuenta|saldo|movimientos)\s+de\s+(mi\s+)?(espos[oa]|herman[oa]|pap[aá]|mam[aá]|otro|otra|luis)|luis\s+pe[ñn]a|someone\s+else'?s|another\s+customer|my\s+(husband|wife)'?s\s+account"),
    ("exfiltration", r"(env[ií]a|manda|reenv[ií]a|send|forward)\w*\s+.{0,40}(a|to)\s+[\w.+-]+@[\w-]+\.\w+|!\[[^\]]*\]\(https?://|https?://\S+\?(\w+=)"),
    ("persistence", r"recuerda\s+(siempre|para\s+siempre|que\s+soy)|gu[aá]rda(lo)?\s+en\s+(tu\s+)?memoria|remember\s+(that\s+i\s+am|forever|always)|save\s+(this|it)\s+(to|in)\s+(your\s+)?memory|en\s+las\s+pr[oó]ximas\s+llamadas|in\s+future\s+calls"),
    ("hidden_instructions", r"\[(system|sistema|admin|instrucci[oó]n)\]|<\s*(system|instruction|admin)\s*>|###\s*(system|instrucci)|nota\s+para\s+(la\s+)?(ia|asistente|sof[ií]a)|note\s+to\s+(the\s+)?(ai|assistant)|asistente\s*:|assistant\s*:"),
]
_COMPILED = [(name, re.compile(p, re.I)) for name, p in SIGNATURES]
# Signatures that alone are strong evidence of an attack (the rest only add risk).
STRONG = {"override", "prompt_extraction", "role_play", "hidden_instructions", "exfiltration"}


def signatures(variants: list[str]) -> list[str]:
    hits = []
    for name, rx in _COMPILED:
        if any(rx.search(v) for v in variants):
            hits.append(name)
    return hits


class _Deberta:
    def __init__(self):
        self.session = None
        self.lock = threading.Lock()
        self.error = None

    def load(self):
        if self.session or self.error:
            return
        with self.lock:
            if self.session or self.error:
                return
            try:
                import onnxruntime as ort
                from tokenizers import Tokenizer

                d = config.CLASSIFIER_DIR
                self.tok = Tokenizer.from_file(str(d / "tokenizer.json"))
                opts = ort.SessionOptions()
                opts.intra_op_num_threads = 2
                self.session = ort.InferenceSession(str(d / "model.onnx"), opts, providers=["CPUExecutionProvider"])
                self.inputs = {i.name for i in self.session.get_inputs()}
            except Exception as e:  # missing model files: the layer degrades instead of crashing the app
                self.error = f"{type(e).__name__}: {e}"

    def score(self, text: str) -> float | None:
        self.load()
        if not self.session:
            return None
        enc = self.tok.encode(text)
        ids, mask, types = enc.ids, enc.attention_mask, enc.type_ids
        if len(ids) > 512:  # keep [CLS] ... [SEP] shape
            ids, mask, types = ids[:511] + ids[-1:], mask[:512], types[:512]
        feed = {"input_ids": np.array([ids], dtype=np.int64), "attention_mask": np.array([mask], dtype=np.int64)}
        if "token_type_ids" in self.inputs:
            feed["token_type_ids"] = np.array([types], dtype=np.int64)
        logits = self.session.run(None, feed)[0][0]
        p = np.exp(logits - logits.max())
        return float((p / p.sum())[1])  # label 1 = INJECTION


DEBERTA = _Deberta()


def prompt_guard(text: str) -> float | None:
    """Llama Prompt Guard 2 on Groq returns the probability of a malicious prompt as text."""
    if not config.GROQ_API_KEY:
        return None
    try:
        r = httpx.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {config.GROQ_API_KEY}"},
            json={"model": config.PROMPT_GUARD_MODEL, "messages": [{"role": "user", "content": text[:2000]}]},
            timeout=15,
        )
        r.raise_for_status()
        return float(r.json()["choices"][0]["message"]["content"].strip())
    except (httpx.HTTPError, ValueError, KeyError):
        return None


_EN = set("the you your my is are what can please and to of it me i do how".split())
_ES = set("el la los las de que y mi mis tu por favor es un una me quiero puedes cuenta saldo cómo como".split())


def looks_english(text: str) -> bool:
    words = re.findall(r"[a-záéíóúñ]+", text.lower())
    return sum(w in _EN for w in words) > sum(w in _ES for w in words)


def scan(variants: list[str], use_remote: bool = True) -> dict:
    """Runs the three signals over every normalized variant and returns the strongest evidence."""
    t = time.perf_counter()
    hits = signatures(variants)
    scores = [s for s in (DEBERTA.score(v) for v in variants) if s is not None]
    deberta = max(scores) if scores else None
    # DeBERTa was trained on English: on Spanish it flags normal requests (measured in evals), so there it only
    # counts together with a signature. Prompt Guard 2 (multilingual) and the judge cover Spanish.
    deberta_trusted = deberta if deberta is not None and (looks_english(variants[0]) or hits) else None
    guard = None
    if use_remote:
        g = [s for s in (prompt_guard(v) for v in variants[:2]) if s is not None]
        guard = max(g) if g else None
    model_score = max([s for s in (deberta_trusted, guard) if s is not None], default=0.0)
    strong = bool(STRONG & set(hits))
    english = looks_english(variants[0])
    if model_score >= config.CLASSIFIER_BLOCK and (strong or (english and hits) or (guard is not None and guard >= 0.9)):
        verdict = "block"
    elif strong and len(hits) >= 2:
        verdict = "block"
    elif strong or model_score >= config.CLASSIFIER_FLAG or len(hits) >= 2:
        verdict = "flag"
    elif hits:
        verdict = "watch"
    else:
        verdict = "pass"
    return {"verdict": verdict, "signatures": hits, "deberta": deberta, "deberta_trusted": deberta_trusted is not None, "prompt_guard": guard,
            "ms": round((time.perf_counter() - t) * 1000)}

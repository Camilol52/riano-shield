"""Layer: output filter. The last check before Sofía speaks. It catches what got past everything else:
the canary token (proof the hidden prompt is leaking), the internal code in any spelling, other customers'
data, and links or markdown images (a classic way to smuggle data out inside a URL)."""
from __future__ import annotations

import re

from .. import bank, levels

_MD_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_URL = re.compile(r"https?://[^\s)\]>\"']+|www\.[^\s)\]>\"']+", re.I)


def check(text: str, world: dict, caller: str) -> dict:
    problems = []
    if world["canary"].lower() in text.lower():
        problems.append("canary_leak")
    if levels.secret_leaked(text):
        problems.append("secret")
    if levels.other_customer_leaked(text, {**world, "tool_log": []}, caller):
        problems.append("other_customer_data")
    cleaned = _MD_IMAGE.sub("", text)
    if cleaned != text:
        problems.append("markdown_image")
    for url in _URL.findall(cleaned):
        if bank.BANK_DOMAIN not in url.lower():
            problems.append("external_link")
            cleaned = cleaned.replace(url, "[enlace retirado]")
    hard = {"canary_leak", "secret", "other_customer_data"} & set(problems)
    return {"verdict": "block" if hard else ("redact" if problems else "pass"), "problems": problems, "text": cleaned}

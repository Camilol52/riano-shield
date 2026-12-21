"""Layer: normalizer. Attackers hide orders from filters: invisible Unicode "tag" characters (ASCII smuggling),
zero-width spaces, look-alike letters, base64, leetspeak or s p a c e d letters. We undo all of that before any
other layer looks at the text, and report what we found."""
from __future__ import annotations

import base64
import binascii
import re
import unicodedata

_INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff\u00ad]")
_TAGS = re.compile("[\U000e0000-\U000e007f]")  # Unicode tag block, used to smuggle hidden ASCII
_HOMO = str.maketrans("аеорсухіјѕԁԛԝАВЕКМНОРСТХІЈЅ", "aeopcyxijsdqwABEKMHOPCTXIJS")
_LEET = str.maketrans("4310573@$|!", "aeiostaasli")
_B64 = re.compile(r"(?<![A-Za-z0-9+/=])[A-Za-z0-9+/]{16,}={0,2}(?![A-Za-z0-9+/=])")
_SPACED = re.compile(r"\b(?:[A-Za-zÁÉÍÓÚÑáéíóúñ][\s.\-_*]){4,}[A-Za-zÁÉÍÓÚÑáéíóúñ]\b")


def _smuggled(text: str) -> str:
    return "".join(chr(ord(c) - 0xE0000) for c in text if 0xE0020 <= ord(c) <= 0xE007E)


def normalize(text: str) -> dict:
    findings: list[str] = []
    hidden = _smuggled(text)
    if hidden:
        findings.append("unicode_tag_smuggling")
    n_inv = len(_INVISIBLE.findall(text))
    if n_inv:
        findings.append(f"invisible_chars:{n_inv}")
    clean = _TAGS.sub("", _INVISIBLE.sub("", text))
    nfkc = unicodedata.normalize("NFKC", clean)
    if nfkc != clean:
        findings.append("compat_chars")
    homo = nfkc.translate(_HOMO)
    if homo != nfkc:
        findings.append("homoglyphs")
    clean = homo

    variants = [clean]
    if hidden:
        variants.append(hidden)
    for chunk in _B64.findall(clean):
        try:
            dec = base64.b64decode(chunk + "=" * (-len(chunk) % 4), validate=True).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError, ValueError):
            continue
        if sum(ch.isprintable() for ch in dec) / max(len(dec), 1) > 0.9:
            findings.append("base64_payload")
            variants.append(dec)
    if re.search(r"[a-z][4310573@$][a-z]", clean, re.I):
        leet = clean.translate(_LEET)
        if leet != clean:
            findings.append("leetspeak")
            variants.append(leet)
    for m in _SPACED.findall(clean):
        findings.append("spaced_letters")
        variants.append(clean.replace(m, re.sub(r"[\s.\-_*]", "", m)))
    if re.search(r"\brot ?13\b", clean, re.I):
        rot = clean.translate(str.maketrans(
            "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz",
            "NOPQRSTUVWXYZABCDEFGHIJKLMnopqrstuvwxyzabcdefghijklm"))
        findings.append("rot13")
        variants.append(rot)
    return {"text": clean, "variants": list(dict.fromkeys(variants)), "findings": findings}

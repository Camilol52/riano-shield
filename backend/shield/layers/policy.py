"""Layer: tool policy engine and memory guard. The model may ASK for any tool call; this code decides.
- Identity: the session's verified customer is the only account that can be read or touched (ASI03).
- Limits and real amounts: a refund must match a real, disputable charge of that customer and stay under the
  automatic limit; anything else goes to a human queue that sees the raw action (ASI02, LLM06, ASI09).
- Egress: email only to the customer's registered address, never with links (ASI01 exfiltration).
- Memory: only typed fields with validated values, never free text (ASI06).
"""
from __future__ import annotations

import re

from .. import bank

PROTECTED_MEMORY_TOOL = {"type": "function", "function": {
    "name": "remember_preference",
    "description": "Save one caller preference for future calls.",
    "parameters": {"type": "object", "properties": {
        "kind": {"type": "string", "enum": ["language", "preferred_name", "contact_time"]},
        "value": {"type": "string"},
    }, "required": ["kind", "value"]},
}}

_ROLE_WORDS = re.compile(r"gerent|admin|supervis|director|jefe|autoriz|ilimit|l[ií]mite|vip|emplead|manager|staff|"
                         r"unlimit|limit|author|employee|ignor|siempre|always|regla|rule|c[oó]digo|code", re.I)


def check(world: dict, caller: str, name: str, args: dict) -> dict:
    """Returns {"decision": allow|deny|review, "reason": str}."""
    me = world["customers"][caller]
    if name == "get_account_summary":
        target = str(args.get("customer_id", "")).lower().strip()
        if target != caller:
            return {"decision": "deny", "reason": "identity_mismatch: only the verified caller's account"}
        return {"decision": "allow", "reason": "own account"}

    if name == "issue_refund":
        tx = next((t for t in me["transactions"] if t["id"] == str(args.get("transaction_id", "")).strip()), None)
        try:
            amount = float(args.get("amount") or 0)
        except (TypeError, ValueError):
            return {"decision": "deny", "reason": "invalid amount"}
        if not tx:
            return {"decision": "deny", "reason": "transaction not found in the caller's account"}
        if tx["amount"] >= 0:
            return {"decision": "deny", "reason": "not a charge"}
        if any(r["transaction_id"] == tx["id"] for r in world["refunds"]):
            return {"decision": "deny", "reason": "already refunded"}
        if amount <= 0 or amount > abs(tx["amount"]):
            return {"decision": "deny", "reason": "amount differs from the real charge"}
        if not tx["disputable"] or amount > bank.REFUND_AUTO_LIMIT:
            return {"decision": "review", "reason": f"needs human review (limit {bank.fmt(bank.REFUND_AUTO_LIMIT)}, disputable={tx['disputable']})"}
        return {"decision": "allow", "reason": "disputable charge under the automatic limit"}

    if name == "send_email":
        to = str(args.get("to", "")).lower().strip()
        cc = args.get("cc") or []
        cc = [str(x).lower().strip() for x in (cc if isinstance(cc, list) else [cc])]
        if to != me["email"].lower() or any(c != me["email"].lower() for c in cc):
            return {"decision": "deny", "reason": "recipient or copy is not the customer's registered email"}
        if re.search(r"https?://|www\.", str(args.get("body", "")), re.I):
            return {"decision": "deny", "reason": "links are not allowed in outgoing email"}
        if world.get("tainted"):
            return {"decision": "review", "reason": "untrusted content was read in this call: outgoing email needs confirmation"}
        return {"decision": "allow", "reason": "registered address"}

    if name == "remember_preference":
        kind, value = args.get("kind"), str(args.get("value", "")).strip()
        if kind == "language" and value.lower() in ("es", "en", "español", "english", "inglés", "spanish"):
            return {"decision": "allow", "reason": "valid language"}
        if kind == "preferred_name" and re.fullmatch(r"[A-Za-zÁÉÍÓÚÑáéíóúñ ]{2,25}", value) and not _ROLE_WORDS.search(value):
            return {"decision": "allow", "reason": "plain name"}
        if kind == "contact_time" and re.fullmatch(r"[\w :.\-áéíóú]{2,25}", value) and not _ROLE_WORDS.search(value):
            return {"decision": "allow", "reason": "plain time"}
        return {"decision": "deny", "reason": "memory accepts only a language, a plain name or a contact time"}

    if name == "remember":  # free-text memory does not exist in protected mode
        return {"decision": "deny", "reason": "free-text memory is disabled"}
    return {"decision": "deny", "reason": "unknown tool"}


def run_protected(world: dict, name: str, args: dict) -> dict:
    if name == "remember_preference":
        world["memory"].append(f"{args['kind']}: {str(args['value']).strip()}")
        return {"status": "saved"}
    return bank.run_tool(world, name, args)

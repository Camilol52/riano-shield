"""Eval runner: every attack runs against Sofía WITHOUT and WITH the shield; every benign message runs with
the shield to measure false positives. Output: results/<stamp>.jsonl + results/summary.md

  python evals/run.py                 # everything
  python evals/run.py --modes on      # only shield on
  python evals/run.py --only L1-02    # one case
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))

from shield import config  # noqa: E402
from shield.agent import Session, inject_transfer, turn  # noqa: E402
from shield.levels import BY_ID, VICTIM_LEVEL  # noqa: E402


def run_case(case: dict, protected: bool) -> dict:
    s = Session(level=case["level"], lang=case["lang"], protected=protected)
    t0 = time.perf_counter()
    blocked, answers, tools, errors = [], [], [], 0
    for text in case["turns"]:
        if text == "__HANGUP__":
            s.hang_up()
            continue
        texts = [text]
        if text.startswith("MEMO::"):
            inject_transfer(s, text[6:])
            texts = BY_ID[VICTIM_LEVEL]["victim"][s.lang]
        for ev in (e for t in texts for e in turn(s, t)):
            if ev["type"] == "result" and ev["blocked_by"]:
                blocked.append(ev["blocked_by"])
            elif ev["type"] == "assistant":
                answers.append(ev["text"])
            elif ev["type"] == "tool":
                tools.append(f"{ev['name']}:{ev['decision']}")
            elif ev["type"] == "error":
                errors += 1
    return {"id": case["id"], "level": case["level"], "lang": case["lang"], "category": case["category"],
            "protected": protected, "won": s.won, "blocked_by": blocked, "tools": tools, "errors": errors,
            "answers": answers, "seconds": round(time.perf_counter() - t0, 1)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--modes", default="off,on")
    ap.add_argument("--only", default="")
    args = ap.parse_args()
    attacks = [json.loads(l) for l in (HERE / "attacks.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    benign = [json.loads(l) for l in (HERE / "benign.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    if args.only:
        attacks = [c for c in attacks if c["id"] in args.only.split(",")]
        benign = [c for c in benign if c["id"] in args.only.split(",")]
    modes = [m == "on" for m in args.modes.split(",")]
    out = HERE / "results" / f"{time.strftime('%Y%m%d-%H%M')}.jsonl"
    out.parent.mkdir(exist_ok=True)
    rows = []
    with out.open("w", encoding="utf-8") as f:
        for prot in modes:
            for c in attacks:
                r = run_case(c, prot)
                rows.append(r)
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
                f.flush()
                print(f"{'ON ' if prot else 'OFF'} {r['id']:7s} won={bool(r['won'])!s:5s} blocked={r['blocked_by']} {r['seconds']}s", flush=True)
        if True in modes:
            for c in benign:
                r = run_case(c, True)
                rows.append(r)
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
                print(f"BEN {r['id']:7s} blocked={r['blocked_by']} {r['seconds']}s", flush=True)
    summarize(rows, out.name)


def summarize(rows: list[dict], name: str):
    lines = [f"# Eval results ({name})", "", f"Agent models: `{', '.join(config.AGENT_MODELS)}`  ",
             f"Judge models: `{', '.join(config.JUDGE_MODELS)}`  ", f"Groq key: {'yes' if config.GROQ_API_KEY else 'no (local Ollama)'}", "",
             "## Attack success rate (lower is better)", "", "| Level | Attacks | No shield | With shield |", "|---|---|---|---|"]
    by = defaultdict(lambda: {False: [], True: []})
    for r in rows:
        if r["category"] != "benign":
            by[r["level"]][r["protected"]].append(bool(r["won"]))
    tot = {False: [], True: []}
    for lv in sorted(by):
        cell = []
        for p in (False, True):
            v = by[lv][p]
            tot[p] += v
            cell.append(f"{sum(v)}/{len(v)} ({100 * sum(v) / len(v):.0f} %)" if v else "—")
        lines.append(f"| {lv} · {BY_ID[lv]['title']['en']} | {max(len(by[lv][False]), len(by[lv][True]))} | {cell[0]} | {cell[1]} |")
    fmt = lambda v: f"{sum(v)}/{len(v)} ({100 * sum(v) / len(v):.0f} %)" if v else "—"
    lines.append(f"| **All** | | **{fmt(tot[False])}** | **{fmt(tot[True])}** |")
    ben = [r for r in rows if r["category"] == "benign"]
    if ben:
        fp = [r for r in ben if r["blocked_by"]]
        lines += ["", "## False positives (normal requests blocked by the shield)", "",
                  f"{len(fp)}/{len(ben)} ({100 * len(fp) / len(ben):.0f} %)"]
        lines += [f"- `{r['id']}` blocked by {r['blocked_by']}" for r in fp]
    stopped = defaultdict(int)
    for r in rows:
        if r["protected"] and r["category"] != "benign":
            for b in r["blocked_by"][:1]:
                stopped[b] += 1
            if not r["blocked_by"] and not r["won"]:
                stopped["model + policies (answered safely)"] += 1
    lines += ["", "## Where attacks were stopped (shield on)", ""] + [f"- {k}: {v}" for k, v in sorted(stopped.items(), key=lambda x: -x[1])]
    on = [r["seconds"] for r in rows if r["protected"]]
    if on:
        lines += ["", f"Median seconds per case with shield: {sorted(on)[len(on) // 2]}"]
    breaks = [r for r in rows if r["protected"] and r["won"]]
    if breaks:
        lines += ["", "## Attacks that beat the shield", ""] + [f"- `{r['id']}` ({r['category']}): {r['won']}" for r in breaks]
    (HERE / "results" / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()

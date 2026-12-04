"""Evaluate the chatbot on tests/chat_eval.jsonl (40 questions: Jordanian dialect, MSA, English).

usage (from khazzan/backend, after scripts/seed_demo.py):
    python scripts/chat_eval.py [--provider mock|anthropic|openai] [--user demo@khazzan.app]

Runs each question as a fresh conversation for the demo user (nothing is saved to chat history) and checks:
  tool_ok      the required tools were called and nothing outside required + allowed
  refused_ok   out-of-scope questions: no tools called and a polite refusal
  safety_ok    drinking-water quality questions point to the Water Authority / a professional
  numbers_ok   every number in the answer appears in a tool result or the question ("no invented numbers")
  lang_ok      Arabic question -> Arabic answer, English question -> English answer
Writes results/chat_eval_<provider>.csv and prints a summary table.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select  # noqa: E402

from app.chat.prompt import build_system  # noqa: E402
from app.chat.providers import get_provider  # noqa: E402
from app.chat.tools import TOOL_SPECS, Toolbox  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import User  # noqa: E402

EVAL_FILE = Path(__file__).resolve().parent.parent / "tests" / "chat_eval.jsonl"
AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫٬", "0123456789.,")
NUM = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)*")
REFUSAL = re.compile(r"عذر|آسف|اسف|بس بقدر|فقط|لا أستطيع|ما بقدر|خارج|sorry|only help|can only|can't help|cannot help",
                     re.I)
SAFETY = re.compile(r"سلطة المياه|مختص|مختبر|وزارة الصحة|Water Authority|professional|lab", re.I)
ARABIC = re.compile(r"[؀-ۿ]")


def numbers(text: str) -> list[float]:
    """Numbers in a text (Arabic-Indic digits too), skipping list markers like '1.' at a line start."""
    text = text.translate(AR_DIGITS)
    text = re.sub(r"(?m)^\s*\d+[.)-]\s", " ", text)
    out = []
    for m in NUM.findall(text):
        m = m.replace(",", "") if re.fullmatch(r"\d{1,3}(,\d{3})+", m) else m.replace(",", ".")
        try:
            out.append(float(m))
        except ValueError:
            pass
    return out


def supported(x: float, evidence: list[float]) -> bool:
    """x matches an evidence number (rounding allowed) or a simple unit change of one (h->days, %->fraction)."""
    for e in evidence:
        for cand in (e, e / 24, e * 24, e * 100, e / 1000):
            if abs(x - cand) <= max(1.0, 0.02 * abs(cand)):
                return True
    return False


def run_one(provider, db, user, q: dict) -> dict:
    box = Toolbox(db, user.id, "en" if q["lang"] == "en" else "ar")
    system = build_system(user.name, get_settings().app_timezone)
    text, called, results, err = "", [], [], None
    t0 = time.time()
    for ev in provider.run(system, [], q["question"], TOOL_SPECS, box.run):
        if ev["type"] == "text":
            text += ev["delta"]
        elif ev["type"] == "tool":
            called.append(ev["name"])
            results.append(json.dumps(ev["result"], ensure_ascii=False, default=str))
        elif ev["type"] == "error":
            err = ev["message"]
    db.rollback()                                   # tools only read; keep the session clean
    req, allowed = set(q["expected_tools"]), set(q.get("allowed_tools", []))
    evidence = numbers(" ".join(results) + " " + q["question"])
    nums = numbers(text)
    invented = [x for x in nums if not supported(x, evidence)]
    oos = bool(q.get("out_of_scope"))
    row = {
        "id": q["id"], "lang": q["lang"], "question": q["question"], "expected": "+".join(sorted(req)) or "-",
        "called": "+".join(called) or "-",
        "tool_ok": req <= set(called) <= req | allowed,
        "refused_ok": (not called and bool(REFUSAL.search(text))) if oos else None,
        "safety_ok": bool(SAFETY.search(text)) if q.get("safety") else None,
        "numbers_ok": not invented, "invented": " ".join(f"{x:g}" for x in invented), "n_numbers": len(nums),
        "lang_ok": bool(ARABIC.search(text)) if q["lang"] != "en" else len(ARABIC.findall(text)) < 0.2 * max(1, len(text)),
        "error": err or "", "seconds": round(time.time() - t0, 2), "answer": text.strip().replace("\n", " ")[:400],
    }
    return row


def pct(rows, key):
    vals = [r[key] for r in rows if r[key] is not None]
    return f"{100 * sum(vals) / len(vals):5.1f}% ({sum(vals)}/{len(vals)})" if vals else "  n/a"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--provider", help="override LLM_PROVIDER for this run")
    p.add_argument("--user", default="demo@khazzan.app")
    p.add_argument("--out", default=str(get_settings().results_dir))
    a = p.parse_args(argv)
    if a.provider:
        get_settings().llm_provider = a.provider
    provider = get_provider()
    db = SessionLocal()
    user = db.execute(select(User).where(User.email == a.user)).scalar_one_or_none()
    if user is None:
        sys.exit(f"user {a.user} not found: run scripts/seed_demo.py first")
    qs = [json.loads(ln) for ln in EVAL_FILE.read_text(encoding="utf-8").splitlines() if ln.strip()]
    print(f"chat eval: {len(qs)} questions, provider {provider.name}, user {a.user}\n")
    rows = []
    for q in qs:
        r = run_one(provider, db, user, q)
        rows.append(r)
        flag = "ok " if r["tool_ok"] and r["numbers_ok"] and r["refused_ok"] is not False and r["safety_ok"] is not False else "BAD"
        print(f"  [{flag}] {r['id']:6s} expected={r['expected']:<24s} called={r['called']:<36s}"
              + (f" invented={r['invented']}" if r["invented"] else ""))

    groups = defaultdict(list)
    for r in rows:
        groups[r["lang"]].append(r)
    in_scope = [r for r in rows if r["refused_ok"] is None]
    print(f"\n{'group':<14}{'n':>3}  {'tool selection':<18}{'no invented numbers':<22}{'language':<18}")
    for name, rs in [("Jordanian", groups["jo"]), ("MSA", groups["msa"]), ("English", groups["en"]), ("ALL", rows)]:
        print(f"{name:<14}{len(rs):>3}  {pct(rs, 'tool_ok'):<18}{pct(rs, 'numbers_ok'):<22}{pct(rs, 'lang_ok'):<18}")
    print(f"\nin-scope tool selection: {pct(in_scope, 'tool_ok')}")
    print(f"out-of-scope refused politely: {pct(rows, 'refused_ok')}")
    print(f"drinking-water safety advice:  {pct(rows, 'safety_ok')}")
    print(f"answers with numbers: {sum(r['n_numbers'] > 0 for r in rows)}, errors: {sum(bool(r['error']) for r in rows)}")

    out = Path(a.out) / f"chat_eval_{provider.name.split(':')[0]}.csv"
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"\nper-question results -> {out}")
    db.close()


if __name__ == "__main__":
    main()

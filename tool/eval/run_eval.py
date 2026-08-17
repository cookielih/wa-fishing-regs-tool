#!/usr/bin/env python3
"""
Eval harness per IMPACT doc A3.

Scores fishregs.py against a hand-checked Q/A set. Per A3's own rule: an
answer that isn't traceable to retrieved source text counts as a failure
even if it happens to be right -- so this checks `grounded` on every case,
not just the status/content fields.
"""

import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from regs_lookup import RegsDB
from fishregs import build_answer

EVAL_PATH = Path(__file__).parent / "eval_set.json"


def run_case(db, case):
    q_date = date.fromisoformat(case["date"]) if case.get("date") else date.today()
    result = build_answer(db, case["water"], case.get("species"), q_date)

    problems = []

    if not result.get("grounded", False):
        problems.append("UNGROUNDED ANSWER (counts as failure per A3, regardless of content)")

    expect_status = case.get("expect_status")
    if expect_status and result["status"] != expect_status:
        problems.append(f"status: expected {expect_status!r}, got {result['status']!r}")

    if "expect_species_shown" in case and result["status"] == "ok":
        for sp in case["expect_species_shown"]:
            if f"{sp}:" not in result["text"]:
                problems.append(f"expected species row {sp!r} not found in output")

    if "expect_date_applies" in case and result["status"] == "ok":
        want = case["expect_date_applies"]
        marker = "[MATCHES your date]" if want else "[does not cover your date]"
        if marker not in result["text"]:
            problems.append(f"expected date-applies={want} marker not found")

    if "expect_warning_contains" in case and result["status"] == "ok":
        joined = " ".join(result.get("warnings", []))
        if case["expect_warning_contains"] not in joined:
            problems.append(f"expected warning containing {case['expect_warning_contains']!r}")

    if "expect_water_resolved" in case:
        if result.get("water_name") != case["expect_water_resolved"]:
            problems.append(
                f"expected water_name {case['expect_water_resolved']!r}, "
                f"got {result.get('water_name')!r}"
            )

    return result, problems


def main():
    with open(EVAL_PATH) as f:
        eval_data = json.load(f)
    cases = eval_data["cases"]
    db = RegsDB()

    passed = 0
    for case in cases:
        result, problems = run_case(db, case)
        ok = not problems
        passed += ok
        status_str = "PASS" if ok else "FAIL"
        print(f"[{status_str}] {case['id']}: {case['water']!r} / {case.get('species')!r} -> {result['status']}")
        if not ok:
            for p in problems:
                print(f"         - {p}")
            print(f"         note: {case.get('notes', '')}")

    total = len(cases)
    pct = 100 * passed / total if total else 0
    print()
    print(f"{passed}/{total} passed ({pct:.1f}%)  -- A3 target 98%, minimum bar 95%")
    if pct < 95:
        sys.exit(1)


if __name__ == "__main__":
    main()

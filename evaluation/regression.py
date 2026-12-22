"""두 평가 결과를 비교해 나아진 사례와 나빠진 사례를 찾는다.

사용:
    python -m evaluation.regression v3.0-baseline after-fix
    python -m evaluation.regression evaluation/baselines/v3.0.summary.json latest

나빠진 사례가 있으면 종료 코드 1을 돌려준다.
"""

import argparse
import json
import sys
from pathlib import Path

RESULTS_DIR = Path(__file__).resolve().parent / "results"


def load_summary(name: str) -> dict:
    path = Path(name)
    if not path.is_file():
        path = RESULTS_DIR / f"{name}.summary.json"
    return json.loads(path.read_text(encoding="utf-8"))


def compare(before: dict, after: dict) -> list[dict]:
    rows = []
    for case_id in before:
        if case_id not in after:
            continue
        old, new = before[case_id], after[case_id]
        changed_checks = [
            f"{name} {old['checks'].get(name, 0)}→{count}"
            for name, count in new["checks"].items() if count != old["checks"].get(name, 0)
        ]
        if new["passed"] > old["passed"]:
            verdict = "개선"
        elif new["passed"] < old["passed"]:
            verdict = "하락"
        else:
            verdict = "동일"
        rows.append({"case": case_id, "title": new["title"], "before": old["passed"], "after": new["passed"],
                     "runs": new["runs"], "verdict": verdict, "checks": changed_checks})
    return rows


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="평가 결과 비교")
    parser.add_argument("before")
    parser.add_argument("after")
    args = parser.parse_args()

    rows = compare(load_summary(args.before), load_summary(args.after))
    print(f"{'사례':<5}{'이전':<6}{'이후':<6}{'판정':<5}달라진 검사")
    for row in rows:
        if row["verdict"] != "동일" or row["checks"]:
            print(f"{row['case']:<5}{row['before']}/{row['runs']:<4}{row['after']}/{row['runs']:<4}"
                  f"{row['verdict']:<5}{', '.join(row['checks']) or '-'}")
    counts = {v: sum(1 for r in rows if r["verdict"] == v) for v in ("개선", "하락", "동일")}
    print(f"\n개선 {counts['개선']} / 하락 {counts['하락']} / 동일 {counts['동일']}")
    return 1 if counts["하락"] else 0


if __name__ == "__main__":
    sys.exit(main())

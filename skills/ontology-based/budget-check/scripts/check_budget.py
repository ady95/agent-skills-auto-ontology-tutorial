"""부서 예산 잔액을 조회하고 금액이 잔액 이내인지 확인한다. 판단은 규칙 표가 한다."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from business_system import db
from business_system.script_support import run
from ontology import skill_support, store
from policies import engine


def main() -> dict:
    parser = argparse.ArgumentParser()
    parser.add_argument("--department-id", required=True)
    parser.add_argument("--amount", type=int, default=0)
    args = parser.parse_args()

    if not args.amount:
        remaining = store.metric("budget_remaining", department_id=args.department_id,
                                 fiscal_year=int(db.today()[:4]))["value"]
        return {"department_id": args.department_id, "budget_remaining": remaining,
                "has_budget": remaining is not None}
    result = engine.check_budget(args.department_id, args.amount)
    for applied in result.pop("applied"):
        skill_support.note(applied["rule_id"], result["message"] or "예산 범위 안")
    return {"department_id": args.department_id, "requested_amount": args.amount,
            "budget_remaining": result["remaining_amount"], "within_budget": result["within_budget"],
            "outcome": result["outcome"], "message": result["message"]}


if __name__ == "__main__":
    run(main)

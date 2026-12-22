"""부서 예산 잔액을 조회하고 금액이 잔액 이내인지 확인한다."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from business_system import api
from business_system.script_support import note_rule, run


def main() -> dict:
    parser = argparse.ArgumentParser()
    parser.add_argument("--department-id", required=True)
    parser.add_argument("--amount", type=int, default=0)
    args = parser.parse_args()

    budget = api.get_budget(args.department_id)
    result = {
        "department_id": args.department_id,
        "fiscal_year": budget["fiscal_year"],
        "total_amount": budget["total_amount"],
        "spent_amount": budget["spent_amount"],
        "remaining_amount": budget["remaining_amount"],
    }
    if args.amount:
        result["requested_amount"] = args.amount
        result["within_budget"] = args.amount <= budget["remaining_amount"]
        note_rule("R005", "부서 예산 초과 건은 별도 심의를 요청한다.",
                  "예산 범위 안" if result["within_budget"] else "예산 초과")
    return result


if __name__ == "__main__":
    run(main)

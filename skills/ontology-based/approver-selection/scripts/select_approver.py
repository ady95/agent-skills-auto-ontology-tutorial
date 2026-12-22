"""구매 금액과 비용 부담 부서로 승인권자를 정한다. 판단은 규칙 표(policies/rules.yaml)가 한다."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from business_system.script_support import run
from ontology import skill_support
from policies import engine


def main() -> dict:
    parser = argparse.ArgumentParser()
    parser.add_argument("--requester-id", required=True)
    parser.add_argument("--amount", type=int, required=True)
    parser.add_argument("--department-id", help="비용 부담 부서. 요청자의 소속이 둘 이상이면 반드시 준다")
    args = parser.parse_args()

    result = engine.select_approver(args.requester_id, args.amount, args.department_id)
    for applied in result.pop("applied", []):
        skill_support.note(applied["rule_id"], result.get("reason", ""))
    result.pop("facts", None)
    return result


if __name__ == "__main__":
    run(main)

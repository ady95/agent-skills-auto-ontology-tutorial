"""구매 금액과 요청자의 부서로 승인권자를 결정한다."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from business_system import api
from business_system.script_support import run

TEAM_LEAD_LIMIT = 1_000_000  # 이 금액 미만은 팀장, 이상은 본부장


def main() -> dict:
    parser = argparse.ArgumentParser()
    parser.add_argument("--requester-id", required=True)
    parser.add_argument("--amount", type=int, required=True)
    args = parser.parse_args()

    requester = api.get_employee(args.requester_id)
    if not requester["departments"]:
        return {"needs_review": True, "reason": "요청자의 현재 소속 부서가 없습니다."}

    department = api.get_department(requester["departments"][0]["department_id"])
    parent = api.get_department(department["parent_id"]) if department["parent_id"] else None

    if args.amount < TEAM_LEAD_LIMIT or parent is None:
        rule, approver_department = "R003", department
    else:
        rule, approver_department = "R004", parent
    reason = f"{approver_department['name']} 부서장"

    if approver_department["manager_id"] == args.requester_id:
        if approver_department is department and parent is not None:
            approver_department = parent
            reason = f"요청자가 부서장 본인이어서 상위 부서 {parent['name']} 부서장에게 올림"
        else:
            return {"needs_review": True, "rule": rule,
                    "reason": "요청자가 최상위 부서장 본인이어서 승인권자를 정할 수 없습니다."}

    approver = api.get_employee(approver_department["manager_id"])
    return {
        "needs_review": False,
        "approver_id": approver["employee_id"],
        "approver_name": approver["name"],
        "approver_title": approver["title"],
        "rule": rule,
        "reason": reason,
        "request_department_id": department["department_id"],
    }


if __name__ == "__main__":
    run(main)

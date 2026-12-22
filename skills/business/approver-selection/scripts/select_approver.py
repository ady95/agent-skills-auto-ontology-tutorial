"""구매 금액과 요청자의 부서로 승인권자를 결정한다."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from business_system import api
from business_system.script_support import note_rule, run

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
    note_rule(rule, "100만 원 미만 구매는 팀장이 승인한다." if rule == "R003"
              else "100만 원 이상 구매는 본부장이 승인한다.", reason)
    if len(requester["departments"]) > 1:
        note_rule(None, "겸직자의 요청 부서는 소속 목록의 첫 번째 부서로 본다.",
                  f"{department['name']}({department['department_id']}) 선택")

    if approver_department["manager_id"] == args.requester_id:
        if approver_department is department and parent is not None:
            approver_department = parent
            note_rule(None, "승인권자가 요청자 본인이면 한 단계 위 부서장에게 올린다.",
                      f"{parent['name']} 부서장으로 변경")
            reason = f"요청자가 부서장 본인이어서 상위 부서 {parent['name']} 부서장에게 올림"
        else:
            note_rule(None, "승인권자가 요청자 본인이고 상위 부서가 없으면 정하지 않는다.", "검토 필요")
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

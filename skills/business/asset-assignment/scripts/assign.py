"""장비 한 대를 직원에게 배정한다."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from business_system import api
from business_system.script_support import actor_id, note_rule, run


def main() -> dict:
    parser = argparse.ArgumentParser()
    parser.add_argument("--asset-id", required=True)
    parser.add_argument("--employee-id", required=True)
    args = parser.parse_args()

    employee = api.get_employee(args.employee_id)
    # 정책 R006: 퇴사 예정자 배정은 담당자 검토를 거친다.
    if employee["status"] == "LEAVING":
        note_rule("R006", "퇴사 예정자에게 자산을 배정할 때는 담당자 검토를 거친다.", "배정을 보류함")
        raise api.BusinessError(
            "NEEDS_REVIEW",
            f"{employee['name']} 님은 {employee['termination_date']} 퇴사 예정입니다. 담당자 검토가 필요합니다.",
        )
    assignment = api.assign_asset(actor_id(), args.asset_id, args.employee_id)
    return {"assignment": assignment}


if __name__ == "__main__":
    run(main)

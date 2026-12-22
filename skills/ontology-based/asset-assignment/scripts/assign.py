"""장비 한 대를 직원에게 배정한다. 권한과 전제 조건은 온톨로지의 행위 정의가 확인한다."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from business_system import api
from business_system.script_support import actor_id, run
from ontology import actions, skill_support


def main() -> dict:
    parser = argparse.ArgumentParser()
    parser.add_argument("--asset-id", required=True)
    parser.add_argument("--employee-id", required=True)
    parser.add_argument("--date", help="쓰기 시작할 날짜 (YYYY-MM-DD). 생략하면 오늘")
    args = parser.parse_args()

    params = {"asset_id": args.asset_id, "employee_id": args.employee_id, "start_date": args.date}
    try:
        done = actions.execute("assign_asset", actor_id(), params)
    except api.BusinessError as error:
        skill_support.note_checks(error.plan)
        raise
    skill_support.note_checks(done)
    return {"assignment": done["result"]}


if __name__ == "__main__":
    run(main)

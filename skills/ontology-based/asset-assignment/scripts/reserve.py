"""장비 한 대를 정해진 기간 동안 직원 앞으로 예약한다. 장비를 내주지는 않는다. (온톨로지 1.1)"""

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
    parser.add_argument("--start-date", required=True, help="쓰기 시작할 날짜 (YYYY-MM-DD)")
    parser.add_argument("--end-date", required=True, help="예약이 끝나는 날짜 (YYYY-MM-DD). 그날은 포함하지 않는다")
    parser.add_argument("--purpose", default="")
    args = parser.parse_args()

    params = {"asset_id": args.asset_id, "employee_id": args.employee_id, "start_date": args.start_date,
              "end_date": args.end_date, "purpose": args.purpose}
    try:
        done = actions.execute("reserve_asset", actor_id(), params)
    except api.BusinessError as error:
        if hasattr(error, "plan"):      # 행위의 확인에서 걸린 경우에만 확인 결과가 있다
            skill_support.note_checks(error.plan)
        raise
    skill_support.note_checks(done)
    return {"reservation": done["result"]}


if __name__ == "__main__":
    run(main)

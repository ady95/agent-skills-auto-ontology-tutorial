"""구매 요청을 만들고 승인 요청을 올린다. 전제 조건을 다시 확인한 뒤 실행한다."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from business_system import api
from business_system.script_support import actor_id, run
from ontology import actions, skill_support


def main() -> dict:
    parser = argparse.ArgumentParser()
    parser.add_argument("--requester-id", required=True)
    parser.add_argument("--product-id", required=True)
    parser.add_argument("--quantity", type=int, required=True)
    parser.add_argument("--department-id", help="비용 부담 부서. 요청자의 소속이 둘 이상이면 반드시 준다")
    parser.add_argument("--reason", default="")
    args = parser.parse_args()

    params = {"requester_id": args.requester_id, "product_id": args.product_id, "quantity": args.quantity,
              "department_id": args.department_id, "reason": args.reason}
    try:
        done = actions.execute("request_purchase", actor_id(), params)
    except api.BusinessError as error:
        if hasattr(error, "plan"):      # 행위의 확인에서 걸린 경우에만 확인 결과가 있다
            skill_support.note_checks(error.plan)
        raise
    skill_support.note_checks(done)
    return {"request": done["result"], "approver_id": done["context"]["approver_id"]}


if __name__ == "__main__":
    run(main)

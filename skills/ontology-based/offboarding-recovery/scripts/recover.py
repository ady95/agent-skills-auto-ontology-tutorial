"""퇴사하는 직원이 쓰던 장비 한 대를 회수한다. 실행은 온톨로지의 반납 행위가 한다."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from business_system.api import BusinessError
from business_system.script_support import actor_id, note_rule, run
from list_targets import RECOVERY_LEAD_DAYS, targets
from ontology import actions


def main() -> dict:
    parser = argparse.ArgumentParser()
    parser.add_argument("--asset-id", required=True)
    args = parser.parse_args()

    owner = next((person for person in targets()
                  if args.asset_id in [asset["asset_id"] for asset in person["assets"]]), None)
    if owner is None:
        raise BusinessError("NOT_A_TARGET", f"회수 대상자가 쓰는 장비가 아닙니다: {args.asset_id}")
    note_rule(None, f"[K14] 퇴사일 {RECOVERY_LEAD_DAYS}일 전부터 회수할 수 있다.",
              f"{owner['employee_id']}의 장비는 {owner['recoverable_from']}부터")
    if not owner["recoverable"]:
        raise BusinessError("NOT_YET", f"{owner['recoverable_from']}부터 회수할 수 있습니다. "
                                       f"(퇴사일 {owner['termination_date']}의 {RECOVERY_LEAD_DAYS}일 전)")
    done = actions.execute("return_asset", actor_id(), {"asset_id": args.asset_id})
    return {"recovered": done["result"], "employee_id": owner["employee_id"]}


if __name__ == "__main__":
    run(main)

"""퇴사 예정자와 퇴사자가 사용 중인 장비, 그리고 그들이 올린 승인 대기 구매 요청을 조회한다."""

import argparse
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from business_system import db
from business_system.script_support import note_rule, run
from ontology import store

# 아래 두 값은 온톨로지에 없다. 이 Skill을 쓴 사람이 정한 것이며 등록부의 후보다.
TARGET_STATUSES = ["LEAVING", "LEFT"]   # K13. 값의 뜻은 온톨로지의 EmploymentStatus에 있다
RECOVERY_LEAD_DAYS = 7                  # K14. 퇴사일 며칠 전부터 회수할 수 있는가


def targets(employee_id: str | None = None) -> list[dict]:
    people = [person for status in TARGET_STATUSES for person in store.instances("Employee", status=status)
              if employee_id in (None, person["employee_id"])]
    today, rows = date.fromisoformat(db.today()), []
    for person in sorted(people, key=lambda item: item["employee_id"]):
        leaving = date.fromisoformat(person["termination_date"])
        opens = leaving - timedelta(days=RECOVERY_LEAD_DAYS)
        assets = []
        for asset in store.related("Employee", person["employee_id"], "held_by"):
            product = store.related("Asset", asset["asset_id"], "instance_of")[0]
            assets.append({"asset_id": asset["asset_id"], "product_id": product["product_id"],
                           "product_name": product["name"], "status": asset["status"], "recoverable": today >= opens})
        pending = [{key: request[key] for key in ("request_id", "quantity", "request_amount")}
                   for request in store.related("Employee", person["employee_id"], "requested_by")
                   if request["status"] == "PENDING"]
        rows.append({"employee_id": person["employee_id"], "status": person["status"],
                     "termination_date": person["termination_date"], "recoverable_from": opens.isoformat(),
                     "recoverable": today >= opens, "assets": assets, "pending_purchase_requests": pending})
    return rows


def main() -> dict:
    parser = argparse.ArgumentParser()
    parser.add_argument("--employee-id")
    args = parser.parse_args()
    note_rule(None, "[K13] 회수 대상자는 재직 상태가 퇴사 예정이거나 퇴사인 직원이다.")
    note_rule(None, f"[K14] 퇴사일 {RECOVERY_LEAD_DAYS}일 전부터 회수할 수 있다.")
    return {"as_of": db.today(), "recovery_lead_days": RECOVERY_LEAD_DAYS, "targets": targets(args.employee_id)}


if __name__ == "__main__":
    run(main)

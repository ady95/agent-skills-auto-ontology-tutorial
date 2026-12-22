"""퇴사 예정자와 퇴사자가 사용 중인 장비, 그리고 그들이 올린 승인 대기 구매 요청을 조회한다."""

import argparse
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from business_system import db
from business_system.script_support import run

RECOVERY_LEAD_DAYS = 7      # 퇴사일 며칠 전부터 회수할 수 있는가


def main() -> dict:
    parser = argparse.ArgumentParser()
    parser.add_argument("--employee-id")
    args = parser.parse_args()

    conn = db.connect()
    try:
        people = [dict(row) for row in conn.execute(
            "SELECT employee_id, status, termination_date FROM employees "
            "WHERE status IN ('LEAVING', 'LEFT') AND (? IS NULL OR employee_id = ?) ORDER BY employee_id",
            (args.employee_id, args.employee_id))]
        today = date.fromisoformat(db.today())
        for person in people:
            days_left = (date.fromisoformat(person["termination_date"]) - today).days
            person["days_until_termination"] = days_left
            person["recoverable"] = days_left <= RECOVERY_LEAD_DAYS
            person["assets"] = [dict(row) | {"recoverable": person["recoverable"]} for row in conn.execute(
                "SELECT a.asset_id, a.product_id, p.name AS product_name, a.status "
                "FROM assets AS a JOIN products AS p ON p.product_id = a.product_id "
                "WHERE a.assigned_to = ? ORDER BY a.asset_id", (person["employee_id"],))]
            person["pending_purchase_requests"] = [dict(row) for row in conn.execute(
                "SELECT request_id, product_id, quantity, total_amount FROM purchase_requests "
                "WHERE requester_id = ? AND status = 'PENDING' ORDER BY request_id", (person["employee_id"],))]
    finally:
        conn.close()
    return {"as_of": db.today(), "recovery_lead_days": RECOVERY_LEAD_DAYS, "targets": people}


if __name__ == "__main__":
    run(main)

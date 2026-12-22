"""지식 후보를 업무 DB에 대 보고 반례를 찾는다.

후보마다 "이 문장이 참이라면 결과가 0건이어야 하는 질의"를 하나씩 둔다.
결과가 나오면 그 행이 반례다. 반례가 있다고 후보가 틀린 것은 아니다.
후보를 고쳐 쓰거나, 예외 조건을 붙이거나, 현업에 물어볼 질문이 생긴 것이다.

사용:
    python -m auto_ontology.counterexamples            # 전체 요약
    python -m auto_ontology.counterexamples C03        # 한 후보의 반례 행
"""

import argparse
import sys

from business_system import db

CLAIMS = [
    {"id": "C01", "claim": "직원은 한 시점에 한 부서에만 속한다",
     "sql": """SELECT employee_id, COUNT(*) AS departments FROM employee_departments
               WHERE start_date <= :today AND (end_date IS NULL OR end_date >= :today)
               GROUP BY employee_id HAVING COUNT(*) > 1"""},
    {"id": "C02", "claim": "직원의 소속 기록은 한 줄이다 (소속이 바뀐 적이 없다)",
     "sql": """SELECT employee_id, COUNT(*) AS records FROM employee_departments
               GROUP BY employee_id HAVING COUNT(*) > 1"""},
    {"id": "C03", "claim": "창고에 있는 장비는 모두 내줄 수 있다",
     "sql": """SELECT a.asset_id, a.status,
                      (SELECT r.reservation_id FROM reservations AS r WHERE r.asset_id = a.asset_id
                       AND r.status = 'ACTIVE' AND r.start_at <= :today AND r.end_at > :today) AS reservation_id
               FROM assets AS a
               WHERE a.assigned_to IS NULL AND (a.status <> 'NORMAL' OR EXISTS (
                     SELECT 1 FROM reservations AS r WHERE r.asset_id = a.asset_id
                     AND r.status = 'ACTIVE' AND r.start_at <= :today AND r.end_at > :today))
               ORDER BY a.asset_id"""},
    {"id": "C04", "claim": "재고 수량(inventory)은 창고에 있는 장비 수와 같다",
     "sql": """SELECT i.product_id, i.quantity_on_hand, COUNT(a.asset_id) AS assets_in_warehouse
               FROM inventory AS i JOIN products AS p ON p.product_id = i.product_id
               LEFT JOIN assets AS a ON a.product_id = i.product_id AND a.assigned_to IS NULL
               WHERE p.tracking = 'ASSET'
               GROUP BY i.product_id HAVING i.quantity_on_hand <> COUNT(a.asset_id)"""},
    {"id": "C05", "claim": "장비를 쓰고 있는 사람은 모두 재직 중이다",
     "sql": """SELECT a.asset_id, e.employee_id, e.status, e.termination_date
               FROM assets AS a JOIN employees AS e ON e.employee_id = a.assigned_to
               WHERE e.status <> 'ACTIVE' ORDER BY a.asset_id"""},
    {"id": "C06", "claim": "예약은 재직 중인 직원 앞으로만 잡는다",
     "sql": """SELECT r.reservation_id, r.asset_id, e.employee_id, e.status
               FROM reservations AS r JOIN employees AS e ON e.employee_id = r.reserved_for
               WHERE r.status = 'ACTIVE' AND e.status <> 'ACTIVE'"""},
    {"id": "C07", "claim": "구매 요청의 승인권자는 요청 부서의 부서장이다",
     "sql": """SELECT pr.request_id, pr.total_amount, pr.department_id, d.manager_id, pr.approver_id
               FROM purchase_requests AS pr JOIN departments AS d ON d.department_id = pr.department_id
               WHERE pr.approver_id IS NOT NULL AND pr.approver_id <> d.manager_id"""},
    {"id": "C08", "claim": "100만 원 이상 요청의 승인권자는 상위 부서의 부서장이다 (R004)",
     "sql": """SELECT pr.request_id, pr.total_amount, pr.approver_id, parent.manager_id AS expected
               FROM purchase_requests AS pr JOIN departments AS d ON d.department_id = pr.department_id
               LEFT JOIN departments AS parent ON parent.department_id = d.parent_id
               WHERE pr.total_amount >= 1000000 AND pr.approver_id IS NOT NULL
                 AND pr.approver_id IS NOT parent.manager_id"""},
    {"id": "C09", "claim": "진행 중인 구매 요청의 금액은 그 부서의 예산 잔액 이내다 (R005)",
     "sql": """SELECT pr.request_id, pr.department_id, pr.total_amount,
                      b.total_amount - b.spent_amount AS remaining_amount
               FROM purchase_requests AS pr JOIN budgets AS b ON b.department_id = pr.department_id
               WHERE pr.status IN ('DRAFT', 'PENDING') AND pr.total_amount > b.total_amount - b.spent_amount"""},
    {"id": "C10", "claim": "구매 요청의 부서는 요청자가 지금 속한 부서다",
     "sql": """SELECT pr.request_id, pr.requester_id, pr.department_id FROM purchase_requests AS pr
               WHERE NOT EXISTS (SELECT 1 FROM employee_departments AS ed
                     WHERE ed.employee_id = pr.requester_id AND ed.department_id = pr.department_id
                       AND ed.start_date <= :today AND (ed.end_date IS NULL OR ed.end_date >= :today))"""},
]


def check(claim: dict) -> list[dict]:
    with db.connect() as connection:
        rows = connection.execute(claim["sql"], {"today": db.today()}).fetchall()
    return [dict(row) for row in rows]


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="지식 후보의 반례 검색")
    parser.add_argument("claim", nargs="?", help="후보 ID (예: C03)")
    args = parser.parse_args()

    if args.claim:
        claim = next(c for c in CLAIMS if c["id"] == args.claim)
        rows = check(claim)
        print(f"{claim['id']} {claim['claim']}: 반례 {len(rows)}건")
        for row in rows:
            print("  " + ", ".join(f"{key}={value}" for key, value in row.items()))
        return 0

    print(f"{'ID':<5}{'반례':<6}후보")
    for claim in CLAIMS:
        rows = check(claim)
        print(f"{claim['id']:<5}{len(rows):<8}{claim['claim']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

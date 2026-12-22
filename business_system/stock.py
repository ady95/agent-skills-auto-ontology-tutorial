"""가용재고의 공통 계산 (v3.5).

세 Skill이 각자 계산하던 "쓸 수 있는 재고"를 한 곳에서 계산한다.
tests/test_business_system.py의 기준 질의와 같은 조건이다.

    쓸 수 있는 장비 = 정상 상태이고, 배정되지 않았고, 요청 기간과 겹치는 진행 중 예약이 없는 장비

기간은 시작 포함, 종료 제외다. 현재의 장비 상태와 배정이 요청 기간에도 유지된다고 가정한다.
수량으로만 관리하는 제품(tracking = QUANTITY)은 개별 장비가 없으므로 창고 수량을 그대로 쓴다.
"""

from datetime import datetime, timedelta

from business_system import api, db

AVAILABLE_SQL = """
SELECT a.asset_id
FROM assets AS a
WHERE a.product_id = :product_id
  AND a.status = 'NORMAL'
  AND a.assigned_to IS NULL
  AND NOT EXISTS (
    SELECT 1
    FROM reservations AS r
    WHERE r.asset_id = a.asset_id
      AND r.status = 'ACTIVE'
      AND r.start_at < :requested_end
      AND r.end_at > :requested_start
  )
ORDER BY a.asset_id
"""


def _period(date: str | None) -> tuple[str, str]:
    """기준일 하루를 요청 기간으로 바꾼다. 날짜가 없으면 업무 시각의 오늘이다."""
    day = datetime.fromisoformat(date) if date else datetime.fromisoformat(db.now())
    start = day.replace(hour=0, minute=0, second=0, microsecond=0)
    return start.isoformat(), (start + timedelta(days=1)).isoformat()


def available_stock(product_id: str, date: str | None = None) -> dict:
    """기준일에 쓸 수 있는 재고를 돌려준다. 수량과 함께 장비 ID 목록, 제외한 이유별 수량을 담는다."""
    product = next((p for p in api.list_products("") if p["product_id"] == product_id), None)
    if product is None:
        raise api.BusinessError("NOT_FOUND", f"제품을 찾을 수 없습니다: {product_id}")
    on_hand = api.get_inventory(product_id)["quantity_on_hand"]
    start, end = _period(date)
    result = {"product_id": product_id, "name": product["name"], "tracking": product["tracking"],
              "as_of": start[:10], "quantity_on_hand": on_hand}

    if product["tracking"] != "ASSET":
        return {**result, "available_quantity": on_hand, "asset_ids": [],
                "excluded": {"not_normal": 0, "reserved": 0}}

    conn = db.connect()
    try:
        rows = conn.execute(AVAILABLE_SQL, {"product_id": product_id, "requested_start": start,
                                            "requested_end": end}).fetchall()
    finally:
        conn.close()
    asset_ids = [row["asset_id"] for row in rows]
    in_warehouse = api.list_assets(product_id, in_warehouse_only=True)
    not_normal = [a["asset_id"] for a in in_warehouse if a["status"] != "NORMAL"]
    reserved = [a["asset_id"] for a in in_warehouse
                if a["status"] == "NORMAL" and a["asset_id"] not in asset_ids]
    return {**result, "available_quantity": len(asset_ids), "asset_ids": asset_ids,
            "excluded": {"not_normal": len(not_normal), "reserved": len(reserved)}}

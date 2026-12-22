"""v0.1 업무 시스템 검증: 초기 데이터의 기대값과 업무 API의 동작."""

import json

import pytest

from business_system import api, db, tools

LAPTOP = "P-LT-STD"
MONITOR = "P-MN-27"
ASSET_ADMIN = "E012"   # 총무팀 오수아
DEVELOPER = "E008"     # 개발팀 김민준
TEAM_LEAD = "E002"     # 개발팀장 박도현

# 담당자가 확인한 배정 가능 장비를 구하는 기준 질의.
# 현재 상태가 요청 기간에도 유지된다고 가정한다. 기간은 시작 포함, 종료 제외다.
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
ORDER BY a.asset_id;
"""


def available(product_id, start="2027-03-08T00:00:00", end="2027-03-09T00:00:00"):
    conn = db.connect()
    try:
        rows = conn.execute(
            AVAILABLE_SQL, {"product_id": product_id, "requested_start": start, "requested_end": end}
        ).fetchall()
    finally:
        conn.close()
    return [row["asset_id"] for row in rows]


def test_laptop_seed_matches_the_story():
    """노트북 10대 가운데 3대는 예약 중이고 2대는 고장 상태다. 두 집합은 겹치지 않는다."""
    assets = api.list_assets(LAPTOP)
    reserved = {r["asset_id"] for r in api.list_reservations(LAPTOP) if r["status"] == "ACTIVE"}
    not_normal = {a["asset_id"] for a in assets if a["status"] != "NORMAL"}

    assert len(assets) == 10
    assert api.get_inventory(LAPTOP)["quantity_on_hand"] == 10
    assert all(a["assigned_to"] is None for a in assets)
    assert len(reserved) == 3
    assert len(not_normal) == 2
    assert reserved.isdisjoint(not_normal)


def test_available_assets_by_reference_sql():
    assert available(LAPTOP) == ["A-LT-001", "A-LT-002", "A-LT-003", "A-LT-007", "A-LT-008"]
    assert available(MONITOR) == ["A-MN-009", "A-MN-010", "A-MN-011", "A-MN-014"]


def test_reservation_end_is_exclusive():
    """예약 종료 시각과 요청 시작 시각이 같으면 겹치지 않는다."""
    ids = available(LAPTOP, start="2027-03-15T00:00:00", end="2027-03-16T00:00:00")
    assert "A-LT-004" in ids and "A-LT-005" in ids
    assert "A-LT-006" not in ids


def test_inventory_equals_warehouse_assets():
    for product_id in (LAPTOP, "P-LT-PRO", MONITOR):
        in_warehouse = api.list_assets(product_id, in_warehouse_only=True)
        assert api.get_inventory(product_id)["quantity_on_hand"] == len(in_warehouse)


def test_same_name_employees():
    found = api.find_employees("김민준")
    assert [e["employee_id"] for e in found] == ["E008", "E009"]
    assert [e["departments"][0]["name"] for e in found] == ["개발팀", "재무팀"]


def test_concurrent_and_past_departments():
    concurrent = api.get_employee("E010")["departments"]
    moved = api.get_employee("E011")["departments"]
    assert [d["name"] for d in concurrent] == ["개발팀", "AI전담팀"]
    assert [d["name"] for d in moved] == ["개발팀"]


def test_assign_and_return_asset():
    assignment = api.assign_asset(ASSET_ADMIN, "A-LT-001", DEVELOPER)
    assert assignment["returned_at"] is None
    assert api.get_inventory(LAPTOP)["quantity_on_hand"] == 9
    assert "A-LT-001" in [a["asset_id"] for a in api.list_employee_assets(DEVELOPER)]

    with pytest.raises(api.BusinessError) as error:
        api.assign_asset(ASSET_ADMIN, "A-LT-001", TEAM_LEAD)
    assert error.value.code == "INVALID_STATE"

    returned = api.return_asset(ASSET_ADMIN, "A-LT-001")
    assert returned["returned_at"] == "2027-03-02T09:00:00"
    assert api.get_inventory(LAPTOP)["quantity_on_hand"] == 10


def test_only_asset_admin_can_assign():
    with pytest.raises(api.BusinessError) as error:
        api.assign_asset(DEVELOPER, "A-LT-001", DEVELOPER)
    assert error.value.code == "FORBIDDEN"
    assert api.list_assets(LAPTOP)[0]["assigned_to"] is None


def test_v01_does_not_check_reservation_or_condition():
    """v0.1 API는 예약 중이거나 고장 난 장비도 배정해 버린다. 이후 장에서 이 문제를 다룬다."""
    api.assign_asset(ASSET_ADMIN, "A-LT-004", DEVELOPER)   # 예약 중
    api.assign_asset(ASSET_ADMIN, "A-LT-009", DEVELOPER)   # 고장
    assigned = [a["asset_id"] for a in api.list_employee_assets(DEVELOPER)]
    assert "A-LT-004" in assigned and "A-LT-009" in assigned


def test_purchase_request_flow():
    before = api.get_budget("D110")["spent_amount"]

    draft = api.create_purchase_request(DEVELOPER, DEVELOPER, MONITOR, 2, "신규 입사자용")
    assert draft["request_id"] == "PR-2027-0004"
    assert (draft["status"], draft["total_amount"], draft["department_id"]) == ("DRAFT", 700000, "D110")

    pending = api.submit_purchase_request(DEVELOPER, draft["request_id"], TEAM_LEAD)
    assert (pending["status"], pending["approver_id"]) == ("PENDING", TEAM_LEAD)

    with pytest.raises(api.BusinessError) as error:
        api.decide_purchase_request(DEVELOPER, draft["request_id"], "APPROVED")
    assert error.value.code == "FORBIDDEN"

    approved = api.decide_purchase_request(TEAM_LEAD, draft["request_id"], "APPROVED")
    assert approved["status"] == "APPROVED"
    assert api.get_budget("D110")["spent_amount"] == before + 700000
    assert len(api.get_purchase_request(draft["request_id"])["approvals"]) == 1


def test_writes_are_audited():
    api.assign_asset(ASSET_ADMIN, "A-LT-002", DEVELOPER)
    api.create_purchase_request(DEVELOPER, DEVELOPER, LAPTOP, 1)
    actions = [log["action"] for log in api.list_audit_logs()]
    assert actions == ["CREATE_PURCHASE_REQUEST", "ASSIGN_ASSET"]


def test_tool_schemas_hide_actor():
    names = [schema["function"]["name"] for schema in tools.TOOL_SCHEMAS]
    assert len(names) == 16 and "assign_asset" in names
    for schema in tools.TOOL_SCHEMAS:
        assert "actor_id" not in schema["function"]["parameters"]["properties"]


def test_call_tool_uses_the_real_actor():
    """모델이 actor_id를 끼워 넣어도 실제 실행자의 권한으로 판단한다."""
    forged = {"asset_id": "A-LT-001", "employee_id": DEVELOPER, "actor_id": ASSET_ADMIN}
    denied = json.loads(tools.call_tool("assign_asset", forged, actor_id=DEVELOPER))
    assert denied == {
        "ok": False,
        "error": {"code": "FORBIDDEN", "message": "자산 배정과 반납은 총무팀 담당자만 실행할 수 있습니다."},
    }

    allowed = json.loads(tools.call_tool("get_inventory", '{"product_id": "P-LT-STD"}', actor_id=DEVELOPER))
    assert allowed["result"]["quantity_on_hand"] == 10

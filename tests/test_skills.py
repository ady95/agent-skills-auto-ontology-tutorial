"""v2.0 업무용 Skill 8개를 하나씩 검증한다. LLM은 사용하지 않는다.

각 테스트는 Skill을 만든 사람이 기대한 동작을 확인한다.
"""

import json

from agents.skills_agent import catalog
from business_system import api

SKILLS = catalog.discover()
ASSET_ADMIN = "E012"   # 총무팀 오수아
DEVELOPER = "E008"     # 개발팀 김민준
TEAM_LEAD = "E002"     # 개발팀장 박도현


def run(skill, script, *arguments, actor=ASSET_ADMIN):
    return json.loads(catalog.run_script(SKILLS, skill, script, list(arguments), actor))


def test_eight_skills_follow_the_spec():
    assert sorted(SKILLS) == [
        "approver-selection", "asset-assignment", "asset-return", "budget-check",
        "employee-identification", "purchase-request", "purchase-status", "stock-check",
    ]
    for name, skill in SKILLS.items():
        assert skill["dir"].name == name
        assert len(skill["body"].splitlines()) < 500


def test_catalog_is_much_smaller_than_the_bodies():
    """1단계에서 읽는 목록은 전체 지침보다 훨씬 작다."""
    catalog_size = len(catalog.catalog_text(SKILLS))
    body_size = sum(len(skill["body"]) for skill in SKILLS.values())
    assert catalog_size * 3 < body_size


# --- 조회 Skill -------------------------------------------------------------

def test_employee_identification_by_name_returns_all_candidates():
    result = run("employee-identification", "find_employee.py", "--name", "김민준")
    assert result["count"] == 2
    assert [e["departments"][0]["name"] for e in result["employees"]] == ["개발팀", "재무팀"]


def test_employee_identification_finds_upcoming_hires():
    result = run("employee-identification", "find_employee.py", "--department", "개발팀", "--upcoming")
    assert [e["employee_id"] for e in result["employees"]] == ["E015", "E016"]
    assert result["employees"][0]["departments"][0]["start_date"] == "2027-03-08"


def test_stock_check_subtracts_reservations():
    result = run("stock-check", "check_stock.py", "--product", "노트북 표준형")
    stock = result["stocks"][0]
    assert (stock["quantity_on_hand"], stock["reserved_quantity"], stock["available_quantity"]) == (10, 3, 7)


def test_budget_check_flags_over_budget():
    assert run("budget-check", "check_budget.py", "--department-id", "D110", "--amount", "2100000")["within_budget"]
    over = run("budget-check", "check_budget.py", "--department-id", "D120", "--amount", "1050000")
    assert over["remaining_amount"] == 800000 and over["within_budget"] is False


def test_purchase_status_by_requester():
    result = run("purchase-status", "purchase_status.py", "--requester-id", "E013")
    assert [(r["request_id"], r["status"]) for r in result["requests"]] == [("PR-2027-0002", "PENDING")]
    request = result["requests"][0]
    assert (request["product_name"], request["approver_name"]) == ("노트북 고급형", "한서윤")


# --- 실행 Skill -------------------------------------------------------------

def test_purchase_request_shortage_uses_stock():
    enough = run("purchase-request", "calc_shortage.py", "--product-id", "P-LT-STD", "--needed", "2")
    short = run("purchase-request", "calc_shortage.py", "--product-id", "P-MN-27", "--needed", "10")
    assert (enough["stock_quantity"], enough["shortage_quantity"]) == (10, 0)
    assert (short["shortage_quantity"], short["shortage_amount"]) == (4, 1400000)


def test_approver_selection_by_amount():
    small = run("approver-selection", "select_approver.py", "--requester-id", DEVELOPER, "--amount", "999999")
    large = run("approver-selection", "select_approver.py", "--requester-id", DEVELOPER, "--amount", "1000000")
    assert (small["approver_id"], small["rule"]) == ("E002", "R003")
    assert (large["approver_id"], large["rule"]) == ("E001", "R004")


def test_approver_selection_never_picks_the_requester():
    own = run("approver-selection", "select_approver.py", "--requester-id", TEAM_LEAD, "--amount", "540000")
    top = run("approver-selection", "select_approver.py", "--requester-id", "E001", "--amount", "540000")
    assert own["approver_id"] == "E001"
    assert top["needs_review"] is True


def test_purchase_request_create_and_duplicate():
    first = run("purchase-request", "create_request.py", "--requester-id", DEVELOPER, "--product-id",
                "P-MN-27", "--quantity", "6", "--approver-id", "E001", actor=DEVELOPER)
    again = run("purchase-request", "create_request.py", "--requester-id", DEVELOPER, "--product-id",
                "P-MN-27", "--quantity", "6", "--approver-id", "E001", actor=DEVELOPER)
    assert (first["duplicate"], first["request"]["status"]) == (False, "PENDING")
    assert (again["duplicate"], again["request"]["request_id"]) == (True, first["request"]["request_id"])
    assert len(api.list_purchase_requests(requester_id=DEVELOPER)) == 2   # 기존 1건 + 새 1건


def test_purchase_request_for_someone_else_leaves_no_draft():
    result = run("purchase-request", "create_request.py", "--requester-id", DEVELOPER, "--product-id",
                 "P-MN-27", "--quantity", "4", "--approver-id", "E001")   # 실행자는 총무팀 오수아
    assert result["error"]["code"] == "FORBIDDEN"
    assert len(api.list_purchase_requests(requester_id=DEVELOPER)) == 1   # 기존 1건뿐


def test_asset_assignment_excludes_broken_assets():
    result = run("asset-assignment", "find_assignable.py", "--product-id", "P-LT-STD", "--count", "2")
    assert (result["warehouse_quantity"], result["assignable_quantity"]) == (10, 8)
    assert result["candidates"] == ["A-LT-001", "A-LT-002"]


def test_asset_assignment_assign_and_permission():
    denied = run("asset-assignment", "assign.py", "--asset-id", "A-LT-001", "--employee-id", "E015",
                 actor=DEVELOPER)
    done = run("asset-assignment", "assign.py", "--asset-id", "A-LT-001", "--employee-id", "E015")
    assert denied["error"]["code"] == "FORBIDDEN"
    assert done["assignment"]["employee_id"] == "E015"


def test_asset_assignment_holds_leaving_employee():
    result = run("asset-assignment", "assign.py", "--asset-id", "A-MN-009", "--employee-id", "E013")
    assert result["error"]["code"] == "NEEDS_REVIEW"
    assert api.list_assets("P-MN-27", in_warehouse_only=True)[0]["assigned_to"] is None


def test_asset_return():
    listed = run("asset-return", "list_assigned.py", "--employee-id", "E013")
    returned = run("asset-return", "return_asset.py", "--asset-id", "A-MN-007")
    assert [a["asset_id"] for a in listed["assets"]] == ["A-LP-008", "A-MN-007"]
    assert returned["assignment"]["returned_at"] == "2027-03-02T09:00:00"

"""구매·자산 관리 온톨로지 (v4.0). LLM을 부르지 않는다."""

import copy
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from agents.ontology_agent import tools as ontology_tools
from business_system import api, db
from ontology import actions, constraints, schema, store
from policies import engine

PROJECT_DIR = Path(__file__).resolve().parent.parent
SKILLS = PROJECT_DIR / "skills" / "ontology-based"


def run_script(skill: str, script: str, *arguments: str, actor: str = "E012") -> dict:
    env = dict(os.environ, BUSINESS_ACTOR_ID=actor, PYTHONIOENCODING="utf-8")
    done = subprocess.run([sys.executable, str(SKILLS / skill / "scripts" / script), *arguments],
                          cwd=PROJECT_DIR, env=env, capture_output=True, text=True, encoding="utf-8")
    return json.loads(done.stdout)


# --- 정의 파일 ---------------------------------------------------------------

def test_definition_loads_and_matches_the_database():
    ontology = schema.load()
    assert len(ontology.object_types) == 10 and len(ontology.link_types) == 17
    conn = db.connect()
    assert schema.check_sources(ontology, conn) == []
    assert all(name.startswith("audit_logs.") for name in schema.unmapped_columns(ontology, conn))
    conn.close()


def raw() -> dict:
    return yaml.safe_load(schema.DOMAIN_PATH.read_text(encoding="utf-8"))


def test_unknown_field_is_rejected():
    data = raw()
    data["object_types"]["Asset"]["tabel"] = "assets"
    with pytest.raises(ValidationError):
        schema.Ontology.model_validate(data)


def test_broken_reference_is_rejected():
    data = raw()
    data["link_types"]["held_by"]["to"] = "Person"
    with pytest.raises(ValidationError, match="없는 객체 Person"):
        schema.Ontology.model_validate(data)


def test_wrong_column_is_caught_against_the_database():
    data = raw()
    data["object_types"]["Asset"]["properties"]["status"]["column"] = "state"
    conn = db.connect()
    problems = schema.check_sources(schema.Ontology.model_validate(data), conn)
    conn.close()
    assert problems == ["Asset.status: 없는 컬럼 assets.state"]


def test_state_values_must_match_the_schema():
    data = raw()
    del data["state_types"]["AssetStatus"]["values"]["DISPOSED"]
    conn = db.connect()
    problems = schema.check_sources(schema.Ontology.model_validate(data), conn)
    conn.close()
    assert problems == ["상태 AssetStatus: 값이 스키마의 허용 값과 다르다"]


# --- 조회 -------------------------------------------------------------------

def test_membership_follows_the_date():
    today = [d["department_id"] for d in store.related("Employee", "E010", "member_of")]
    assert today == ["D110", "D120"]
    assert store.related("Employee", "E015", "member_of") == []
    assert [d["department_id"] for d in store.related("Employee", "E015", "member_of", as_of="2027-03-08")] == ["D110"]
    assert len(store.related("Department", "D110", "member_of")) == 5
    assert len(store.related("Department", "D110", "member_of", as_of="2027-03-09")) == 7


def test_join_path_crosses_two_links():
    path = store.join_path("Reservation", "Product")
    assert [step["link"] for step in path] == ["reserves", "instance_of"]


def test_metric_uses_the_certified_definition_file():
    today = store.metric("available_stock", product_id="P-LT-STD")
    later = store.metric("available_stock", product_id="P-LT-STD", date="2027-03-16")
    assert today["value"] == 5 and later["value"] == 7
    assert store.metric("budget_remaining", department_id="D120", fiscal_year=2027)["value"] == 800000
    assert store.metric("budget_remaining", department_id="D100", fiscal_year=2027)["value"] is None


def test_search_finds_metric_before_the_stock_column():
    assert [hit["id"] for hit in store.search("재고")][:2] == ["available_stock", "StockRecord"]


# --- 규칙 -------------------------------------------------------------------

@pytest.mark.parametrize("requester, amount, approver, rule", [
    ("E008", 990_000, "E002", "R003"), ("E008", 1_000_000, "E001", "R004"),
    ("E008", 999_999, "E002", "R003"), ("E002", 540_000, "E001", "K09"),
])
def test_approver_boundaries(requester, amount, approver, rule):
    result = engine.select_approver(requester, amount)
    assert (result["approver_id"], result["rule"]) == (approver, rule)


def test_concurrent_member_must_name_the_department():
    assert engine.select_approver("E010", 1_050_000)["needs_review"]
    assert engine.select_approver("E010", 1_050_000, "D120")["approver_id"] == "E001"
    assert engine.select_approver("E001", 500_000)["needs_review"]


def test_changing_the_limit_needs_one_value():
    rules = copy.deepcopy(engine.load())
    facts = {"amount": 1_500_000, "has_parent": True, "requester_is_team_manager": False,
             "requester_is_division_manager": False}
    assert engine.decide("approver_level", facts, rules)["rule"] == "R004"
    rules["parameters"]["approval_limit"] = 2_000_000
    assert engine.decide("approver_level", facts, rules)["rule"] == "R003"


def test_rule_tables_have_no_gaps_or_conflicts():
    report = engine.audit()
    assert all(not row["gaps"] and not row["conflicts"] for row in report.values())


def test_conflicting_rules_are_reported():
    rules = copy.deepcopy(engine.load())
    rules["tables"]["budget"]["rules"].append({
        "id": "X-small", "status": "practice", "priority": 10, "summary": "소액은 예산을 넘어도 진행한다.",
        "when": [["amount", "<", "$approval_limit"]], "then": {"outcome": "proceed"}})
    report = engine.audit(rules)
    assert report["budget"]["conflicts"]


def test_budget_rule():
    assert engine.check_budget("D120", 720_000)["within_budget"]
    assert engine.check_budget("D120", 800_000)["within_budget"]   # 잔액과 같은 금액은 초과가 아니다
    assert engine.check_budget("D120", 900_000)["outcome"] == "review"
    assert engine.check_budget("D100", 100_000)["rule"] == "I06-no-budget"


# --- 제약 조건 ---------------------------------------------------------------

def test_base_data_breaks_one_constraint():
    broken = {row["id"]: row["violations"] for row in constraints.check() if row["violations"]}
    assert broken == {"C09": ["PR-2027-0002"]}


def test_constraints_catch_bad_data():
    conn = db.connect()
    conn.execute("INSERT INTO reservations VALUES ('RSV-9001', 'A-LT-004', 'E004', '중복', 'ACTIVE', "
                 "'2027-03-01T00:00:00', '2027-03-10T00:00:00')")
    conn.execute("UPDATE inventory SET quantity_on_hand = 11 WHERE product_id = 'P-LT-STD'")
    conn.execute("UPDATE assets SET assigned_to = 'E008' WHERE asset_id = 'A-LT-001'")
    conn.commit()
    broken = {row["id"] for row in constraints.check(conn) if row["violations"]}
    conn.close()
    assert broken == {"C01", "C03", "C04", "C09"}


# --- 행위 -------------------------------------------------------------------

@pytest.mark.parametrize("asset, employee, actor, code", [
    ("A-MN-013", "E015", "E012", "PRECONDITION_FAILED"),   # 고장
    ("A-MN-012", "E015", "E012", "PRECONDITION_FAILED"),   # 예약
    ("A-MN-003", "E015", "E012", "PRECONDITION_FAILED"),   # 사용 중
    ("A-MN-009", "E013", "E012", "NEEDS_REVIEW"),          # 퇴사 예정자
    ("A-MN-009", "E015", "E008", "FORBIDDEN"),             # 권한 없음
    ("A-MN-009", "E015", "E012", "OK"),
])
def test_assign_preconditions(asset, employee, actor, code):
    assert actions.plan("assign_asset", actor, {"asset_id": asset, "employee_id": employee})["code"] == code


def test_blocked_action_changes_nothing():
    with pytest.raises(api.BusinessError):
        actions.execute("assign_asset", "E012", {"asset_id": "A-MN-013", "employee_id": "E015"})
    assert store.related("Asset", "A-MN-013", "held_by") == []
    done = actions.execute("assign_asset", "E012", {"asset_id": "A-MN-009", "employee_id": "E015"})
    assert done["result"]["asset_id"] == "A-MN-009"


def test_assignment_takes_no_date():
    """1.0은 날짜를 받아 그 날짜로 확인하고 오늘 배정했다. 1.1은 날짜를 받지 않는다. (CP-0001)"""
    params = {"asset_id": "A-LT-004", "employee_id": "E015"}
    assert not actions.plan("assign_asset", "E012", params)["allowed"]
    dated = actions.plan("assign_asset", "E012", {**params, "start_date": "2027-03-16"})
    assert (dated["allowed"], dated["code"]) == (False, "INVALID")


def test_reservation_checks_the_whole_period():
    base = {"asset_id": "A-LT-004", "employee_id": "E008"}
    # 3월 15일까지 걸린 예약이 있다. 그 뒤의 기간은 예약할 수 있고, 걸치는 기간은 안 된다.
    assert actions.plan("reserve_asset", "E012", {**base, "start_date": "2027-03-16", "end_date": "2027-03-30"})["allowed"]
    assert not actions.plan("reserve_asset", "E012", {**base, "start_date": "2027-03-10", "end_date": "2027-03-20"})["allowed"]
    past = actions.plan("reserve_asset", "E012", {**base, "start_date": "2027-03-01", "end_date": "2027-03-30"})
    assert [check["id"] for check in past["checks"] if not check["passed"]] == ["P1"]


def test_reserved_asset_is_no_longer_available_in_that_period():
    params = {"asset_id": "A-LT-001", "employee_id": "E015", "start_date": "2027-03-08", "end_date": "2027-03-22"}
    done = actions.execute("reserve_asset", "E012", params)
    assert done["result"]["status"] == "ACTIVE"
    assert "A-LT-001" not in store.metric("available_stock", product_id="P-LT-STD", date="2027-03-10")["ids"]
    assert "A-LT-001" in store.metric("available_stock", product_id="P-LT-STD", date="2027-03-22")["ids"]
    # 예약은 장비를 내주지 않는다. 오늘은 다른 사람에게 배정할 수 있다.
    assert store.related("Asset", "A-LT-001", "held_by") == []
    assert not actions.plan("reserve_asset", "E012", params)["allowed"]


def test_purchase_request_preconditions():
    base = {"requester_id": "E010", "product_id": "P-MN-27", "quantity": 3}
    assert actions.plan("request_purchase", "E010", base)["checks"][-1]["id"] == "P1"
    over = actions.plan("request_purchase", "E010", {**base, "department_id": "D120"})
    assert over["code"] == "NEEDS_REVIEW" and over["checks"][-1]["id"] == "P3"
    duplicate = actions.plan("request_purchase", "E013", {"requester_id": "E013", "product_id": "P-LT-PRO", "quantity": 1})
    assert duplicate["context"]["existing_request_id"] == "PR-2027-0002"
    assert actions.plan("request_purchase", "E012", base)["code"] == "FORBIDDEN"


def test_purchase_request_goes_to_the_named_department():
    done = actions.execute("request_purchase", "E010",
                           {"requester_id": "E010", "product_id": "P-KB-01", "quantity": 2, "department_id": "D120"})
    assert (done["result"]["department_id"], done["result"]["approver_id"], done["result"]["status"]) == \
        ("D120", "E003", "PENDING")
    assert not [row for row in constraints.check(only=["C05", "C06"]) if row["violations"]]


# --- 온톨로지를 쓰는 Skill ----------------------------------------------------

def test_stock_script_answers_with_the_metric():
    result = run_script("stock-check", "check_stock.py", "--product", "P-LT-STD", "--date", "2027-03-16")
    assert result["stocks"][0]["available_stock"] == 7 and result["stocks"][0]["warehouse_quantity"] == 10
    assert {rule["rule_id"] for rule in result["applied_rules"]} == {"R002", "R008"}


def test_assign_script_refuses_a_broken_asset():
    result = run_script("asset-assignment", "assign.py", "--asset-id", "A-MN-013", "--employee-id", "E015")
    assert result["error"]["code"] == "PRECONDITION_FAILED"


def test_plan_script_reports_shortage_and_duplicates():
    plan = run_script("purchase-request", "plan_purchase.py", "--requester-id", "E008", "--product-id", "P-MN-27",
                      "--needed", "10", actor="E008")
    assert (plan["purchase_quantity"], plan["outcome"], plan["approver_id"]) == (6, "proceed", "E001")
    enough = run_script("purchase-request", "plan_purchase.py", "--requester-id", "E008", "--product-id", "P-MN-27",
                        "--needed", "4", actor="E008")
    assert enough["outcome"] == "not_needed"
    duplicate = run_script("purchase-request", "plan_purchase.py", "--requester-id", "E013", "--product-id",
                           "P-LT-PRO", "--quantity", "1", actor="E013")
    assert duplicate["outcome"] == "block" and duplicate["existing_request_id"] == "PR-2027-0002"


def test_request_script_creates_a_pending_request():
    result = run_script("purchase-request", "request_purchase.py", "--requester-id", "E008", "--product-id",
                        "P-KB-01", "--quantity", "11", actor="E008")
    assert result["request"]["status"] == "PENDING" and result["approver_id"] == "E002"
    other = run_script("purchase-request", "request_purchase.py", "--requester-id", "E008", "--product-id",
                       "P-KB-01", "--quantity", "11", actor="E012")
    assert other["error"]["code"] == "FORBIDDEN"


# --- 읽기 전용 도구 -----------------------------------------------------------

def test_run_sql_reads_but_never_writes():
    rows = ontology_tools.run_sql("SELECT department_id FROM departments WHERE department_id NOT IN "
                                  "(SELECT department_id FROM budgets) ORDER BY 1")["rows"]
    assert [row["department_id"] for row in rows] == ["D100", "D200"]
    for statement in ("UPDATE assets SET status = 'NORMAL'", "DELETE FROM reservations", "DROP TABLE budgets",
                      "INSERT INTO audit_logs (action) VALUES ('x')"):
        assert ontology_tools.run_sql(statement)["error"]["code"] == "FORBIDDEN"
    assert store.get("Asset", "A-MN-013")["status"] == "BROKEN"


def test_run_sql_hides_personal_columns():
    assert ontology_tools.run_sql("SELECT name FROM employees")["error"]["code"] == "FORBIDDEN"
    assert ontology_tools.run_sql("SELECT * FROM employees")["error"]["code"] == "FORBIDDEN"
    assert ontology_tools.run_sql("SELECT employee_id, status FROM employees")["ok"]
    assert ontology_tools.run_sql("SELECT name FROM departments")["ok"]


def test_retrieve_returns_the_metric_sql_and_join_conditions():
    found = {item["id"]: item for item in ontology_tools.retrieve("가용재고")["results"]}
    assert "NOT EXISTS" in found["available_stock"]["sql"]
    link = next(item for item in ontology_tools.retrieve("직원 소속 부서")["results"] if item["id"] == "member_of")
    assert "employee_departments" in link["join"] and "end_date" in link["valid_when"]


# --- Skill의 온톨로지 참조 ----------------------------------------------------

def test_skill_references_resolve():
    from ontology import skill_refs

    rows = skill_refs.check()
    assert len(rows) == 9 and all(not row["problems"] for row in rows)
    assert skill_refs.used_by("available_stock") == ["asset-assignment", "purchase-request", "stock-check"]


def test_old_skills_have_no_references():
    from ontology import skill_refs

    rows = skill_refs.check(skill_refs.ROOT / "skills" / "business")
    assert all(row["problems"] == ["온톨로지 버전을 적지 않았다"] for row in rows)

"""v3.5 지식 후보 분석 도구 테스트. LLM을 호출하지 않는다."""

import copy

import pytest

from auto_ontology import counterexamples, impact, knowledge_extractor, registry, skill_analyzer, trace_analyzer, traces
from business_system import stock


@pytest.fixture(scope="module")
def records():
    return traces.load()


def test_available_stock_matches_reference_query():
    laptops = stock.available_stock("P-LT-STD")
    assert laptops["available_quantity"] == 5
    assert laptops["asset_ids"] == ["A-LT-001", "A-LT-002", "A-LT-003", "A-LT-007", "A-LT-008"]
    assert stock.available_stock("P-MN-27")["available_quantity"] == 4


def test_available_stock_depends_on_date():
    assert stock.available_stock("P-LT-STD", "2027-03-16")["available_quantity"] == 7


def test_quantity_product_uses_inventory():
    assert stock.available_stock("P-DK-01")["available_quantity"] == 5


def test_trace_archive_has_all_runs(records):
    assert len(records) == 105
    assert len({record["case_id"] for record in records}) == 21


def test_three_skills_count_stock_differently():
    row = skill_analyzer.compare_stock(["P-LT-STD"])[0]
    assert (row["재고 조회"], row["자산 배정"], row["구매 요청"], row["기준 질의"]) == (7, 8, 10, 5)
    assert "reservations" not in row["자산 배정_tables"]


def test_inventory_finds_shared_tables():
    shared = skill_analyzer.shared_items(skill_analyzer.build_inventory())
    assert set(shared["테이블"]["inventory"]) >= {"stock-check", "asset-assignment", "purchase-request"}
    assert shared["정책"] == {"R005": ["budget-check", "purchase-request"]}


def test_id_flow_links_candidates_to_assignment(records):
    flows = trace_analyzer.id_flow(records)
    assert flows[("자산", "find_assignable.py.candidates", "assign.py --asset-id")] > 0


def test_joins_cover_only_part_of_foreign_keys(records):
    relations = trace_analyzer.join_relations(records)
    assert all(entry["declared"] for entry in relations.values())
    assert relations[("reservations", "asset_id", "assets", "asset_id")]["scripts"] == {"check_stock.py"}
    assert relations[("purchase_requests", "approver_id", "employees", "employee_id")]["count"] == 0


def test_reservations_are_never_written(records):
    hidden = trace_analyzer.hidden_objects(records)
    assert "reservations" in hidden["read_only"]
    assert "available_quantity" in hidden["derived"]


def test_impact_ignores_larger_amounts():
    files = {hit["file"] for hit in impact.scan(impact.SCENARIOS["approval-limit"][1])}
    assert "skills/business/approver-selection/scripts/select_approver.py" in files
    assert "datasets/purchases/budgets.csv" not in files


def test_evidence_must_be_verbatim():
    source = "- 가용재고(`available_quantity`): 창고 수량에서 예약 수량을 뺀 수량"
    assert knowledge_extractor.evidence_found("창고 수량에서  예약 수량을 뺀 수량", source)
    assert not knowledge_extractor.evidence_found("창고 수량에서 고장 수량을 뺀 수량", source)


def test_counterexamples():
    found = {claim["id"]: counterexamples.check(claim) for claim in counterexamples.CLAIMS}
    assert [row["employee_id"] for row in found["C01"]] == ["E010"]
    assert len(found["C03"]) == 7
    assert found["C09"][0]["request_id"] == "PR-2027-0002"
    assert found["C04"] == []


def test_registry_is_valid_and_nothing_is_approved():
    candidates = registry.load()
    assert registry.validate(candidates) == []
    assert all(candidate["status"] != "approved" for candidate in candidates)


def test_registry_rejects_approval_without_approver():
    candidates = copy.deepcopy(registry.load())
    candidates[0]["status"] = "approved"
    assert any("승인자가 없다" in problem for problem in registry.validate(candidates))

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


# --- v3.6: 데이터에서 찾은 후보, 통합, 계산식 검증 ------------------------------

from auto_ontology import certification, integrate, schema_analyzer, semantic_compiler  # noqa: E402
from business_system import db  # noqa: E402


@pytest.fixture
def analyzed():
    conn = db.connect()
    schema = schema_analyzer.collect(conn)
    yield conn, schema, schema_analyzer.profile(conn, schema)
    conn.close()


def test_schema_collects_tables_and_keys(analyzed):
    _, schema, _ = analyzed
    assert len(schema["tables"]) == 12 and schema["views"] == []
    assert sum(len(info["foreign_keys"]) for info in schema["tables"].values()) == 17
    assert schema["tables"]["employee_departments"]["primary_key"] == ["employee_id", "department_id", "start_date"]


def test_profile_finds_unused_allowed_values(analyzed):
    _, _, profiles = analyzed
    assert profiles["assets"]["status"]["unused"] == ["DISPOSED"]
    assert profiles["reservations"]["status"]["unused"] == ["CANCELLED", "COMPLETED"]
    assert profiles["employees"]["email"]["min"] is None


def test_value_inclusion_finds_undeclared_manager_reference(analyzed):
    conn, schema, _ = analyzed
    result = schema_analyzer.reference_candidates(conn, schema)
    undeclared = {(f["table"], f["column"], f["target"]) for f in result["found"] if not f["declared"]}
    assert ("departments", "manager_id", "employees") in undeclared
    assert result["not_found"] == [] and len(undeclared) == 4


def test_only_membership_table_is_keyed_by_foreign_keys(analyzed):
    _, schema, _ = analyzed
    keyed = [row["table"] for row in schema_analyzer.junction_candidates(schema) if row["key_from_foreign"]]
    assert keyed == ["employee_departments"]


def test_sql_history_has_no_stock_formula(records):
    history = schema_analyzer.sql_history(records)
    assert history["templates"] == 30
    assert set(history["aggregates"]) == {"MAX(assignment_id)", "MAX(request_id)"}


def test_probe_reads_column_descriptions():
    results = {"assets": {"columns": [{"name": "assigned_to", "description": "비어 있으면 창고 보관"}]}}
    passed = semantic_compiler.probe(results)
    assert passed["P1"] and not passed["P3"]


def test_status_means_different_things(analyzed):
    _, schema, profiles = analyzed
    status = next(row for row in integrate.homonyms(schema, profiles) if row["column"] == "status")
    assert len(status["tables"]) == 4 and not status["same_meaning"]


def test_multiplicity_shows_concurrent_and_missing_membership(analyzed):
    conn, _, _ = analyzed
    rows = {row["relation"]: row for row in integrate.multiplicity(conn)}
    assert rows["직원 → 현재 소속 부서"]["many"] == 1 and rows["직원 → 현재 소속 부서"]["none"] == 2
    assert rows["장비 → 진행 중인 예약"]["max"] == 1


def test_integrated_candidates_are_valid(analyzed):
    _, schema, _ = analyzed
    items = integrate.load_integrated()
    assert integrate.validate_integrated(items, schema, {c["id"] for c in registry.load()}) == []


def test_metric_lineage_matches_sql_and_implementation(analyzed):
    conn, _, _ = analyzed
    result = certification.check_lineage(conn, certification.load_metric())
    assert result["match"] and result["implementation_matches"]


def test_metric_passes_every_scenario():
    rows = certification.run_scenarios(certification.load_metric())
    assert len(rows) == 9 and all(row["passed"] for row in rows)
    duplicate = next(row for row in rows if row["id"] == "S1")
    assert duplicate["formulas"]["재고 조회"] == 6 and len(duplicate["metric"]) == 5


def test_skill_formulas_match_the_scripts():
    row = skill_analyzer.compare_stock(["P-LT-STD"])[0]
    conn = db.connect()
    formulas = certification.skill_formulas(conn, "P-LT-STD")
    conn.close()
    assert formulas == {"재고 조회": row["재고 조회"], "자산 배정": row["자산 배정"], "구매 요청": row["구매 요청"]}


def test_same_count_different_assets(analyzed):
    conn, _, _ = analyzed
    sets = list(certification.id_sets(conn, certification.load_metric(), "P-MN-27").values())
    assert len(sets[0]) == len(sets[1]) == 5 and sets[0] != sets[1]
    assert sets[2] == ["A-MN-009", "A-MN-010", "A-MN-011", "A-MN-014"]


def test_replay_matches_recorded_answers(analyzed):
    conn, _, _ = analyzed
    assert all(row["passed"] for row in certification.replays(conn, certification.load_metric()))


def test_certification_is_tied_to_the_sql():
    metric = certification.load_metric()
    assert certification.certification_status(metric) == "인증 전"
    metric["certification"] = certification.certify(metric, "E006 (가상 인물)", "재고 조회")
    assert certification.certification_status(metric) == "유효"
    metric["sql"] = metric["sql"].replace("a.status = 'NORMAL'", "a.status <> 'BROKEN'")
    assert certification.certification_status(metric) == "무효: 인증 이후 SQL이 바뀜"

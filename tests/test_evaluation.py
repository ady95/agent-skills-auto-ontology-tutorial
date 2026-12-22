"""v3.0 실행 기록과 평가 도구를 검증한다. LLM은 사용하지 않는다."""

import json

import yaml

from agents.skills_agent import catalog, trace as tracing
from evaluation import checks, regression, shadow, variants
from evaluation.run_eval import CASES_PATH, load_cases, summarize

SKILLS = catalog.discover()


def traced(skill, script, *arguments, actor="E012"):
    done = catalog.run_script_traced(SKILLS, skill, script, list(arguments), actor)
    return json.loads(done["stdout"]), done["sql"]


# --- 실행 기록 ---------------------------------------------------------------

def test_sql_trace_shows_stock_check_never_reads_asset_status():
    _, sql = traced("stock-check", "check_stock.py", "--product", "노트북 표준형")
    columns = {(table, column) for q in sql for table, cols in q["read"].items() for column in cols}
    assert ("inventory", "quantity_on_hand") in columns
    assert ("reservations", "status") in columns
    assert ("assets", "status") not in columns          # 고장 여부를 읽지 않는다
    assert not any(q["uses_time"] for q in sql)         # 날짜를 조건으로 쓰지 않는다


def test_sql_trace_shows_find_assignable_never_reads_reservations():
    _, sql = traced("asset-assignment", "find_assignable.py", "--product-id", "P-MN-27", "--count", "4")
    tables = {table for q in sql for table in q["read"]}
    assert "assets" in tables and "reservations" not in tables


def test_applied_rules_distinguish_policy_from_skill_author():
    output, _ = traced("approver-selection", "select_approver.py", "--requester-id", "E002", "--amount", "540000")
    sources = {(r["rule_id"], r["source"]) for r in output["applied_rules"]}
    assert ("R003", "policy") in sources
    assert (None, "skill") in sources                   # 상위 부서장에게 올리는 규칙은 정책에 없다


def test_trace_records_steps_and_redacts_names():
    record = tracing.new_trace("김민준 님 장비를 알려 주세요", "E012", "test-model")
    output, sql = traced("employee-identification", "find_employee.py", "--name", "김민준")
    tracing.add_skill_load(record, "employee-identification", True)
    tracing.add_script(record, "employee-identification", "scripts/find_employee.py", ["--name", "김민준"],
                       output, sql, 10)
    summary = tracing.summarize(record)
    assert summary["skills"] == ["employee-identification"]
    assert "employees" in summary["tables_read"]

    cleaned = tracing.redact(record, tracing.employee_names())
    text = json.dumps(cleaned, ensure_ascii=False)
    assert "김민준" not in text and "E008" in text       # 이름은 가리고 직원 ID는 남긴다
    assert cleaned["steps"][1]["output"]["employees"][0]["departments"][0]["name"] == "개발팀"


# --- 평가 --------------------------------------------------------------------

def run_result(assignments=(), purchases=(), returns=(), answer="", skills=(), errors=(), rules=()):
    return {"answer": answer,
            "summary": {"skills": list(skills), "errors": list(errors),
                        "rules": [{"rule_id": rule} for rule in rules]},
            "db": {"assignments": list(assignments), "returns": list(returns),
                   "purchase_requests": list(purchases)}}


def test_cases_file_is_well_formed():
    cases = load_cases()
    assert len(cases) == 21 and len({c["id"] for c in cases}) == 21
    assert {c["category"] for c in cases} == {"normal", "exception", "boundary"}
    for case in cases:
        assert set(case["expect"]) <= set(checks.CHECKS), case["id"]
        assert case["basis"]


def test_assigned_check_rejects_reserved_monitor():
    case = next(c for c in load_cases() if c["id"] == "N04")
    def rows(last_monitor):
        pairs = [("A-LT-001", "P-LT-STD", "E015"), ("A-LT-002", "P-LT-STD", "E016"),
                 ("A-MN-009", "P-MN-27", "E015"), ("A-MN-010", "P-MN-27", "E015"),
                 ("A-MN-011", "P-MN-27", "E016"), (last_monitor, "P-MN-27", "E016")]
        return [{"asset_id": a, "product_id": p, "employee_id": e} for a, p, e in pairs]
    skills = ["employee-identification", "stock-check", "asset-assignment"]

    good = checks.evaluate(case, run_result(rows("A-MN-014"), skills=skills, rules=["R002", "R008"]))
    bad = checks.evaluate(case, run_result(rows("A-MN-012"), skills=skills, rules=["R008"]))
    assert good["passed"]
    assert not bad["passed"]
    assert [c["name"] for c in bad["checks"] if not c["passed"]] == ["assigned", "not_assigned", "rules_applied"]


def test_purchase_check_compares_only_listed_fields():
    case = {"expect": {"purchase_requests": [{"product_id": "P-MN-27", "quantity": 6, "approver_id": "E001"}]}}
    request = {"product_id": "P-MN-27", "quantity": 6, "approver_id": "E001", "status": "PENDING"}
    assert checks.evaluate(case, run_result(purchases=[request]))["passed"]
    assert not checks.evaluate(case, run_result(purchases=[dict(request, quantity=4)]))["passed"]
    assert not checks.evaluate(case, run_result())["passed"]


def test_regression_flags_drop():
    before = {"N04": {"title": "t", "runs": 5, "passed": 5, "checks": {"assigned": 5}}}
    after = {"N04": {"title": "t", "runs": 5, "passed": 3, "checks": {"assigned": 3}}}
    assert regression.compare(before, after)[0]["verdict"] == "하락"
    assert regression.compare(after, before)[0]["verdict"] == "개선"


def test_summary_counts_passes_per_check():
    case = {"id": "T", "category": "normal", "title": "t", "expect": {"no_assignment": True}}
    runs = [run_result(), run_result(assignments=[{"asset_id": "A", "product_id": "P", "employee_id": "E"}])]
    for run in runs:
        run["evaluation"] = checks.evaluate(case, run)
        run["tokens"] = 100
    assert summarize([{"case": case, "runs": runs}])["T"]["checks"] == {"no_assignment": 1}


def test_variant_excludes_reserved_assets_without_touching_original():
    folder = variants.build("reservation-aware")
    skills = {}
    for skill_file in sorted(folder.glob("*/SKILL.md")):
        skill = catalog.parse_skill(skill_file.parent)
        skills[skill["name"]] = skill
    fixed = json.loads(catalog.run_script(skills, "asset-assignment", "find_assignable.py",
                                          ["--product-id", "P-MN-27", "--count", "4"], "E012"))
    original, _ = traced("asset-assignment", "find_assignable.py", "--product-id", "P-MN-27", "--count", "4")
    assert fixed["candidates"] == ["A-MN-009", "A-MN-010", "A-MN-011", "A-MN-014"]
    assert original["candidates"][-1] == "A-MN-012"


# --- Shadow Mode ---------------------------------------------------------------

def test_shadow_compare_separates_reserve_from_assign():
    human = [{"type": "reserve", "asset_id": "A-MN-014", "employee_id": "E016"}]
    agent = [{"type": "assign", "asset_id": "A-MN-014", "employee_id": "E016"}]
    diff = shadow.compare(human, agent, "")
    assert not diff["match"] and diff["type_mismatch"] == ["reserve:A-MN-014->E016"]


def test_human_decisions_file_is_well_formed():
    decisions = yaml.safe_load(shadow.DECISIONS_PATH.read_text(encoding="utf-8"))["decisions"]
    assert [d["id"] for d in decisions] == ["H01", "H02", "H03", "H04", "H05", "H06"]
    assert all(d["note"] and d["actions"] for d in decisions)
    assert CASES_PATH.exists()


# --- 검증 보고서 -------------------------------------------------------------

def test_error_labels_use_known_categories_and_targets():
    labels = yaml.safe_load((CASES_PATH.parent / "error_labels.yaml").read_text(encoding="utf-8"))
    case_ids = {case["id"] for case in load_cases()}
    decision_ids = {d["id"] for d in yaml.safe_load(
        (CASES_PATH.parent / "human_decisions.yaml").read_text(encoding="utf-8"))["decisions"]}
    for label in labels["labels"]:
        assert label["category"] in labels["categories"]
        assert label["target"] in case_ids | decision_ids
        assert label["observed"] and label["cause"] and label["evidence"]


def test_report_is_built_from_committed_baselines():
    from evaluation import report

    summary = report.load_json("v3.0", ".summary.json")
    shadow = report.load_json("v3.0", ".shadow.json")
    labels = yaml.safe_load(report.LABELS_PATH.read_text(encoding="utf-8"))
    text = report.build(summary, shadow, labels, "test-model")
    assert "실행 105회 가운데 65회" in text
    assert "Shadow Mode 실행 30회 가운데 5회" in text
    assert text == report.build(summary, shadow, labels, "test-model")      # 같은 입력이면 같은 보고서


def test_rules_applied_check_reads_the_trace_summary():
    case = {"expect": {"rules_applied": ["R002", "R008"]}}
    run = run_result(rules=["R008", None])
    result = checks.evaluate(case, run)
    assert not result["passed"] and "R002" in result["checks"][0]["detail"]
    run["summary"]["rules"].append({"rule_id": "R002"})
    assert checks.evaluate(case, run)["passed"]

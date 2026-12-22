"""비교 실험의 장치 (v6.0). LLM 없이 실행한다.

실험의 결과가 아니라 실험의 전제를 검사한다. 두 스키마의 데이터가 같은가, 조건끼리 섞이지 않는가,
인수 사례의 정답이 변경 메모와 맞는가, 유지보수 에이전트가 허락된 곳만 고치는가.
"""

import pytest
import yaml

from business_system import db, stock
from evaluation import checks
from experiments.change_cost import implementations, maintain, run as change_run
from experiments.knowledge_sources import agent, knowledge, legacy


# --- 실험 A --------------------------------------------------------------------

def test_legacy_copy_has_the_same_rows():
    source, copy = db.connect(), legacy.connect()
    for table, renamed in legacy.TABLES.items():
        count = "SELECT COUNT(*) FROM {}"
        assert source.execute(count.format(table)).fetchone()[0] == copy.execute(count.format(renamed)).fetchone()[0]


@pytest.mark.parametrize("date", ["2027-03-02", "2027-03-15", "2027-03-16"])
def test_translated_metric_gives_the_same_answer(date):
    start, end = stock._period(date)
    params = {"product_id": "P-LT-STD", "requested_start": start, "requested_end": end}
    rows = legacy.connect().execute(legacy.translate(stock.AVAILABLE_SQL), params).fetchall()
    assert [row[0] for row in rows] == stock.available_stock("P-LT-STD", date)["asset_ids"]


def test_legacy_knowledge_does_not_leak_the_original_names():
    originals = set(legacy.TABLES) | {"quantity_on_hand", "spent_amount", "assigned_to"}
    for condition in ("A1", "A3"):
        text = knowledge.build(condition, "legacy")
        assert not [name for name in originals if name in text]
    assert "'BROKEN'" not in knowledge.build("A5", "legacy")


def test_conditions_differ_only_by_knowledge():
    base = knowledge.build("A1", "clean")
    for condition in knowledge.CONDITIONS:
        assert knowledge.build(condition, "clean").startswith(base)
    assert knowledge.build("A2", "clean") == base         # A2는 글이 아니라 함수를 더 받는다
    assert "K05" in knowledge.build("A4", "clean") and "K05" not in knowledge.build("A3", "clean")


@pytest.mark.parametrize("schema, sql", [("clean", "SELECT email FROM employees"), ("legacy", "SELECT EML FROM TB_EMP_M"),
                                         ("clean", "DELETE FROM assets"), ("clean", "SELECT * FROM audit_logs")])
def test_experiment_sql_is_read_only_and_hides_personal_columns(schema, sql):
    assert agent.run_sql(sql, schema)["ok"] is False


# --- 실험 B --------------------------------------------------------------------

def test_acceptance_cases_match_the_memo():
    """정답표를 변경 메모의 규칙으로 다시 계산해 본다."""
    for case in change_run.cases("policy")["acceptance"]:
        for want in case["expect"].get("purchase_requests", []):
            prices = {"1": 999999, "2": 1000000, "3": 2999999, "4": 3000000, "5": 2000000}
            total = prices[want["product_id"][-1]] * want["quantity"]
            standard = want["product_id"].startswith("P-SD") and not want["product_id"].endswith("5")
            limit = 3000000 if standard else 1000000
            expected = "E002" if total < limit and case["actor"] != "E002" else "E001"
            assert want["approver_id"] == expected, case["id"]


def test_trace_checks_are_removed_from_both_experiments():
    for change in change_run.CHANGES:
        for rows in change_run.cases(change).values():
            assert all(checks.KIND[name] != "trace" for case in rows for name in case["expect"])


def test_maintainer_can_only_edit_its_own_implementation(tmp_path):
    folder = tmp_path / "copy"
    implementations.create(folder)
    space = maintain.Workspace(folder, implementations.IMPLEMENTATIONS["skills-only"])
    assert space.write_file("policies/rules.yaml", "x")["ok"] is False
    assert space.write_file("../outside.txt", "x")["ok"] is False
    assert space.read_file("experiments/change_cost/changes/policy.yaml")["ok"] is False   # 정답은 보이지 않는다
    assert space.write_file("skills/business/new-skill/SKILL.md", "x\n")["ok"] is True
    changed = implementations.changed_files(folder, "skills-only")
    assert [(row["file"], row["new"]) for row in changed] == [("skills/business/new-skill/SKILL.md", True)]


def test_baseline_summaries_have_counts():
    for name in ("v6.0-knowledge-sources.json", "v6.0-change-cost.json", "v6.0-change-cost-clock.json", "v6.0-three-ways.json"):
        path = change_run.PROJECT_DIR / "evaluation" / "baselines" / name
        assert yaml.safe_load(path.read_text(encoding="utf-8"))

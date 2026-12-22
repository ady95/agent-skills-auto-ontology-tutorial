"""새 Skill의 분석, 계보, 인증 기록 (v5.0). LLM 없이 실행한다."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from auto_ontology import pipeline, skill_intake
from business_system import api, db
from ontology import actions, certify, lineage, registry, skill_refs, store

PROJECT_DIR = Path(__file__).resolve().parent.parent
INCOMING = PROJECT_DIR / "skills" / "incoming" / "offboarding-recovery"        # 들어온 그대로 (0.1)
PROMOTED = PROJECT_DIR / "skills" / "ontology-based" / "offboarding-recovery"  # 고친 것 (0.2)


def run_script(skill_dir: Path, script: str, *arguments: str, actor: str = "E012", now: str | None = None) -> dict:
    env = dict(os.environ, BUSINESS_ACTOR_ID=actor, PYTHONIOENCODING="utf-8")
    if now:
        env["BUSINESS_NOW"] = now
    done = subprocess.run([sys.executable, str(skill_dir / "scripts" / script), *arguments],
                          cwd=PROJECT_DIR, env=env, capture_output=True, text=True, encoding="utf-8")
    return json.loads(done.stdout)


# --- 새 Skill 찾기와 비교 ------------------------------------------------------

def test_scan_reports_the_incoming_skill():
    result = skill_intake.scan()
    assert result["new"] == ["skills/incoming/offboarding-recovery"]
    assert result["changed"] == {} and result["removed"] == []
    assert result["no_ontology"] == ["skills/incoming/offboarding-recovery"]


def test_compare_finds_what_the_skill_wrote_again():
    result = skill_intake.compare(INCOMING)
    assert result["unmapped"] == [] and result["columns_read"] == 15
    assert result["mapped"]["assets.assigned_to"] == "held_by"
    assert {(item["value"], item["state_types"][0]) for item in result["state_literals"]} == {
        ("LEAVING", "EmploymentStatus"), ("LEFT", "EmploymentStatus"), ("PENDING", "RequestStatus")}
    assert [call["bypasses_action"] for call in result["calls"]] == ["return_asset"]
    assert result["constants"] == [{"file": "list_targets.py", "name": "RECOVERY_LEAD_DAYS", "value": 7}]


def test_revised_skill_no_longer_bypasses_the_action():
    result = skill_intake.compare(PROMOTED)
    assert [call for call in result["calls"] if call.get("bypasses_action")] == []
    assert result["declares_ontology"] == f"purchase-asset@{store.ontology().version}"
    assert not [row for row in skill_refs.check() if row["skill"] == "offboarding-recovery" and row["problems"]]


def test_llm_statements_are_kept_only_with_evidence_and_known_ids(monkeypatch):
    answer = {"statements": [
        {"summary": "맞는 인용", "quote": "퇴사일 7일 전부터 회수할 수 있다.", "verdict": "새 지식",
         "related": ["return_asset", "Recovery"], "question": ""},
        {"summary": "지어낸 인용", "quote": "퇴사일 30일 전부터 회수한다.", "verdict": "새 지식", "related": []},
        {"summary": "틀린 판정", "quote": "회수는 총무팀 담당자만 할 수 있다.", "verdict": "확실함", "related": []}]}
    monkeypatch.setattr(skill_intake, "ask", lambda *args: (answer, 100))
    result = skill_intake.extract_once(None, "test", INCOMING)
    assert [item["summary"] for item in result["statements"]] == ["맞는 인용"]
    assert result["statements"][0]["related"] == ["return_asset"]
    assert result["dropped"] == {"없는 ID를 가리킴": 1, "인용문이 원문에 없음": 1, "verdict 값이 틀림": 1}


# --- 들어온 Skill과 고친 Skill의 차이 -------------------------------------------

def test_incoming_skill_recovers_before_the_date_it_states():
    """0.1의 지침은 퇴사일 7일 전부터라고 하지만 recover.py는 날짜를 보지 않는다."""
    assert run_script(INCOMING, "list_targets.py")["targets"][0]["recoverable"] is False
    assert run_script(INCOMING, "recover.py", "--asset-id", "A-MN-007")["ok"] is True


def test_revised_skill_refuses_until_the_date():
    early = run_script(PROMOTED, "recover.py", "--asset-id", "A-MN-007")
    assert early["error"]["code"] == "NOT_YET" and "2027-03-24" in early["error"]["message"]
    assert run_script(PROMOTED, "recover.py", "--asset-id", "A-MN-001")["error"]["code"] == "NOT_A_TARGET"
    on_time = run_script(PROMOTED, "recover.py", "--asset-id", "A-MN-007", now="2027-03-25T09:00:00")
    assert on_time["recovered"]["returned_at"] == "2027-03-25T09:00:00"
    assert run_script(PROMOTED, "recover.py", "--asset-id", "A-LP-008", actor="E008",
                      now="2027-03-25T09:00:00")["error"]["code"] == "FORBIDDEN"


def test_returned_asset_is_not_always_available():
    """제안서가 '어긋남'으로 올린 문장의 확인. 회수한 장비가 고장이면 가용재고에 들지 않는다."""
    conn = db.connect()
    conn.execute("UPDATE assets SET status = 'BROKEN' WHERE asset_id = 'A-MN-007'")
    conn.commit()
    conn.close()
    api.return_asset("E012", "A-MN-007")
    api.return_asset("E012", "A-LP-008")
    assert "A-MN-007" not in store.metric("available_stock", product_id="P-MN-27")["ids"]
    assert "A-LP-008" in store.metric("available_stock", product_id="P-LT-PRO")["ids"]


# --- 계보 ----------------------------------------------------------------------

@pytest.fixture(scope="module")
def graph():
    return lineage.action_dependencies(), lineage.script_calls()


def test_actions_reach_definitions_the_skills_did_not_declare(graph):
    row = lineage.users("approver_level", *graph)
    assert row["actions"] == ["request_purchase"]
    assert row["declared_skills"] == ["approver-selection"]
    assert row["undeclared"] == ["purchase-request"]


def test_metric_lineage_runs_from_columns_to_cases(graph):
    assert "reservations.end_at" in lineage.source_columns("available_stock")
    row = lineage.users("available_stock", *graph)
    assert set(row["actions"]) == {"assign_asset", "reserve_asset"}
    assert "asset-assignment/assign.py" in row["via_action"]
    cases = lineage.reached_cases([*row["direct"], *row["via_action"]])
    assert {"N01", "N03", "X08", "B01"} <= set(cases) and "N05" not in cases


# --- 인증 기록 ------------------------------------------------------------------

def test_certification_lapses_when_the_definition_or_the_date_moves(tmp_path, monkeypatch):
    path = tmp_path / "cert.yaml"
    assert certify.status()["valid"] == 0          # 저장소의 기록은 비어 있다
    certify.certify("available_stock", "연습", "개별 장비", "2027-06-30", ["예약 구조가 바뀔 때"], path)
    monkeypatch.setenv("ONTOLOGY_RELEASE", "1.0")
    store.ontology.cache_clear()
    certify.certify("assign_asset", "연습", "총무팀", "2027-06-30", [], path)
    monkeypatch.delenv("ONTOLOGY_RELEASE")
    store.ontology.cache_clear()
    states = {record["id"]: record["state"] for record in certify.status(path)["records"]}
    assert states == {"available_stock": "유효", "assign_asset": "정의가 바뀜"}
    monkeypatch.setenv("BUSINESS_NOW", "2027-07-01T09:00:00")
    assert certify.state(certify.load(path)[0]) == "기한 지남"
    with pytest.raises(ValueError):
        certify.certify("available_stock", "", "범위", "2027-12-31", [], path)


# --- 점검 ----------------------------------------------------------------------

def test_gate_holds_a_proposal_that_contradicts_the_evaluation_cases():
    gate = pipeline.proposal_gate(registry.load_proposal("CP-0002"), registry.load()["active"])
    assert gate["stage"] == "대기"
    assert any("N03, N04, X08" in item for item in gate["todo"])
    assert pipeline.proposal_gate(registry.load_proposal("CP-0001"), registry.load()["active"])["stage"] == "배포됨"
    assert pipeline.proposal_gate(registry.load_proposal("CP-0003"), registry.load()["active"])["stage"] == "초안"


def test_k06_candidate_only_changes_assignments_to_new_hires():
    proposal = registry.load_proposal("CP-0002")
    report = __import__("ontology.regression", fromlist=["compare"]).compare(
        "1.1", "1.2-k06", proposal["expected_changes"])
    assert report["unexpected"] == [] and len(report["changed"]) == 13
    assert sorted(item["id"] for item in report["cases"]) == ["case/N03", "case/N04", "case/X08"]
    assert actions.plan("assign_asset", "E012", {"asset_id": "A-LT-001", "employee_id": "E015"})["allowed"]

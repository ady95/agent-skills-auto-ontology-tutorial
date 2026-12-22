"""온톨로지를 쓰는 Skill 스크립트의 공통 도우미 (v4.0).

행위의 확인 결과에서 적용된 규칙을 꺼내 실행 기록(applied_rules)에 남긴다.
"""

from business_system.script_support import note_rule
from policies import engine


def _summary(rule_id: str) -> str:
    rules = engine.load()
    for catalog in ("policy_catalog", "practice_catalog"):
        if rule_id in rules[catalog]:
            return rules[catalog][rule_id]["summary"]
    for table in rules["tables"].values():
        for rule in table["rules"]:
            if rule["id"] == rule_id:
                return rule["summary"]
    return rule_id


def note(rule_id: str, effect: str = "") -> None:
    """정책(R로 시작)은 정책 번호로, 그 밖의 규칙은 번호 없이 남긴다. v3.0의 기록 형식과 같다."""
    if rule_id.startswith("R"):
        note_rule(rule_id.split("-")[0], _summary(rule_id), effect)
    else:
        note_rule(None, f"[{rule_id}] {_summary(rule_id)}", effect)


def note_checks(plan: dict) -> None:
    """행위의 전제 조건을 확인한 결과를 규칙별로 남긴다."""
    for check in plan["checks"]:
        effect = ("통과: " if check["passed"] else "걸림: ") + check["basis"]
        rules = check["rules"]
        if check["check"] == "approver_resolved" and plan["context"].get("approver_rule"):
            rules = [plan["context"]["approver_rule"]]
        for rule_id in rules:
            note(rule_id, effect)


def note_stock(result: dict) -> None:
    for rule_id in ("R002", "R008"):
        note(rule_id, f"{result['as_of']} 기준 가용재고 {result['value']}{result['unit']}")

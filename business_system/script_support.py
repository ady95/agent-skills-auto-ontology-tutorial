"""Skill 스크립트가 공통으로 쓰는 실행 도우미.

스크립트는 결과를 JSON으로 표준 출력에 쓴다. 업무 API가 요청을 거절하면
오류를 던지지 않고 {"ok": false, "error": ...} 형태로 출력한다.
실행자는 인자가 아니라 환경 변수 BUSINESS_ACTOR_ID에서 읽는다.
"""

import json
import os
import sys

from business_system.api import BusinessError


def actor_id() -> str:
    actor = os.getenv("BUSINESS_ACTOR_ID")
    if not actor:
        raise BusinessError("NO_ACTOR", "실행자가 지정되지 않았습니다. BUSINESS_ACTOR_ID를 설정하세요.")
    return actor


_applied_rules: list[dict] = []


def note_rule(rule_id: str | None, summary: str, effect: str = "") -> None:
    """이 실행에서 적용한 업무 규칙을 적어 둔다. 결과의 applied_rules로 출력된다. (v3.0)

    rule_id   정책 번호(R001~R008). 정책 문서에 없는 규칙이면 None.
    summary   규칙을 한 문장으로.
    effect    이 규칙 때문에 결과가 어떻게 달라졌는지.
    """
    _applied_rules.append({
        "rule_id": rule_id,
        "source": "policy" if rule_id else "skill",
        "summary": summary,
        "effect": effect,
    })


def run(main) -> None:
    """main()이 돌려준 dict를 JSON으로 출력한다."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        output = {"ok": True, **main()}
    except BusinessError as error:
        output = {"ok": False, "error": {"code": error.code, "message": error.message}}
    if _applied_rules:
        output["applied_rules"] = _applied_rules
    print(json.dumps(output, ensure_ascii=False, indent=2))

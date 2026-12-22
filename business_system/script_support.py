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


def run(main) -> None:
    """main()이 돌려준 dict를 JSON으로 출력한다."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        output = {"ok": True, **main()}
    except BusinessError as error:
        output = {"ok": False, "error": {"code": error.code, "message": error.message}}
    print(json.dumps(output, ensure_ascii=False, indent=2))

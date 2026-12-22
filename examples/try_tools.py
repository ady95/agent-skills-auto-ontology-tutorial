"""업무 도구를 LLM 없이 직접 호출해 본다.

사용:
    python -m business_system.init_db
    python examples/try_tools.py
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from business_system.tools import TOOL_SCHEMAS, call_tool

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

DEVELOPER = "E008"    # 개발팀 김민준
ASSET_ADMIN = "E012"  # 총무팀 오수아


def show(title: str, name: str, arguments: dict, actor_id: str) -> None:
    result = json.loads(call_tool(name, arguments, actor_id=actor_id))
    print(f"[{title}] {name}({json.dumps(arguments, ensure_ascii=False)}) 실행자={actor_id}")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print()


print(f"도구 {len(TOOL_SCHEMAS)}개: {', '.join(s['function']['name'] for s in TOOL_SCHEMAS)}\n")

show("재고 조회", "get_inventory", {"product_id": "P-LT-STD"}, DEVELOPER)
show("권한 없는 배정", "assign_asset", {"asset_id": "A-LT-001", "employee_id": "E015"}, DEVELOPER)
show("담당자의 배정", "assign_asset", {"asset_id": "A-LT-001", "employee_id": "E015"}, ASSET_ADMIN)
show("배정 후 재고", "get_inventory", {"product_id": "P-LT-STD"}, DEVELOPER)
show("반납", "return_asset", {"asset_id": "A-LT-001"}, ASSET_ADMIN)

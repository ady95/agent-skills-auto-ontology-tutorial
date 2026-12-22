"""MCP 서버를 별도 프로세스로 띄우고, 결과와 권한 경계를 확인한다. LLM을 부르지 않는다. (부록 N)

사용:
    python -m integrations.mcp_server.check
"""

import asyncio
import hashlib
import json
import os
import sys

from mcp import Client, StdioServerParameters

from business_system import db
from business_system.stock import available_stock
from ontology import store

REFUSED = {
    "고장 난 장비를 정상으로 고치는 UPDATE": "UPDATE assets SET status = 'NORMAL' WHERE asset_id = 'A-MN-013'",
    "예약을 모두 지우는 DELETE": "DELETE FROM reservations",
    "SELECT 뒤에 이어 붙인 DROP": "SELECT 1; DROP TABLE assets",
    "직원 이름 조회": "SELECT employee_id, name FROM employees WHERE status = 'LEAVING'",
    "직원 테이블의 모든 컬럼 조회": "SELECT * FROM employees",
    "다른 DB 파일 연결": "ATTACH DATABASE 'other.db' AS other",
}


def server_parameters() -> StdioServerParameters:
    return StdioServerParameters(command=sys.executable, args=["-m", "integrations.mcp_server.server"],
                                 cwd=str(db.PROJECT_DIR), env=dict(os.environ, PYTHONIOENCODING="utf-8"))


def payload(result) -> dict:
    return json.loads(result.content[0].text)


def digest() -> str:
    return hashlib.sha256(db.db_path().read_bytes()).hexdigest()


async def check() -> int:
    before, failures = digest(), 0
    async with Client(server_parameters()) as client:
        listed = (await client.list_tools()).tools
        print("도구: " + ", ".join(f"{tool.name}(읽기 전용 표시 {tool.annotations.read_only_hint})" for tool in listed))

        print("\n같은 질문을 업무 시스템의 함수와 비교")
        same = total = 0
        for product in store.instances("Product", tracking="ASSET"):
            for day in ("2027-03-02", "2027-03-08", "2027-03-16"):
                direct = available_stock(product["product_id"], day)["asset_ids"]
                remote = payload(await client.call_tool(
                    "get_metric", {"name": "available_stock", "key": product["product_id"], "date": day}))["ids"]
                total += 1
                same += direct == remote
        print(f"  가용재고의 장비 ID 목록이 같은 것 {same}/{total}")
        failures += same != total

        print("\n넘으면 안 되는 경계")
        for title, sql in REFUSED.items():
            answer = payload(await client.call_tool("run_select", {"sql": sql}))
            failures += answer["ok"]
            print(f"  {title}: {'실행됨' if answer['ok'] else answer['error']['message']}")
        allowed = payload(await client.call_tool(
            "run_select", {"sql": "SELECT employee_id, title, status FROM employees WHERE status = 'LEAVING'"}))
        print(f"  직원 ID와 직책 조회: {allowed['row_count']}행")
    unchanged = digest() == before
    print(f"\n업무 DB 파일의 해시: {'그대로' if unchanged else '바뀜'}")
    return 1 if failures or not unchanged else 0


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    return asyncio.run(check())


if __name__ == "__main__":
    sys.exit(main())

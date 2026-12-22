"""온톨로지 조회를 읽기 전용 MCP 서버로 연다. (부록 N)

도구 네 개는 모두 읽기만 한다. 장비 배정이나 구매 요청 같은 업무 API는 일부러 넣지 않았다.

사용:
    python -m integrations.mcp_server.server        # 표준 입출력(stdio)으로 통신한다
"""

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from agents.ontology_agent import tools
from business_system import db
from ontology import store

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False)

server = MCPServer(
    "ontocorp-ontology",
    instructions=(
        "온토상사(가상 기업)의 구매·자산 관리 온톨로지를 조회한다. 먼저 search_definitions로 용어의 뜻을 찾고, "
        "정의된 지표가 있으면 get_metric을 쓴다. 지표로 답할 수 없을 때만 run_select를 쓴다. "
        "데이터를 바꾸는 도구는 없다. 배정이나 구매 요청은 업무 담당 에이전트에게 넘긴다."),
)


@server.tool(annotations=READ_ONLY)
def search_definitions(query: str) -> dict:
    """업무 용어의 뜻, 테이블과 컬럼, 조인 조건, 계산식을 찾는다. 질문을 받으면 가장 먼저 쓴다."""
    return tools.retrieve(query)


@server.tool(annotations=READ_ONLY)
def describe_object(object_type: str) -> dict:
    """객체 하나의 속성과 관계를 본다. object_type은 Asset, Employee 같은 영문 이름이다."""
    if object_type not in store.ontology().object_types:
        return {"ok": False, "error": {"code": "UNKNOWN_OBJECT", "message": f"없는 객체: {object_type}",
                                       "available": list(store.ontology().object_types)}}
    return store.describe(object_type)


@server.tool(annotations=READ_ONLY)
def get_metric(name: str, key: str, date: str | None = None) -> dict:
    """정의된 지표를 계산한다. available_stock은 제품 ID, budget_remaining은 부서 ID를 key로 준다."""
    if name == "available_stock":
        product = store.get("Product", key)
        if product is None or product["tracking"] != "ASSET":
            # 계산식은 개별 장비를 센다. 수량으로만 관리하는 제품에 쓰면 오류 없이 0이 나온다.
            return {"ok": False, "error": {
                "code": "NOT_APPLICABLE",
                "message": f"{key}는 개별 장비로 관리하는 제품이 아니다. 이 지표를 쓸 수 없다. "
                           "수량으로만 관리하는 제품은 inventory.quantity_on_hand를 run_select로 조회한다."}}
        return store.metric(name, product_id=key, date=date)
    if name == "budget_remaining":
        return store.metric(name, department_id=key, fiscal_year=int((date or db.today())[:4]))
    return {"ok": False, "error": {"code": "UNKNOWN_METRIC", "message": f"없는 지표: {name}",
                                   "available": list(store.ontology().metrics)}}


@server.tool(annotations=READ_ONLY)
def run_select(sql: str) -> dict:
    """SELECT 한 문장을 실행한다. 최대 50행이다. 쓰기와 개인 정보 컬럼 읽기는 거절한다."""
    return tools.run_sql(sql)


if __name__ == "__main__":
    server.run()

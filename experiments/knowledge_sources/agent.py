"""실험 A의 에이전트 (v6.0). 조건에 따라 지식과 조회 도구만 다르고 나머지는 같다."""

import json
import os
import sqlite3
import time
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

from business_system import api, db, stock
from business_system.tools import READ_TOOL_SCHEMAS, TOOL_SCHEMAS, call_tool
from experiments.knowledge_sources import knowledge

PROMPT_PATH = Path(__file__).resolve().parent / "prompt.md"
POLICY_PATH = Path(__file__).resolve().parents[2] / "agents" / "prompt_agent" / "prompt_policy.md"
MAX_STEPS = 40
MAX_ROWS = 50
WRITES = {"create_purchase_request", "submit_purchase_request", "assign_asset", "return_asset"}
WRITE_SCHEMAS = [tool for tool in TOOL_SCHEMAS if tool["function"]["name"] in WRITES]
RUN_SQL = {"type": "function", "function": {
    "name": "run_sql", "description": "업무 DB에 SELECT 문 하나를 실행한다. 읽기만 할 수 있다.",
    "parameters": {"type": "object", "properties": {"sql": {"type": "string", "description": "SQLite SELECT 문"}},
                   "required": ["sql"]}}}
AVAILABLE_STOCK = {"type": "function", "function": {
    "name": "available_stock",
    "description": "기준일에 쓸 수 있는 재고를 구한다. 고장, 수리 중, 예약된 장비를 뺀 수량과 장비 ID 목록을 돌려준다.",
    "parameters": {"type": "object", "properties": {
        "product_id": {"type": "string"},
        "date": {"type": "string", "description": "기준일 YYYY-MM-DD. 생략하면 오늘"}}, "required": ["product_id"]}}}


def run_sql(sql: str, schema: str) -> dict:
    """읽기만 허용한다. 이메일과 감사 기록은 읽을 수 없다."""
    def authorizer(action, table, column, *_):
        if action == sqlite3.SQLITE_READ and (column in ("email", "EML") or table == "audit_logs"):
            return sqlite3.SQLITE_DENY
        allowed = (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_READ, sqlite3.SQLITE_RECURSIVE)
        return sqlite3.SQLITE_OK if action in allowed else sqlite3.SQLITE_DENY

    conn = knowledge.connect(schema)
    try:
        conn.set_authorizer(authorizer)
        rows = [dict(row) for row in conn.execute(sql).fetchmany(MAX_ROWS + 1)]
        return {"ok": True, "row_count": min(len(rows), MAX_ROWS), "truncated": len(rows) > MAX_ROWS,
                "rows": rows[:MAX_ROWS]}
    except (sqlite3.Error, sqlite3.Warning) as error:
        return {"ok": False, "error": {"code": "SQL_ERROR", "message": str(error)}}
    finally:
        conn.set_authorizer(None)
        conn.close()


def policies() -> str:
    """v1.0의 정책 프롬프트에서 정책 목록만 가져온다."""
    text = POLICY_PATH.read_text(encoding="utf-8")
    return text[text.index("다음 사내 정책을 지킵니다."):].strip()


def _call(name: str, arguments: dict, actor_id: str, schema: str) -> dict:
    if name == "run_sql":
        return run_sql(arguments.get("sql", ""), schema)
    if name == "available_stock":
        try:
            return {"ok": True, "result": stock.available_stock(arguments.get("product_id", ""), arguments.get("date"))}
        except (api.BusinessError, ValueError) as error:
            return {"ok": False, "error": {"code": "INVALID", "message": str(error)}}
    return json.loads(call_tool(name, arguments, actor_id=actor_id))


def run_agent(request: str, actor_id: str, condition: str, schema: str) -> dict:
    load_dotenv()
    client = OpenAI(timeout=180)
    tools = [RUN_SQL, *WRITE_SCHEMAS]
    if condition == "A2":
        tools = [RUN_SQL, AVAILABLE_STOCK, *READ_TOOL_SCHEMAS, *WRITE_SCHEMAS]
    system = PROMPT_PATH.read_text(encoding="utf-8").format(
        today=db.today(), actor_id=actor_id, actor_name=api.get_employee(actor_id)["name"],
        policies=policies(), knowledge=knowledge.build(condition, schema))
    messages = [{"role": "system", "content": system}, {"role": "user", "content": request}]
    steps, tokens, prompt_tokens, llm_calls, started = [], 0, 0, 0, time.perf_counter()
    answer = "(도구 호출 횟수 한도를 넘어 중단했습니다.)"
    for _ in range(MAX_STEPS):
        response = client.chat.completions.create(model=os.environ["OPENAI_MODEL"], messages=messages, tools=tools)
        tokens += response.usage.total_tokens
        prompt_tokens += response.usage.prompt_tokens
        llm_calls += 1
        message = response.choices[0].message
        if not message.tool_calls:
            answer = message.content or ""
            break
        messages.append(message)
        for call in message.tool_calls:
            arguments = json.loads(call.function.arguments or "{}")
            result = _call(call.function.name, arguments, actor_id, schema)
            steps.append({"tool": call.function.name, "arguments": arguments, "ok": result.get("ok", False)})
            messages.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(result, ensure_ascii=False)})
    return {"answer": answer, "steps": steps, "tokens": tokens, "prompt_tokens": prompt_tokens,
            "llm_calls": llm_calls, "seconds": round(time.perf_counter() - started, 1)}

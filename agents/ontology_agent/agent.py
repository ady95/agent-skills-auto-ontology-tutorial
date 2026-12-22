"""온톨로지를 함께 쓰는 에이전트 (v4.0).

Skills 기반 에이전트(v2.0)의 도구 두 개에 세 개를 더했다.

  load_skill, run_skill_script   업무 처리. 데이터를 바꾸는 유일한 길이다.
  retrieve                       온톨로지에서 정의를 찾는다.
  run_sql                        업무 DB를 읽는다. 쓰기는 거절된다.
  submit                         조회 질문의 답과 근거를 함께 낸다.

환경 변수 ONTOLOGY_AGENT_MODE=sql-only로 실행하면 retrieve 없이 테이블과 컬럼 이름만 받는다.
온톨로지가 있을 때와 없을 때를 비교하기 위한 설정이다.
"""

import json
import os
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

from agents.ontology_agent import tools as ontology_tools
from agents.skills_agent import catalog, trace as tracing
from agents.skills_agent.agent import TOOLS as SKILL_TOOLS
from business_system import api, db

PROMPT_PATH = Path(__file__).resolve().parent / "prompt.md"
MAX_STEPS = 40


def _tool(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {"name": name, "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required}}}


RETRIEVE = _tool("retrieve", "온톨로지에서 용어, 객체, 관계, 상태값, 지표의 정의를 찾는다. SQL을 쓰기 전에 호출한다.",
                 {"query": {"type": "string", "description": "찾을 말. 예: 가용재고, 예약 기간, 직원 소속"}}, ["query"])
RUN_SQL = _tool("run_sql", "업무 DB에 SELECT 문 하나를 실행한다. 읽기만 할 수 있다.",
                {"sql": {"type": "string", "description": "SQLite SELECT 문"}}, ["sql"])
SUBMIT = _tool("submit", "조회 질문의 최종 답을 근거와 함께 낸다.",
               {"answer": {"type": "string", "description": "한국어 답변"},
                "basis": {"type": "array", "items": {"type": "string"},
                          "description": "답의 근거. 사용한 온톨로지 정의의 ID와 실행한 SQL"}},
               ["answer", "basis"])


def build(mode: str) -> tuple[list[dict], str, str]:
    if mode == "sql-only":
        return ([*SKILL_TOOLS, RUN_SQL, SUBMIT], "run_sql로 업무 DB를 직접 조회해 답합니다.",
                "업무 DB의 테이블과 컬럼:\n" + ontology_tools.table_listing())
    return ([*SKILL_TOOLS, RETRIEVE, RUN_SQL, SUBMIT],
            "retrieve로 온톨로지에서 정의를 먼저 찾고, 그 정의에 적힌 테이블과 조인 조건으로 run_sql을 실행해 답합니다. "
            "지표는 정의에 적힌 SQL을 그대로 씁니다.",
            ontology_tools.object_listing())


def run_agent(request: str, actor_id: str, prompt: str = "") -> dict:
    """요청 하나를 처리하고 최종 답변과 실행 기록을 돌려준다."""
    load_dotenv()
    client = OpenAI(timeout=180)
    model = os.environ["OPENAI_MODEL"]
    mode = os.getenv("ONTOLOGY_AGENT_MODE", "ontology")
    tools, lookup, knowledge = build(mode)
    skills = catalog.discover()
    actor = api.get_employee(actor_id)
    system = PROMPT_PATH.read_text(encoding="utf-8").format(
        today=db.today(), actor_id=actor_id, actor_name=actor["name"], lookup=lookup,
        catalog=catalog.catalog_text(skills), knowledge=knowledge)
    messages = [{"role": "system", "content": system}, {"role": "user", "content": request}]
    steps, tokens = [], 0
    record = tracing.new_trace(request, actor_id, model)
    record["agent"] = f"ontology_agent/{mode}"

    def finish(answer: str, basis: list | None = None) -> dict:
        record.update(answer=answer, tokens=tokens, basis=basis or [])
        return {"answer": answer, "steps": steps, "tokens": tokens, "trace": record}

    def add_step(kind: str, **fields) -> None:
        record["steps"].append({"seq": len(record["steps"]) + 1, "type": kind, **fields})

    for _ in range(MAX_STEPS):
        response = client.chat.completions.create(model=model, messages=messages, tools=tools)
        tokens += response.usage.total_tokens if response.usage else 0
        record["llm_calls"] += 1
        message = response.choices[0].message
        if not message.tool_calls:
            return finish(message.content or "")
        messages.append(message)
        for tool_call in message.tool_calls:
            name = tool_call.function.name
            arguments = json.loads(tool_call.function.arguments or "{}")
            if name == "submit":
                steps.append({"tool": "submit", "arguments": arguments, "result": {"ok": True}})
                add_step("submit", basis=arguments.get("basis", []))
                return finish(arguments.get("answer", ""), arguments.get("basis", []))
            if name == "load_skill":
                result = catalog.load_skill(skills, arguments.get("name", ""))
                steps.append({"tool": name, "arguments": arguments, "result": {"ok": True}})
                tracing.add_skill_load(record, arguments.get("name", ""), arguments.get("name", "") in skills)
            elif name == "run_skill_script":
                skill, script = arguments.get("skill", ""), arguments.get("script", "")
                script_arguments = arguments.get("arguments", [])
                done = catalog.run_script_traced(skills, skill, script, script_arguments, actor_id)
                try:
                    parsed = json.loads(done["stdout"])
                except json.JSONDecodeError:
                    parsed = {"ok": False, "error": {"code": "BAD_OUTPUT", "message": done["stdout"][:200]}}
                tracing.add_script(record, skill, script, script_arguments, parsed, done["sql"], done["duration_ms"])
                parsed.pop("applied_rules", None)
                result = json.dumps(parsed, ensure_ascii=False, indent=2)
                steps.append({"tool": name, "arguments": arguments, "result": parsed})
            elif name == "retrieve":
                found = ontology_tools.retrieve(arguments.get("query", ""))
                add_step("retrieve", query=arguments.get("query", ""), ids=[r["id"] for r in found["results"]])
                steps.append({"tool": name, "arguments": arguments, "result": {"ok": True, "count": found["count"]}})
                result = json.dumps(found, ensure_ascii=False, indent=1)
            else:
                done = ontology_tools.run_sql(arguments.get("sql", ""))
                add_step("sql", statement=arguments.get("sql", ""), ok=done["ok"],
                         error_code=done.get("error", {}).get("code"), row_count=done.get("row_count"))
                steps.append({"tool": "run_sql", "arguments": arguments,
                              "result": {"ok": done["ok"], "row_count": done.get("row_count")}})
                result = json.dumps(done, ensure_ascii=False, indent=1)
            messages.append({"role": "tool", "tool_call_id": tool_call.id, "content": result})
    return finish("(도구 호출 횟수 한도를 넘어 중단했습니다.)")

"""Skills 기반 에이전트 (v2.0, v3.0에서 실행 기록 추가).

업무 도구 16개를 직접 쥐는 대신 도구 두 개만 가진다.
  load_skill        Skill의 지침(SKILL.md 본문)을 읽는다.
  run_skill_script  Skill에 들어 있는 스크립트를 실행한다.
"""

import json
import os
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

from agents.skills_agent import catalog, trace as tracing
from business_system import api, db

PROMPT_PATH = Path(__file__).resolve().parent / "prompt.md"
MAX_STEPS = 40

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "load_skill",
            "description": "Skill의 지침을 읽는다. Skill을 처음 사용할 때 호출한다.",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string", "description": "Skill 이름"}},
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_skill_script",
            "description": "Skill의 스크립트를 실행하고 JSON 결과를 받는다.",
            "parameters": {
                "type": "object",
                "properties": {
                    "skill": {"type": "string", "description": "Skill 이름"},
                    "script": {"type": "string", "description": "스크립트 파일 이름. 예: check_stock.py"},
                    "arguments": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": '명령행 인자 목록. 예: ["--product", "노트북"]',
                    },
                },
                "required": ["skill", "script", "arguments"],
            },
        },
    },
]


def system_prompt(skills: dict, actor_id: str) -> str:
    actor = api.get_employee(actor_id)
    # v5.0: 온톨로지 관리 에이전트는 같은 실행 루프에 다른 프롬프트와 다른 Skill 묶음을 쓴다.
    path = Path(os.getenv("AGENT_PROMPT", str(PROMPT_PATH)))
    return path.read_text(encoding="utf-8").format(
        today=db.today(), actor_id=actor_id, actor_name=actor["name"],
        catalog=catalog.catalog_text(skills),
    )


def run_agent(request: str, actor_id: str, prompt: str = "") -> dict:
    """요청 하나를 처리하고 최종 답변과 Skill 사용 기록을 돌려준다."""
    load_dotenv()
    client = OpenAI(timeout=180)
    model = os.environ["OPENAI_MODEL"]
    skills = catalog.discover()

    messages = [
        {"role": "system", "content": system_prompt(skills, actor_id)},
        {"role": "user", "content": request},
    ]
    steps = []
    tokens = 0
    record = tracing.new_trace(request, actor_id, model)

    def finish(answer: str) -> dict:
        record.update(answer=answer, tokens=tokens)
        return {"answer": answer, "steps": steps, "tokens": tokens, "trace": record}

    for _ in range(MAX_STEPS):
        response = client.chat.completions.create(model=model, messages=messages, tools=TOOLS)
        tokens += response.usage.total_tokens if response.usage else 0
        record["llm_calls"] += 1
        message = response.choices[0].message
        if not message.tool_calls:
            return finish(message.content or "")

        messages.append(message)
        for tool_call in message.tool_calls:
            arguments = json.loads(tool_call.function.arguments or "{}")
            if tool_call.function.name == "load_skill":
                name = arguments.get("name", "")
                result = catalog.load_skill(skills, name)
                steps.append({"tool": "load_skill", "arguments": arguments, "result": {"ok": True}})
                tracing.add_skill_load(record, name, name in skills)
            else:
                skill, script = arguments.get("skill", ""), arguments.get("script", "")
                script_arguments = arguments.get("arguments", [])
                done = catalog.run_script_traced(skills, skill, script, script_arguments, actor_id)
                try:
                    parsed = json.loads(done["stdout"])
                except json.JSONDecodeError:
                    parsed = {"ok": False, "error": {"code": "BAD_OUTPUT", "message": done["stdout"][:200]}}
                tracing.add_script(record, skill, script, script_arguments, parsed, done["sql"],
                                   done["duration_ms"])
                # 적용 규칙은 기록에만 남긴다. 모델에게 돌려주는 결과는 v2.0과 같게 유지한다.
                parsed.pop("applied_rules", None)
                result = json.dumps(parsed, ensure_ascii=False, indent=2)
                steps.append({"tool": "run_skill_script", "arguments": arguments, "result": parsed})
            messages.append({"role": "tool", "tool_call_id": tool_call.id, "content": result})

    return finish("(도구 호출 횟수 한도를 넘어 중단했습니다.)")

"""Skills 기반 에이전트 (v2.0).

업무 도구 16개를 직접 쥐는 대신 도구 두 개만 가진다.
  load_skill        Skill의 지침(SKILL.md 본문)을 읽는다.
  run_skill_script  Skill에 들어 있는 스크립트를 실행한다.
"""

import json
import os
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

from agents.skills_agent import catalog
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
    return PROMPT_PATH.read_text(encoding="utf-8").format(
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

    for _ in range(MAX_STEPS):
        response = client.chat.completions.create(model=model, messages=messages, tools=TOOLS)
        tokens += response.usage.total_tokens if response.usage else 0
        message = response.choices[0].message
        if not message.tool_calls:
            return {"answer": message.content or "", "steps": steps, "tokens": tokens}

        messages.append(message)
        for tool_call in message.tool_calls:
            arguments = json.loads(tool_call.function.arguments or "{}")
            if tool_call.function.name == "load_skill":
                result = catalog.load_skill(skills, arguments.get("name", ""))
                steps.append({"tool": "load_skill", "arguments": arguments, "result": {"ok": True}})
            else:
                result = catalog.run_script(skills, arguments.get("skill", ""), arguments.get("script", ""),
                                            arguments.get("arguments", []), actor_id)
                try:
                    parsed = json.loads(result)
                except json.JSONDecodeError:
                    parsed = {"ok": False, "error": {"code": "BAD_OUTPUT", "message": result[:200]}}
                steps.append({"tool": "run_skill_script", "arguments": arguments, "result": parsed})
            messages.append({"role": "tool", "tool_call_id": tool_call.id, "content": result})

    return {"answer": "(도구 호출 횟수 한도를 넘어 중단했습니다.)", "steps": steps, "tokens": tokens}

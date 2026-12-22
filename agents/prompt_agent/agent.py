"""단일 프롬프트 에이전트 (v1.0).

시스템 프롬프트 하나와 업무 도구 16개로 동작한다.
모델이 도구를 고르면 실행해 결과를 돌려주고, 모델이 더 이상 도구를 부르지 않으면 끝낸다.
"""

import json
import os
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

from business_system import api, db
from business_system.tools import TOOL_SCHEMAS, call_tool

PROMPT_DIR = Path(__file__).resolve().parent
MAX_STEPS = 30


def load_prompt(name: str, actor_id: str) -> str:
    template = (PROMPT_DIR / f"prompt_{name}.md").read_text(encoding="utf-8")
    actor = api.get_employee(actor_id)
    return template.format(today=db.today(), actor_id=actor_id, actor_name=actor["name"])


def run_agent(request: str, actor_id: str, prompt: str = "basic") -> dict:
    """요청 하나를 처리하고 최종 답변과 도구 호출 기록을 돌려준다."""
    load_dotenv()
    client = OpenAI(timeout=180)
    model = os.environ["OPENAI_MODEL"]

    messages = [
        {"role": "system", "content": load_prompt(prompt, actor_id)},
        {"role": "user", "content": request},
    ]
    steps = []
    tokens = 0

    for _ in range(MAX_STEPS):
        response = client.chat.completions.create(model=model, messages=messages, tools=TOOL_SCHEMAS)
        tokens += response.usage.total_tokens if response.usage else 0
        message = response.choices[0].message
        if not message.tool_calls:
            return {"answer": message.content or "", "steps": steps, "tokens": tokens}

        messages.append(message)
        for tool_call in message.tool_calls:
            name = tool_call.function.name
            arguments = tool_call.function.arguments
            result = call_tool(name, arguments, actor_id=actor_id)
            steps.append({"tool": name, "arguments": json.loads(arguments or "{}"),
                          "result": json.loads(result)})
            messages.append({"role": "tool", "tool_call_id": tool_call.id, "content": result})

    return {"answer": "(도구 호출 횟수 한도를 넘어 중단했습니다.)", "steps": steps, "tokens": tokens}

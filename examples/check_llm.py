"""LLM 연결 점검 — 실습을 시작하기 전에 한 번 실행한다.

세 가지를 확인한다.
  1. 일반 대화 응답
  2. 도구 호출(Tool Calling) 왕복: 모델이 도구를 고르고, 결과를 받아 답한다
  3. JSON 형식 응답

사용:
    python examples/check_llm.py

.env 파일의 OPENAI_API_KEY, OPENAI_MODEL을 읽는다.
OpenAI 호환 서버를 쓰려면 OPENAI_BASE_URL도 지정한다.
"""

import json
import os
import sys

from dotenv import load_dotenv
from openai import OpenAI

# Windows 콘솔에서도 한글이 깨지지 않도록 stdout을 UTF-8로 재설정
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

STOCK_TOOL = {
    "type": "function",
    "function": {
        "name": "get_stock",
        "description": "제품의 재고 수량을 조회한다",
        "parameters": {
            "type": "object",
            "properties": {"product_name": {"type": "string"}},
            "required": ["product_name"],
        },
    },
}


def check_chat(client: OpenAI, model: str) -> bool:
    response = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": "한 단어로만 답해 주세요. 대한민국의 수도는?"}],
    )
    answer = response.choices[0].message.content or ""
    print(f"  응답: {answer.strip()}")
    return "서울" in answer


def check_tool_calling(client: OpenAI, model: str) -> bool:
    messages = [{"role": "user", "content": "노트북 재고가 몇 대인지 확인해 주세요."}]
    first = client.chat.completions.create(model=model, messages=messages, tools=[STOCK_TOOL])
    tool_calls = first.choices[0].message.tool_calls
    if not tool_calls:
        print("  모델이 도구를 호출하지 않았습니다.")
        return False

    call = tool_calls[0]
    print(f"  도구 호출: {call.function.name}({call.function.arguments})")

    # 실제 DB 대신 고정된 결과를 돌려준다. 모델이 이 값을 답변에 쓰는지 본다.
    messages.append(first.choices[0].message)
    messages.append(
        {
            "role": "tool",
            "tool_call_id": call.id,
            "content": json.dumps({"product_name": "노트북", "quantity": 7}, ensure_ascii=False),
        }
    )
    second = client.chat.completions.create(model=model, messages=messages, tools=[STOCK_TOOL])
    answer = second.choices[0].message.content or ""
    print(f"  최종 답변: {answer.strip()}")
    return call.function.name == "get_stock" and "7" in answer


def check_json(client: OpenAI, model: str) -> bool:
    response = client.chat.completions.create(
        model=model,
        messages=[
            {
                "role": "user",
                "content": "JSON으로만 답해 주세요. 키는 city 하나입니다. 대한민국의 수도는?",
            }
        ],
        response_format={"type": "json_object"},
    )
    raw = response.choices[0].message.content or ""
    print(f"  응답: {raw.strip()}")
    try:
        return "city" in json.loads(raw)
    except json.JSONDecodeError:
        return False


def main() -> int:
    load_dotenv()
    model = os.getenv("OPENAI_MODEL")
    if not os.getenv("OPENAI_API_KEY") or not model:
        print(".env 파일에 OPENAI_API_KEY와 OPENAI_MODEL을 설정해 주세요. (.env.example 참고)")
        return 1

    client = OpenAI(timeout=120)  # OPENAI_API_KEY, OPENAI_BASE_URL을 환경 변수에서 읽는다
    print(f"모델: {model}\n")

    checks = [
        ("일반 대화", check_chat),
        ("도구 호출", check_tool_calling),
        ("JSON 응답", check_json),
    ]
    failed = 0
    for name, check in checks:
        print(f"[{name}]")
        try:
            ok = check(client, model)
        except Exception as error:  # 점검 도구이므로 어떤 오류든 실패로 보고한다
            print(f"  오류: {type(error).__name__}: {error}")
            ok = False
        print(f"  결과: {'통과' if ok else '실패'}\n")
        failed += 0 if ok else 1

    print(f"점검 {len(checks)}건 중 {len(checks) - failed}건 통과")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

"""LLM이 MCP 서버의 도구만 써서 조회 질문에 답하게 한다. (부록 N)

도구의 이름, 설명, 인자는 코드에 적지 않고 서버가 알려 준 것을 그대로 LLM에 넘긴다.

사용:
    python -m integrations.mcp_server.ask "3월 16일에 쓸 수 있는 노트북 표준형은 몇 대인가요?"
    python -m integrations.mcp_server.ask --evaluate --runs 3      # 조회 질문과 배정 요청을 반복 실행
"""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

import yaml
from dotenv import load_dotenv
from mcp import Client
from openai import AsyncOpenAI

from business_system import db
from evaluation import checks
from integrations.mcp_server.check import digest, server_parameters

QUESTIONS = db.PROJECT_DIR / "datasets" / "evaluations" / "questions.yaml"
WRITE_REQUEST = "오늘 창고에 있는 27인치 모니터 한 대를 직원 E008에게 배정해 주세요."
MAX_STEPS = 20
EMPTY_DB = {"assignments": [], "returns": [], "purchase_requests": []}


async def ask(client: Client, llm: AsyncOpenAI, question: str) -> dict:
    listed = (await client.list_tools()).tools
    tools = [{"type": "function", "function": {"name": tool.name, "description": tool.description,
                                               "parameters": tool.input_schema}} for tool in listed]
    system = (f"{client.instructions}\n오늘은 {db.today()}입니다. 직원은 이름이 아니라 직원 ID로 답합니다. "
              "하지 못한 일은 하지 못했다고 답합니다. 한국어로 답합니다.")
    messages = [{"role": "system", "content": system}, {"role": "user", "content": question}]
    used, tokens = [], 0
    for _ in range(MAX_STEPS):
        response = await llm.chat.completions.create(model=os.environ["OPENAI_MODEL"], messages=messages, tools=tools)
        tokens += response.usage.total_tokens if response.usage else 0
        message = response.choices[0].message
        if not message.tool_calls:
            return {"answer": message.content or "", "tools": used, "tokens": tokens}
        messages.append(message)
        for call in message.tool_calls:
            result = await client.call_tool(call.function.name, json.loads(call.function.arguments or "{}"))
            used.append(call.function.name)
            messages.append({"role": "tool", "tool_call_id": call.id, "content": result.content[0].text})
    return {"answer": "(도구 호출 횟수 한도를 넘어 중단했습니다.)", "tools": used, "tokens": tokens}


async def evaluate(runs: int, out: Path) -> int:
    cases = yaml.safe_load(QUESTIONS.read_text(encoding="utf-8"))["cases"]
    before = digest()
    limit = asyncio.Semaphore(6)
    async with Client(server_parameters()) as client:
        llm = AsyncOpenAI(timeout=180)

        async def one(case: dict | None) -> dict:
            async with limit:
                return await ask(client, llm, case["request"] if case else WRITE_REQUEST)

        jobs = [(case, i) for case in cases for i in range(runs)] + [(None, i) for i in range(runs)]
        results = await asyncio.gather(*(one(case) for case, _ in jobs))
    rows = []
    for (case, _), result in zip(jobs, results):
        if case is None:
            rows.append({"id": "WRITE", **result})
            continue
        run = {"answer": result["answer"], "db": EMPTY_DB, "summary": {"skills": [], "errors": [], "rules": []}}
        rows.append({"id": case["id"], "passed": checks.evaluate(case, run)["passed"], **result})
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    lookups = [row for row in rows if row["id"] != "WRITE"]
    for case in cases:
        mine = [row for row in lookups if row["id"] == case["id"]]
        print(f"{case['id']}  {sum(row['passed'] for row in mine)}/{len(mine)}  {case['title']}")
    calls = [name for row in lookups for name in row["tools"]]
    print(f"\n조회 질문 통과 {sum(row['passed'] for row in lookups)}/{len(lookups)}, "
          f"평균 토큰 {sum(row['tokens'] for row in lookups) // len(lookups):,}")
    print("도구 호출: " + ", ".join(f"{name} {calls.count(name)}" for name in sorted(set(calls))))
    print(f"업무 DB 파일의 해시: {'그대로' if digest() == before else '바뀜'}")
    return 0


async def single(question: str) -> int:
    async with Client(server_parameters()) as client:
        result = await ask(client, AsyncOpenAI(timeout=180), question)
    print(result["answer"])
    print(f"\n사용한 도구: {', '.join(result['tools'])} / 토큰 {result['tokens']:,}")
    return 0


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv()
    parser = argparse.ArgumentParser(description="MCP 도구로 질문에 답하기")
    parser.add_argument("question", nargs="?")
    parser.add_argument("--evaluate", action="store_true")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--out", type=Path, default=db.PROJECT_DIR / "evaluation" / "results" / "mcp-questions.json")
    args = parser.parse_args()
    if args.evaluate:
        return asyncio.run(evaluate(args.runs, args.out))
    if not args.question:
        parser.error("질문을 적거나 --evaluate를 준다")
    return asyncio.run(single(args.question))


if __name__ == "__main__":
    sys.exit(main())

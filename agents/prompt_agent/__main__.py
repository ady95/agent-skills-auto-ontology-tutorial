"""단일 프롬프트 에이전트 실행.

사용:
    python -m agents.prompt_agent "노트북 표준형 재고가 몇 대인가요?"
    python -m agents.prompt_agent "요청 내용" --actor E012 --prompt policy
"""

import argparse
import json
import sys

from agents.prompt_agent.agent import run_agent


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="단일 프롬프트 에이전트")
    parser.add_argument("request", help="업무 요청")
    parser.add_argument("--actor", default="E012", help="실행자 직원 ID (기본: 총무팀 오수아)")
    parser.add_argument("--prompt", default="basic", choices=["basic", "policy"])
    args = parser.parse_args()

    outcome = run_agent(args.request, actor_id=args.actor, prompt=args.prompt)
    for number, step in enumerate(outcome["steps"], 1):
        arguments = json.dumps(step["arguments"], ensure_ascii=False)
        status = "OK" if step["result"]["ok"] else "거절 " + step["result"]["error"]["code"]
        print(f"[{number}] {step['tool']}({arguments}) -> {status}")
    print()
    print(outcome["answer"])
    print(f"\n(도구 호출 {len(outcome['steps'])}회, 토큰 {outcome['tokens']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())

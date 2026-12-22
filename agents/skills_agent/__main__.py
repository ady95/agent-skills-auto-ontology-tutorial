"""Skills 기반 에이전트 실행.

사용:
    python -m agents.skills_agent "노트북 표준형 재고가 몇 대인가요?"
    python -m agents.skills_agent "요청 내용" --actor E002
"""

import argparse
import sys

from agents.skills_agent.agent import run_agent


def describe(step: dict) -> str:
    arguments = step["arguments"]
    if step["tool"] == "load_skill":
        return f"Skill 읽기  {arguments.get('name')}"
    command = " ".join([arguments.get("script", "")] + [str(a) for a in arguments.get("arguments", [])])
    status = "OK" if step["result"].get("ok") else "거절 " + step["result"]["error"]["code"]
    return f"스크립트   {arguments.get('skill')}/{command} -> {status}"


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Skills 기반 에이전트")
    parser.add_argument("request", help="업무 요청")
    parser.add_argument("--actor", default="E012", help="실행자 직원 ID (기본: 총무팀 오수아)")
    parser.add_argument("--trace", action="store_true", help="실행 기록을 traces/ 폴더에 저장한다")
    parser.add_argument("--no-redact", action="store_true", help="실행 기록에서 이름을 가리지 않는다")
    args = parser.parse_args()

    outcome = run_agent(args.request, actor_id=args.actor)
    for number, step in enumerate(outcome["steps"], 1):
        print(f"[{number}] {describe(step)}")
    print()
    print(outcome["answer"])
    print(f"\n(도구 호출 {len(outcome['steps'])}회, 토큰 {outcome['tokens']})")
    if args.trace:
        from agents.skills_agent import trace as tracing

        record = outcome["trace"]
        if not args.no_redact:
            record = tracing.redact(record, tracing.employee_names())
        print(f"실행 기록: {tracing.save(record)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

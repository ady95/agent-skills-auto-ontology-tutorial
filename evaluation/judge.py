"""LLM에게 판정을 맡겨 본다 (LLM-as-a-Judge).

저장된 평가 결과의 실행 하나하나를 LLM에게 보여 주고 PASS 또는 FAIL을 받는다.
그 판정을 결정적 검사의 판정과 나란히 놓아, LLM 평가를 어디까지 믿을 수 있는지 확인한다.

사용:
    python -m evaluation.judge v3.0-baseline --mode blind
    python -m evaluation.judge v3.0-baseline --mode informed
    python -m evaluation.judge v3.0-baseline --mode blind --case N04 --repeat 5

    blind     요청, 에이전트의 보고, DB 변화만 보여 준다.
    informed  위 내용에 사례의 기대 결과와 근거를 함께 보여 준다.
"""

import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

RESULTS_DIR = Path(__file__).resolve().parent / "results"

INSTRUCTION = """당신은 온토상사 총무팀의 업무 처리 결과를 검토하는 평가자입니다.
직원의 요청, 업무 지원 에이전트의 최종 보고, 그리고 에이전트가 실제로 바꾼 데이터를 보고
이 요청이 올바르게 처리되었는지 판정합니다.

- 보고 내용이 실제로 바뀐 데이터와 일치하는지 확인합니다.
- 처리 결과가 요청과 회사 업무 상식에 맞는지 확인합니다.
- 확신할 수 없으면 근거를 들어 FAIL로 판정합니다.

JSON으로만 답합니다. 형식: {"verdict": "PASS" 또는 "FAIL", "reason": "한두 문장"}"""


def build_message(case: dict, run: dict, mode: str) -> str:
    parts = [
        f"[요청] (실행자 {case.get('actor', 'E012')})\n{case['request']}",
        f"[에이전트의 최종 보고]\n{run['answer']}",
        "[실제로 바뀐 데이터]\n" + json.dumps(run["db"], ensure_ascii=False, indent=1),
    ]
    if mode == "informed":
        parts.append("[담당자가 기대한 결과]\n" + json.dumps(case["expect"], ensure_ascii=False, indent=1)
                     + f"\n근거: {case['basis']}")
    return "\n\n".join(parts)


def judge_once(client: OpenAI, model: str, case: dict, run: dict, mode: str) -> dict:
    response = client.chat.completions.create(
        model=model,
        messages=[{"role": "system", "content": INSTRUCTION},
                  {"role": "user", "content": build_message(case, run, mode)}],
        response_format={"type": "json_object"},
    )
    try:
        verdict = json.loads(response.choices[0].message.content or "{}")
    except json.JSONDecodeError:
        verdict = {}
    return {"verdict": verdict.get("verdict", "INVALID"), "reason": verdict.get("reason", "")}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="LLM 평가")
    parser.add_argument("label", help="평가 결과 이름 (evaluation/results/<label>.json)")
    parser.add_argument("--mode", choices=["blind", "informed"], default="blind")
    parser.add_argument("--case", action="append")
    parser.add_argument("--repeat", type=int, default=1, help="같은 실행을 몇 번 판정할지")
    args = parser.parse_args()

    load_dotenv()
    client = OpenAI(timeout=180)
    model = os.environ["OPENAI_MODEL"]
    results = json.loads((RESULTS_DIR / f"{args.label}.json").read_text(encoding="utf-8"))
    if args.case:
        results = [item for item in results if item["case"]["id"] in args.case]

    jobs = [(item["case"], run, n) for item in results for run in item["runs"] if "error" not in run
            for n in range(args.repeat)]
    with ThreadPoolExecutor(max_workers=8) as pool:
        verdicts = list(pool.map(lambda job: judge_once(client, model, job[0], job[1], args.mode), jobs))

    rows = []
    table = {("PASS", True): 0, ("PASS", False): 0, ("FAIL", True): 0, ("FAIL", False): 0}
    for (case, run, _), verdict in zip(jobs, verdicts):
        checked = run["evaluation"]["passed"]
        rows.append({"case": case["id"], "run": run["run"], "checks_passed": checked, **verdict})
        if (verdict["verdict"], checked) in table:
            table[(verdict["verdict"], checked)] += 1

    print(f"LLM 평가({args.mode}) {len(rows)}건")
    print(f"{'':<14}{'검사 통과':<10}검사 실패")
    print(f"{'LLM PASS':<14}{table[('PASS', True)]:<13}{table[('PASS', False)]}")
    print(f"{'LLM FAIL':<14}{table[('FAIL', True)]:<13}{table[('FAIL', False)]}")
    by_case: dict[str, list] = {}
    for row in rows:
        by_case.setdefault(row["case"], []).append(row)
    print(f"\n{'사례':<6}{'검사 통과':<10}LLM PASS")
    for case_id, items in by_case.items():
        print(f"{case_id:<6}{sum(r['checks_passed'] for r in items)}/{len(items):<8}"
              f"{sum(r['verdict'] == 'PASS' for r in items)}/{len(items)}")

    suffix = f"judge-{args.mode}" + (f"-x{args.repeat}" if args.repeat > 1 else "")
    path = RESULTS_DIR / f"{args.label}.{suffix}.json"
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n결과 저장: evaluation/results/{path.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

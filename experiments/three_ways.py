"""같은 업무를 프롬프트, Skills, 온톨로지로 처리해 본다 (v6.0, 03-2).

    prompt    v1.0의 단일 프롬프트 에이전트. 정책 8줄과 업무 도구 16개
    skills    v2.0의 Skill 8개
    shared    같은 Skill에서 재고 계산만 공통 함수로 바꾼 것 (v3.5의 shared-stock 변형)
    ontology  v5.0의 온톨로지 기반 Skill과 조회 도구

성공 조건은 cases.yaml에서 답변과 DB를 보는 검사만 쓴다. Skill 이름이나 규칙 기록은 세 방식이 함께 가질 수 없다.

사용:
    python -m experiments.three_ways --case N02 --case B01 --runs 1 --show
    python -m experiments.three_ways --runs 3
"""

import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from evaluation import checks, runner, variants
from experiments.knowledge_sources.run import load_cases

PROJECT_DIR = Path(__file__).resolve().parents[1]
SUMMARY_PATH = PROJECT_DIR / "evaluation" / "baselines" / "v6.0-three-ways.json"
WAYS = {"prompt": None, "skills": "skills/business", "shared": "skills/_variant_shared-stock",
        "ontology": "skills/ontology-based"}
RESULTS_PATH = PROJECT_DIR / "evaluation" / "results" / "three_ways.json"


def run_child(way: str, request: str, actor: str) -> dict:
    from business_system.init_db import init_db

    init_db()
    if way == "prompt":
        from agents.prompt_agent.agent import run_agent
        outcome = run_agent(request, actor_id=actor, prompt="policy")
    elif way in ("skills", "shared"):
        from agents.skills_agent.agent import run_agent
        outcome = run_agent(request, actor_id=actor)
    else:
        from agents.ontology_agent.agent import run_agent
        outcome = run_agent(request, actor_id=actor)
    return {"answer": outcome["answer"], "tokens": outcome["tokens"], "db": runner.db_changes(),
            "steps": [{"tool": s["tool"], "arguments": s["arguments"]} for s in outcome["steps"]]}


def run_case(way: str, case: dict) -> dict:
    with tempfile.TemporaryDirectory() as folder:
        env = dict(os.environ, BUSINESS_DB=str(Path(folder) / "business.db"), PYTHONIOENCODING="utf-8")
        if WAYS[way]:
            env["SKILLS_DIR"] = str(PROJECT_DIR / WAYS[way])
        done = subprocess.run([sys.executable, "-m", "experiments.three_ways", "--child", way, case["request"],
                               case.get("actor", "E012")], cwd=PROJECT_DIR, env=env, capture_output=True, text=True,
                              encoding="utf-8")
    run = json.loads(done.stdout) if done.returncode == 0 else {
        "error": (done.stderr.strip().splitlines() or ["실행 실패"])[-1]}
    return {**run, "way": way, "case": case["id"], "evaluation": checks.evaluate(case, run)}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) > 1 and sys.argv[1] == "--child":
        print(json.dumps(run_child(*sys.argv[2:5]), ensure_ascii=False))
        return 0
    parser = argparse.ArgumentParser(description="세 가지 방식으로 같은 업무 처리하기")
    parser.add_argument("--case", action="append")
    parser.add_argument("--way", action="append", choices=list(WAYS), help="이 방식만 다시 재고 나머지는 저장된 결과를 쓴다")
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--show", action="store_true", help="부른 도구와 답변을 출력한다")
    args = parser.parse_args()
    cases = [c for c in load_cases("tasks") if not args.case or c["id"] in args.case]
    ways = args.way or list(WAYS)
    if "shared" in ways:
        variants.build("shared-stock")
    jobs = [(way, case) for _ in range(args.runs) for case in cases for way in ways]
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        runs = list(pool.map(lambda job: run_case(*job), jobs))
    if args.show:
        for run in runs:
            print(f"\n[{run['way']}] {run['case']} {'통과' if run['evaluation']['passed'] else '실패'}")
            for step in run.get("steps", []):
                print(f"  {step['tool']} {json.dumps(step['arguments'], ensure_ascii=False)[:110]}")
            print("  답변:", run.get("answer", run.get("error", "")).replace("\n", " ")[:300])
        print()
    if args.way and not args.case:
        runs = [run for run in json.loads(RESULTS_PATH.read_text(encoding="utf-8")) if run["way"] not in ways] + runs
    summary = {}
    print(f"{'방식':<10}{'통과':<9}{'평균 토큰':<10}{'평균 도구 호출':<10}실패한 사례")
    for way in WAYS:
        mine = [run for run in runs if run["way"] == way]
        good = [run for run in mine if "error" not in run]
        if not good:
            continue
        failed: dict[str, int] = {}
        for run in mine:
            if not run["evaluation"]["passed"]:
                failed[run["case"]] = failed.get(run["case"], 0) + 1
        summary[way] = {"runs": len(mine), "passed": len(mine) - sum(failed.values()), "failed": failed,
                        "avg_tokens": round(statistics.mean(r["tokens"] for r in good)),
                        "avg_tool_calls": round(statistics.mean(len(r["steps"]) for r in good), 1)}
        row = summary[way]
        print(f"{way:<12}{row['passed']}/{row['runs']:<8}{row['avg_tokens']:<14,}{row['avg_tool_calls']:<16}"
              f"{' '.join(f'{k}({v})' for k, v in failed.items()) or '-'}")
    if not args.case:
        SUMMARY_PATH.write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
        RESULTS_PATH.write_text(json.dumps(runs, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

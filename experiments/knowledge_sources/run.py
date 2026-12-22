"""실험 A를 실행한다 (v6.0).

조회 질문(Q01~Q12)은 답의 정확도를, 업무 사례(cases.yaml의 21개)는 업무 완료를 본다. 둘을 따로 센다.
업무 사례의 성공 조건 가운데 Skill 이름과 규칙 기록을 보는 검사는 뺀다. 이 실험의 에이전트는 Skill을 쓰지 않는다.

사용:
    python -m experiments.knowledge_sources.run --set lookup --runs 3
    python -m experiments.knowledge_sources.run --set tasks --schema legacy --runs 3
    python -m experiments.knowledge_sources.run --report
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

import yaml

from evaluation import checks, runner
from experiments.knowledge_sources.knowledge import CONDITIONS, SCHEMAS

PROJECT_DIR = Path(__file__).resolve().parents[2]
RESULTS_DIR = PROJECT_DIR / "evaluation" / "results" / "knowledge_sources"
SUMMARY_PATH = PROJECT_DIR / "evaluation" / "baselines" / "v6.0-knowledge-sources.json"
REREAD_PATH = Path(__file__).resolve().parent / "reread.yaml"
SETS = {"lookup": "questions.yaml", "tasks": "cases.yaml"}


def load_cases(name: str) -> list[dict]:
    path = PROJECT_DIR / "datasets" / "evaluations" / SETS[name]
    cases = yaml.safe_load(path.read_text(encoding="utf-8"))["cases"]
    for case in cases:
        case["expect"] = {k: v for k, v in case["expect"].items() if checks.KIND[k] != "trace"}
    return cases


def run_child(request: str, actor_id: str, condition: str, schema: str) -> dict:
    from business_system.init_db import init_db
    from experiments.knowledge_sources.agent import run_agent

    init_db()
    return {**run_agent(request, actor_id, condition, schema), "db": runner.db_changes()}


def run_case(case: dict, condition: str, schema: str) -> dict:
    with tempfile.TemporaryDirectory() as folder:
        env = dict(os.environ, BUSINESS_DB=str(Path(folder) / "business.db"), PYTHONIOENCODING="utf-8")
        command = [sys.executable, "-m", "experiments.knowledge_sources.run", "--child", case["request"],
                   case.get("actor", "E012"), condition, schema]
        done = subprocess.run(command, cwd=PROJECT_DIR, env=env, capture_output=True, text=True, encoding="utf-8")
    if done.returncode != 0:
        return {"error": (done.stderr.strip().splitlines() or ["실행 실패"])[-1]}
    return json.loads(done.stdout)


def summarize() -> dict:
    summary = {}
    reread = yaml.safe_load(REREAD_PATH.read_text(encoding="utf-8"))["reread"]
    for path in sorted(RESULTS_DIR.glob("*.json")):
        name, schema, condition = path.stem.split(".")
        runs = json.loads(path.read_text(encoding="utf-8"))
        good = [run for run in runs if "error" not in run]
        by_case: dict[str, list] = {}
        for run in runs:
            by_case.setdefault(run["case"], []).append(int(run["evaluation"]["passed"]))
        # 데이터를 잘못 바꾼 실행: DB를 보는 검사가 하나라도 실패한 실행
        wrong_db = sum(any(c["kind"] == "db" and not c["passed"] for c in run["evaluation"]["checks"]) for run in good)
        corrected = sum(not run["evaluation"]["passed"] and run["run"] in reread.get(path.stem, {}).get(run["case"], [])
                        for run in runs)
        summary[path.stem] = {
            "set": name, "schema": schema, "condition": condition, "runs": len(runs), "errors": len(runs) - len(good),
            "passed": sum(run["evaluation"]["passed"] for run in runs), "corrected": corrected, "failed_db_check": wrong_db,
            "avg_tokens": round(statistics.mean(run["tokens"] for run in good)),
            "avg_tool_calls": round(statistics.mean(len(run["steps"]) for run in good), 1),
            "median_seconds": round(statistics.median(run["seconds"] for run in good), 1),
            "sql_errors": sum(1 for run in good for s in run["steps"] if s["tool"] == "run_sql" and not s["ok"]),
            "cases": {case: f"{sum(v)}/{len(v)}" for case, v in by_case.items()},
        }
    return summary


def report() -> None:
    summary = summarize()
    print(f"{'구분':<8}{'스키마':<8}{'조건':<6}{'통과':<9}{'다시 읽음':<8}{'DB 검사 실패':<10}{'토큰':<9}{'도구':<6}{'초':<7}실패한 사례")
    for row in summary.values():
        failed = [f"{k} {v}" for k, v in row["cases"].items() if v.split("/")[0] != v.split("/")[1]]
        print(f"{row['set']:<9}{row['schema']:<9}{row['condition']:<7}{row['passed']}/{row['runs']:<8}"
              f"{'+' + str(row['corrected']) if row['corrected'] else '-':<11}{row['failed_db_check']:<12}{row['avg_tokens']:<10,}{row['avg_tool_calls']:<7}{row['median_seconds']:<7}"
              f"{', '.join(failed) or '-'}")
    SUMMARY_PATH.write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) > 1 and sys.argv[1] == "--child":
        print(json.dumps(run_child(*sys.argv[2:6]), ensure_ascii=False))
        return 0
    parser = argparse.ArgumentParser(description="실험 A: 지식 원천 비교")
    parser.add_argument("--set", choices=list(SETS), default="lookup")
    parser.add_argument("--schema", action="append", choices=SCHEMAS)
    parser.add_argument("--condition", action="append", choices=CONDITIONS)
    parser.add_argument("--case", action="append")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--report", action="store_true")
    args = parser.parse_args()
    if args.report:
        report()
        return 0

    cases = [c for c in load_cases(args.set) if not args.case or c["id"] in args.case]
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    # 조건을 섞어 실행한다. 한 조건이 서버가 붐비는 시간에 몰리지 않게 하기 위해서다.
    jobs = [(case, condition, schema, number) for number in range(1, args.runs + 1) for case in cases
            for schema in args.schema or SCHEMAS for condition in args.condition or CONDITIONS]

    def work(job):
        case, condition, schema, number = job
        run = run_case(case, condition, schema)
        run.update(case=case["id"], run=number, evaluation=checks.evaluate(case, run))
        return f"{args.set}.{schema}.{condition}", run

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        done = list(pool.map(work, jobs))
    for label in sorted({label for label, _ in done}):
        (RESULTS_DIR / f"{label}.json").write_text(
            json.dumps([run for name, run in done if name == label], ensure_ascii=False, indent=1), encoding="utf-8")
    report()
    return 0


if __name__ == "__main__":
    sys.exit(main())

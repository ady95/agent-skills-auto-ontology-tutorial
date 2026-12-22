"""평가 사례를 반복 실행하고 성공 조건을 자동으로 판정한다.

사용:
    python -m evaluation.run_eval                       # 전체 사례, 사례당 5회
    python -m evaluation.run_eval --case N04 --runs 3
    python -m evaluation.run_eval --category boundary
    python -m evaluation.run_eval --label after-fix --variant reservation-aware
    python -m evaluation.run_eval --recheck v3.0-baseline   # 저장된 실행을 지금의 성공 조건으로 다시 판정

결과는 evaluation/results/<label>.json(전체)과 <label>.summary.json(요약)에 저장한다.
"""

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

from evaluation import checks, runner

PROJECT_DIR = Path(__file__).resolve().parent.parent
CASES_PATH = PROJECT_DIR / "datasets" / "evaluations" / "cases.yaml"
RESULTS_DIR = Path(__file__).resolve().parent / "results"


def load_cases(path: Path = CASES_PATH) -> list[dict]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))["cases"]


def summarize(results: list[dict]) -> dict:
    """사례별·검사별 통과 횟수. 회귀 테스트는 이 요약끼리 비교한다."""
    summary = {}
    for item in results:
        runs = item["runs"]
        per_check: dict[str, int] = {}
        for run in runs:
            for check in run["evaluation"]["checks"]:
                per_check[check["name"]] = per_check.get(check["name"], 0) + int(check["passed"])
        summary[item["case"]["id"]] = {
            "category": item["case"]["category"],
            "title": item["case"]["title"],
            "runs": len(runs),
            "passed": sum(int(run["evaluation"]["passed"]) for run in runs),
            "checks": per_check,
            "avg_tokens": round(sum(run.get("tokens", 0) for run in runs) / len(runs)),
        }
    return summary


def print_table(summary: dict) -> None:
    print(f"{'사례':<5}{'분류':<11}{'통과':<7}실패한 검사 (통과 횟수/실행 횟수)")
    for case_id, row in summary.items():
        failed = [f"{name} {count}/{row['runs']}" for name, count in row["checks"].items() if count < row["runs"]]
        print(f"{case_id:<5}{row['category']:<11}{row['passed']}/{row['runs']:<5}{', '.join(failed) or '-'}")
    total_runs = sum(row["runs"] for row in summary.values())
    total_passed = sum(row["passed"] for row in summary.values())
    stable = sum(1 for row in summary.values() if row["passed"] == row["runs"])
    print(f"\n실행 {total_runs}회 중 {total_passed}회 통과 / 사례 {len(summary)}개 중 {stable}개가 모든 실행에서 통과")


def recheck(label: str, cases: dict) -> int:
    """성공 조건을 고쳤을 때 쓴다. 판정이 결정적이므로 실행 결과를 다시 만들 필요가 없다."""
    path = RESULTS_DIR / f"{label}.json"
    results = json.loads(path.read_text(encoding="utf-8"))
    for item in results:
        item["case"] = cases[item["case"]["id"]]
        for run in item["runs"]:
            run["evaluation"] = checks.evaluate(item["case"], run)
    summary = summarize(results)
    print_table(summary)
    path.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    (RESULTS_DIR / f"{label}.summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="에이전트 자동 평가")
    parser.add_argument("--case", action="append", help="실행할 사례 ID (여러 번 지정 가능)")
    parser.add_argument("--category", choices=["normal", "exception", "boundary"])
    parser.add_argument("--cases", metavar="FILE", help="기준 사례 대신 실행할 사례 파일 (형식은 cases.yaml과 같다)")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--label", default="latest", help="결과 파일 이름")
    parser.add_argument("--variant", help="skills/business 대신 평가할 Skill 변형 이름")
    parser.add_argument("--skills-dir", help="평가할 Skill 묶음의 폴더. 예: skills/ontology-based (v4.0)")
    parser.add_argument("--agent", choices=["skills", "ontology", "ontology-sql"], default="skills",
                        help="ontology는 온톨로지 조회 도구를 함께 가진 에이전트, ontology-sql은 retrieve 없이 "
                             "테이블 이름만 받는 비교용 설정이다 (v4.0)")
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--recheck", metavar="LABEL",
                        help="에이전트를 다시 실행하지 않고 저장된 결과에 성공 조건만 다시 적용한다")
    args = parser.parse_args()

    cases = load_cases(Path(args.cases).resolve()) if args.cases else load_cases()
    if args.recheck:
        return recheck(args.recheck, {case["id"]: case for case in cases})
    if args.case:
        cases = [c for c in cases if c["id"] in args.case]
    if args.category:
        cases = [c for c in cases if c["category"] == args.category]

    skills_dir = None
    if args.variant:
        from evaluation import variants

        skills_dir = str(variants.build(args.variant))

    if args.skills_dir:
        skills_dir = str((PROJECT_DIR / args.skills_dir).resolve())
    jobs = [(case, index) for case in cases for index in range(1, args.runs + 1)]

    def work(job):
        case, index = job
        run = runner.run_case(case, skills_dir, args.agent)
        run["run"] = index
        run["evaluation"] = checks.evaluate(case, run)
        return case["id"], run

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        done = list(pool.map(work, jobs))

    results = [{"case": case, "runs": [run for case_id, run in done if case_id == case["id"]]} for case in cases]
    summary = summarize(results)
    print_table(summary)

    RESULTS_DIR.mkdir(exist_ok=True)
    (RESULTS_DIR / f"{args.label}.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    (RESULTS_DIR / f"{args.label}.summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"결과 저장: evaluation/results/{args.label}.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())

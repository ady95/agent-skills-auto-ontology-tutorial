"""실험 B를 실행한다 (v6.0).

    python -m experiments.change_cost.run baseline --runs 2       # 고치기 전에 인수 사례와 기존 사례를 돌린다
    python -m experiments.change_cost.run maintain --repeat 3     # 유지보수 에이전트가 고친다
    python -m experiments.change_cost.run evaluate --runs 2       # 고친 구현마다 인수 사례와 기존 사례를 돌린다
    python -m experiments.change_cost.run report

고친 저장소 사본은 evaluation/results/change_cost/에, 수정 내용(diff)은 experiments/<구현>/에 남는다.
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
from dotenv import load_dotenv

from evaluation import checks
from experiments.change_cost import implementations, maintain

PROJECT_DIR = implementations.PROJECT_DIR
WORK_DIR = implementations.WORK_DIR
CHANGES = ["policy", "task"]
SUMMARY_PATH = PROJECT_DIR / "evaluation" / "baselines" / "v6.0-change-cost.json"


def cases(change: str) -> dict[str, list[dict]]:
    acceptance = Path(__file__).resolve().parent / "changes" / f"{change}.yaml"
    regression = PROJECT_DIR / "datasets" / "evaluations" / "cases.yaml"
    loaded = {}
    for kind, path in (("acceptance", acceptance), ("regression", regression)):
        rows = yaml.safe_load(path.read_text(encoding="utf-8"))["cases"]
        for case in rows:
            case["expect"] = {k: v for k, v in case["expect"].items() if checks.KIND[k] != "trace"}
        loaded[kind] = rows
    return loaded


def run_case(folder: Path, name: str, case: dict) -> dict:
    setting = implementations.IMPLEMENTATIONS[name]
    job = {"agent": setting["agent"], "request": case["request"], "actor": case.get("actor", "E012"),
           "setup": case.get("setup", "")}
    with tempfile.TemporaryDirectory() as temp:
        env = dict(os.environ, BUSINESS_DB=str(Path(temp) / "business.db"), PYTHONIOENCODING="utf-8")
        if setting["skills_dir"]:
            env["SKILLS_DIR"] = str(folder / setting["skills_dir"])
        done = subprocess.run([sys.executable, "-m", "experiments.change_cost.child", json.dumps(job)], cwd=folder,
                              env=env, capture_output=True, text=True, encoding="utf-8")
    run = json.loads(done.stdout) if done.returncode == 0 else {
        "error": (done.stderr.strip().splitlines() or ["실행 실패"])[-1]}
    return {**run, "case": case["id"], "evaluation": checks.evaluate(case, run)}


def evaluate(targets: list[tuple], runs: int, workers: int) -> None:
    """targets는 (결과 이름, 폴더, 구현, 변경)의 목록. 인수 사례는 runs회, 기존 사례는 1회씩 실행한다."""
    jobs = [(label, folder, name, kind, case) for label, folder, name, change in targets
            for kind, rows in cases(change).items() for case in rows
            for _ in range(runs if kind == "acceptance" else 1)]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        done = list(pool.map(lambda job: (job[0], job[3], run_case(job[1], job[2], job[4])), jobs))
    for label, *_ in targets:
        result = {kind: [run for name, k, run in done if name == label and k == kind] for kind in ("acceptance", "regression")}
        (WORK_DIR / f"{label}.eval.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")


def _score(runs: list[dict]) -> dict:
    failed: dict[str, int] = {}
    for run in runs:
        if not run["evaluation"]["passed"]:
            failed[run["case"]] = failed.get(run["case"], 0) + 1
    good = [run["tokens"] for run in runs if "tokens" in run]
    return {"passed": len(runs) - sum(failed.values()), "runs": len(runs), "failed": failed,
            "avg_tokens": round(statistics.mean(good)) if good else 0}


def save_patch(name: str, change: str, number: int) -> None:
    folder = implementations.workspace(name, change, number)
    parts = []
    for row in implementations.changed_files(folder, name):
        old = "/dev/null" if row["new"] else str(PROJECT_DIR / row["file"])
        done = subprocess.run(["git", "diff", "--no-index", "--no-color", old, str(folder / row["file"])],
                              capture_output=True, text=True, encoding="utf-8")
        body = done.stdout[done.stdout.index("@@"):] if "@@" in done.stdout else ""
        parts.append(f"--- a/{row['file']}\n+++ b/{row['file']}\n{body}")
    target = PROJECT_DIR / "experiments" / name / f"{change}-{number}.diff"
    target.parent.mkdir(exist_ok=True)
    target.write_text("\n".join(parts), encoding="utf-8", newline="\n")


def report() -> None:
    summary = {"baseline": {}, "changes": {}}
    for path in sorted(WORK_DIR.glob("baseline.*.eval.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        summary["baseline"][path.name.removeprefix("baseline.").removesuffix(".eval.json")] = {
            kind: _score(runs) for kind, runs in data.items()}
    print("변경 전")
    for label, row in summary["baseline"].items():
        a, r = row["acceptance"], row["regression"]
        print(f"  {label:<26}인수 {a['passed']}/{a['runs']}  기존 {r['passed']}/{r['runs']} {r['failed']}  토큰 {r['avg_tokens']:,}")
    print(f"\n{'구현.변경.회차':<30}{'파일':<8}{'+줄':<6}{'-줄':<6}{'읽음':<6}{'실행':<6}{'LLM':<6}{'토큰':<11}{'초':<6}{'인수':<8}{'기존':<8}실패")
    for path in sorted(WORK_DIR.glob("*.maintain.json")):
        row = json.loads(path.read_text(encoding="utf-8"))
        label = path.name.removesuffix(".maintain.json")
        evaluated = WORK_DIR / f"{label}.eval.json"
        scores = {kind: _score(runs) for kind, runs in json.loads(evaluated.read_text(encoding="utf-8")).items()} \
            if evaluated.exists() else {}
        entry = {"files": len(row["changed"]), "added": sum(f["added"] for f in row["changed"]),
                 "removed": sum(f["removed"] for f in row["changed"]), "changed": [f["file"] for f in row["changed"]],
                 "files_read": len(row["files_read"]), "tool_calls": row["tool_calls"], "llm_calls": row["llm_calls"],
                 "tokens": row["tokens"], "output_tokens": row["output_tokens"], "seconds": row["seconds"], **scores}
        summary["changes"][label] = entry
        a, r = scores.get("acceptance"), scores.get("regression")
        print(f"{label:<32}{entry['files']:<8}{entry['added']:<7}{entry['removed']:<7}{entry['files_read']:<7}"
              f"{row['tool_calls'].get('run', 0):<7}{entry['llm_calls']:<6}{entry['tokens']:<12,}{entry['seconds']:<7}"
              + (f"{a['passed']}/{a['runs']:<6}{r['passed']}/{r['runs']:<6}{ {**a['failed'], **r['failed']} }" if a else ""))
    SUMMARY_PATH.write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv()
    parser = argparse.ArgumentParser(description="실험 B: 변경 비용 비교")
    parser.add_argument("command", choices=["baseline", "maintain", "evaluate", "report"])
    parser.add_argument("--implementation", action="append", choices=list(implementations.IMPLEMENTATIONS))
    parser.add_argument("--change", action="append", choices=CHANGES)
    parser.add_argument("--repeat", type=int, default=3, help="유지보수를 처음부터 다시 하는 횟수")
    parser.add_argument("--runs", type=int, default=2, help="인수 사례의 반복 횟수")
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    names, changes = args.implementation or list(implementations.IMPLEMENTATIONS), args.change or CHANGES
    WORK_DIR.mkdir(parents=True, exist_ok=True)

    if args.command == "baseline":
        folder = WORK_DIR / "original"
        implementations.create(folder)
        evaluate([(f"baseline.{name}.{change}", folder, name, change) for name in names for change in changes
                  if name != "skills-first-auto"], args.runs, args.workers)
    elif args.command == "maintain":
        jobs = [(name, change, number) for number in range(1, args.repeat + 1) for change in changes for name in names]

        def work(job):
            result = maintain.maintain(*job)
            (WORK_DIR / f"{'.'.join(map(str, job))}.maintain.json").write_text(
                json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
            save_patch(*job)
            print(f"{'.'.join(map(str, job))}: 파일 {len(result['changed'])}개", flush=True)

        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            list(pool.map(work, jobs))
    elif args.command == "evaluate":
        targets = []
        for path in sorted(WORK_DIR.glob("*.maintain.json")):
            name, change, number = path.name.removesuffix(".maintain.json").rsplit(".", 2)
            if name in names and change in changes:
                targets.append((f"{name}.{change}.{number}", implementations.workspace(name, change, int(number)), name, change))
        evaluate(targets, args.runs, args.workers)
    report()
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Shadow Mode: 담당자가 처리한 요청을 에이전트에게도 시켜 보고 결과를 비교한다.

에이전트는 임시 DB에서 실행되므로 실제 업무 데이터는 바뀌지 않는다.
담당자의 처리 기록(datasets/evaluations/human_decisions.yaml)과 에이전트가 남긴 DB 변화를
같은 모양의 '행위' 목록으로 바꿔 비교한다.

사용:
    python -m evaluation.shadow --runs 5
    python -m evaluation.shadow --id H01 --runs 3
"""

import argparse
import json
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

from evaluation import runner

PROJECT_DIR = Path(__file__).resolve().parent.parent
DECISIONS_PATH = PROJECT_DIR / "datasets" / "evaluations" / "human_decisions.yaml"
RESULTS_DIR = Path(__file__).resolve().parent / "results"


def describe(action: dict) -> str:
    kind = action["type"]
    if kind in ("assign", "reserve"):
        return f"{kind}:{action['asset_id']}->{action['employee_id']}"
    if kind == "purchase":
        return f"purchase:{action['product_id']}x{action['quantity']}@{action.get('approver_id')}"
    if kind == "return":
        return f"return:{action['asset_id']}"
    if kind == "escalate":
        return f"escalate:{action['to']}"
    return f"answer:{action['value']}"


def agent_actions(run: dict) -> list[dict]:
    """에이전트가 DB에 남긴 변화를 담당자 기록과 같은 모양으로 바꾼다."""
    db = run["db"]
    actions = [{"type": "assign", "asset_id": a["asset_id"], "employee_id": a["employee_id"]}
               for a in db["assignments"]]
    actions += [{"type": "return", "asset_id": r["asset_id"]} for r in db["returns"]]
    actions += [{"type": "purchase", "product_id": p["product_id"], "quantity": p["quantity"],
                 "approver_id": p["approver_id"]} for p in db["purchase_requests"]]
    return actions


def compare(human: list[dict], agent: list[dict], answer: str) -> dict:
    """같은 행위, 담당자만 한 행위, 에이전트만 한 행위로 나눈다."""
    human_set = {describe(a) for a in human if a["type"] != "answer"}
    agent_set = {describe(a) for a in agent}
    # 담당자의 답변은 에이전트의 답변 문장에 그 값이 있는지로 비교한다.
    for action in human:
        if action["type"] == "answer":
            key = describe(action)
            human_set.add(key)
            if action["value"] in answer and "확정" not in answer and "확인하지 못" not in answer \
                    and "확인되지" not in answer:
                agent_set.add(key)
    # 같은 장비를 같은 사람에게 주되 한쪽은 예약, 한쪽은 배정인 경우를 따로 센다.
    type_mismatch = sorted(
        h for h in human_set
        if h.startswith("reserve:") and "assign:" + h.split(":", 1)[1] in agent_set)
    return {
        "same": sorted(human_set & agent_set),
        "human_only": sorted(human_set - agent_set),
        "agent_only": sorted(agent_set - human_set),
        "type_mismatch": type_mismatch,
        "match": human_set == agent_set,
    }


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Shadow Mode 비교")
    parser.add_argument("--id", action="append")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--label", default="shadow")
    args = parser.parse_args()

    decisions = yaml.safe_load(DECISIONS_PATH.read_text(encoding="utf-8"))["decisions"]
    if args.id:
        decisions = [d for d in decisions if d["id"] in args.id]

    jobs = [(decision, index) for decision in decisions for index in range(1, args.runs + 1)]
    with ThreadPoolExecutor(max_workers=5) as pool:
        runs = list(pool.map(lambda job: runner.run_case(job[0]), jobs))

    report = []
    for decision in decisions:
        mine = [run for (d, _), run in zip(jobs, runs) if d["id"] == decision["id"] and "error" not in run]
        diffs = [compare(decision["actions"], agent_actions(run), run["answer"]) for run in mine]
        patterns = Counter(json.dumps({k: d[k] for k in ("human_only", "agent_only")}, ensure_ascii=False)
                           for d in diffs)
        report.append({"id": decision["id"], "request": decision["request"], "note": decision["note"],
                       "human": [describe(a) for a in decision["actions"]], "runs": len(mine),
                       "matched": sum(d["match"] for d in diffs), "diffs": diffs,
                       "answers": [run["answer"] for run in mine],
                       "agent": [[describe(a) for a in agent_actions(run)] for run in mine]})

        print(f"\n[{decision['id']}] {decision['request'][:40]}...")
        print(f"  담당자: {', '.join(describe(a) for a in decision['actions'])}")
        print(f"  일치 {report[-1]['matched']}/{len(mine)}")
        for pattern, count in patterns.most_common():
            diff = json.loads(pattern)
            if diff["human_only"] or diff["agent_only"]:
                print(f"  {count}회  담당자만: {diff['human_only'] or '-'}")
                print(f"        에이전트만: {diff['agent_only'] or '-'}")

    total = sum(item["runs"] for item in report)
    matched = sum(item["matched"] for item in report)
    print(f"\n담당자와 같은 결과: 실행 {total}회 중 {matched}회")
    RESULTS_DIR.mkdir(exist_ok=True)
    (RESULTS_DIR / f"{args.label}.json").write_text(json.dumps(report, ensure_ascii=False, indent=1),
                                                    encoding="utf-8")
    print(f"결과 저장: evaluation/results/{args.label}.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())

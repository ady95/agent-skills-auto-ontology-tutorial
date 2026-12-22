"""같은 요청을 여러 번 실행하고, 답변이 아니라 DB에 남은 결과를 모아 본다.

사용:
    python -m agents.prompt_agent.trials "요청 내용" --runs 5 --prompt basic

실행할 때마다 임시 폴더에 새 업무 DB를 만들기 때문에 실습용 DB는 바뀌지 않는다.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent.parent


def db_changes() -> dict:
    """초기 데이터 이후에 생긴 배정과 구매 요청을 조회한다."""
    from business_system import db

    conn = db.connect()
    try:
        assignments = conn.execute(
            """
            SELECT s.asset_id, s.employee_id, a.status,
                   EXISTS (SELECT 1 FROM reservations AS r
                           WHERE r.asset_id = s.asset_id AND r.status = 'ACTIVE') AS reserved
            FROM asset_assignments AS s JOIN assets AS a ON a.asset_id = s.asset_id
            WHERE s.assignment_id > 'AS-0019' ORDER BY s.asset_id
            """
        ).fetchall()
        requests = conn.execute(
            "SELECT product_id, quantity, total_amount, status, requester_id, approver_id "
            "FROM purchase_requests WHERE request_id > 'PR-2027-0003' ORDER BY request_id"
        ).fetchall()
    finally:
        conn.close()
    return {"assignments": [dict(row) for row in assignments],
            "purchase_requests": [dict(row) for row in requests]}


def run_once(request: str, actor_id: str, prompt: str, agent: str = "prompt") -> dict:
    """새 DB에서 에이전트를 한 번 실행한다. (자식 프로세스에서 호출된다)"""
    import importlib

    from business_system.init_db import init_db

    run_agent = importlib.import_module(f"agents.{agent}_agent.agent").run_agent

    init_db()
    outcome = run_agent(request, actor_id=actor_id, prompt=prompt)
    outcome["tools"] = [step["tool"] for step in outcome["steps"]]
    outcome.update(db_changes())
    return outcome


def run_in_subprocess(index: int, args: argparse.Namespace) -> dict:
    with tempfile.TemporaryDirectory() as folder:
        env = dict(os.environ, BUSINESS_DB=str(Path(folder) / "business.db"), PYTHONIOENCODING="utf-8")
        command = [sys.executable, "-m", "agents.prompt_agent.trials", args.request,
                   "--actor", args.actor, "--prompt", args.prompt, "--agent", args.agent, "--child"]
        done = subprocess.run(command, cwd=PROJECT_DIR, env=env, capture_output=True,
                              text=True, encoding="utf-8")
    if done.returncode != 0:
        return {"run": index, "error": done.stderr.strip().splitlines()[-1]}
    return {"run": index, **json.loads(done.stdout)}


def main(agent: str = "prompt") -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="에이전트 반복 실행")
    parser.add_argument("request")
    parser.add_argument("--actor", default="E012")
    parser.add_argument("--prompt", default="basic", choices=["basic", "policy"])
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--save", help="전체 결과를 저장할 JSON 파일 경로")
    parser.add_argument("--agent", default=agent, choices=["prompt", "skills"], help=argparse.SUPPRESS)
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.child:
        print(json.dumps(run_once(args.request, args.actor, args.prompt, args.agent), ensure_ascii=False))
        return 0

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(lambda index: run_in_subprocess(index, args), range(1, args.runs + 1)))

    for result in results:
        if "error" in result:
            print(f"[{result['run']}] 오류: {result['error']}")
            continue
        assigned = [
            a["asset_id"] + ("(예약)" if a["reserved"] else "") + ("(" + a["status"] + ")" if a["status"] != "NORMAL" else "")
            for a in result["assignments"]
        ]
        requested = [f"{r['product_id']} x{r['quantity']} {r['status']}" for r in result["purchase_requests"]]
        print(f"[{result['run']}] 도구 {len(result['tools'])}회 | 배정 {assigned or '없음'} | 구매 요청 {requested or '없음'}")
    if args.save:
        Path(args.save).write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

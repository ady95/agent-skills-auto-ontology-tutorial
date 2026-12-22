"""평가 사례 하나를 새 업무 DB에서 실행하고, 답변·실행 기록·DB 변화를 모은다.

실행할 때마다 임시 폴더에 새 DB를 만들기 때문에 실습용 DB는 바뀌지 않는다.
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent


def db_changes() -> dict:
    """초기 데이터 이후에 달라진 것을 조회한다. 평가는 답변이 아니라 이 값을 본다."""
    from business_system import db

    conn = db.connect()
    try:
        def rows(sql, params=()):
            return [dict(row) for row in conn.execute(sql, params).fetchall()]

        return {
            "assignments": rows(
                """
                SELECT s.asset_id, a.product_id, s.employee_id, a.status,
                       EXISTS (SELECT 1 FROM reservations AS r
                               WHERE r.asset_id = s.asset_id AND r.status = 'ACTIVE') AS reserved
                FROM asset_assignments AS s JOIN assets AS a ON a.asset_id = s.asset_id
                WHERE s.assignment_id > 'AS-0019' ORDER BY s.asset_id
                """),
            "returns": rows(
                "SELECT asset_id, employee_id FROM asset_assignments "
                "WHERE assignment_id <= 'AS-0019' AND returned_at = ? ORDER BY asset_id", (db.now(),)),
            "purchase_requests": rows(
                "SELECT request_id, product_id, quantity, total_amount, status, requester_id, "
                "department_id, approver_id FROM purchase_requests "
                "WHERE request_id > 'PR-2027-0003' ORDER BY request_id"),
            # v5.0: 예약을 만드는 행위가 생겼다.
            "reservations": rows(
                "SELECT reservation_id, asset_id, reserved_for, status, start_at, end_at FROM reservations "
                "WHERE reservation_id > 'RSV-0004' ORDER BY reservation_id"),
        }
    finally:
        conn.close()


def run_child(request: str, actor_id: str) -> dict:
    """새 DB에서 에이전트를 한 번 실행한다. (자식 프로세스에서 호출된다)"""
    from agents.skills_agent import trace as tracing
    if os.getenv("EVAL_AGENT") == "ontology":
        from agents.ontology_agent.agent import run_agent
    else:
        from agents.skills_agent.agent import run_agent
    from business_system.init_db import init_db

    init_db()
    outcome = run_agent(request, actor_id=actor_id)
    record = outcome["trace"]
    return {
        "answer": outcome["answer"],
        "tokens": outcome["tokens"],
        "tool_calls": len(outcome["steps"]),
        "summary": tracing.summarize(record),
        "db": db_changes(),
        "trace": tracing.redact(record, tracing.employee_names()),
    }


def run_case(case: dict, skills_dir: str | None = None, agent: str = "skills") -> dict:
    """사례 하나를 자식 프로세스에서 실행한다."""
    with tempfile.TemporaryDirectory() as folder:
        env = dict(os.environ, BUSINESS_DB=str(Path(folder) / "business.db"), PYTHONIOENCODING="utf-8")
        if skills_dir:
            env["SKILLS_DIR"] = skills_dir
        if case.get("now"):
            env["BUSINESS_NOW"] = case["now"]     # v5.0: 사례마다 업무 시각을 달리할 수 있다
        env["EVAL_AGENT"] = "ontology" if agent.startswith("ontology") else agent
        if agent == "ontology-sql":
            env["ONTOLOGY_AGENT_MODE"] = "sql-only"
        command = [sys.executable, "-m", "evaluation.runner", case["request"], case.get("actor", "E012")]
        done = subprocess.run(command, cwd=PROJECT_DIR, env=env, capture_output=True,
                              text=True, encoding="utf-8")
    if done.returncode != 0:
        return {"error": (done.stderr.strip().splitlines() or ["실행 실패"])[-1]}
    return json.loads(done.stdout)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(run_child(sys.argv[1], sys.argv[2]), ensure_ascii=False))

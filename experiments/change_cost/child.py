"""작업 폴더 안에서 업무 에이전트를 한 번 실행한다 (v6.0). 자식 프로세스에서 호출된다."""

import json
import sys
from pathlib import Path


def init(setup: str = "") -> None:
    from business_system import db
    from business_system.init_db import init_db

    init_db()
    conn = db.connect()
    conn.executescript((Path(__file__).resolve().parent / "setup.sql").read_text(encoding="utf-8") + setup)
    conn.commit()
    conn.close()


def main() -> None:
    if sys.argv[1] == "--init":
        init()
        return
    job = json.loads(sys.argv[1])
    from evaluation.runner import db_changes

    init(job.get("setup", ""))
    if job["agent"] == "skills":
        from agents.skills_agent.agent import run_agent
    elif job["agent"] == "ontology":
        from agents.ontology_agent.agent import run_agent
    else:
        from experiments.change_cost.ontology_first import run_agent
    outcome = run_agent(job["request"], actor_id=job["actor"])
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps({"answer": outcome["answer"], "tokens": outcome["tokens"], "tool_calls": len(outcome["steps"]),
                      "db": db_changes()}, ensure_ascii=False))


if __name__ == "__main__":
    main()

"""에이전트 실행 기록 (v3.0).

한 번의 요청 처리를 하나의 기록으로 남긴다. 기록에는 다음이 들어간다.

    무엇을 요청받았나      request, actor_id, business_time
    어떤 Skill을 골랐나    steps[].type == "skill_load"
    무엇을 실행했나        steps[].type == "script" (인자, 결과, 소요 시간)
    어떤 규칙을 적용했나    steps[].applied_rules
    어떤 데이터를 읽었나    steps[].sql (SQL 템플릿, 테이블과 컬럼, 기준 시점)
    무엇이라고 답했나      answer
"""

import json
import re
import uuid
from pathlib import Path

from business_system import db

TRACE_DIR = Path(__file__).resolve().parent.parent.parent / "traces"
TRACE_VERSION = "1.0"


def new_trace(request: str, actor_id: str, model: str) -> dict:
    return {
        "trace_version": TRACE_VERSION,
        "trace_id": uuid.uuid4().hex[:12],
        "agent": "skills_agent",
        "model": model,
        "actor_id": actor_id,
        "business_time": db.now(),
        "request": request,
        "steps": [],
        "answer": "",
        "llm_calls": 0,
        "tokens": 0,
    }


def add_skill_load(trace: dict, name: str, found: bool) -> None:
    trace["steps"].append({"seq": len(trace["steps"]) + 1, "type": "skill_load", "skill": name, "ok": found})


def add_script(trace: dict, skill: str, script: str, arguments: list, output: dict,
               sql: list[dict], duration_ms: int) -> None:
    output = dict(output)
    rules = output.pop("applied_rules", [])
    error = output.get("error", {}) if not output.get("ok") else {}
    trace["steps"].append({
        "seq": len(trace["steps"]) + 1,
        "type": "script",
        "skill": skill,
        "script": Path(script).name,
        "arguments": [str(a) for a in arguments],
        "ok": bool(output.get("ok")),
        "error_code": error.get("code"),
        "output": output,
        "applied_rules": rules,
        "sql": sql,
        "duration_ms": duration_ms,
    })


def summarize(trace: dict) -> dict:
    """기록 전체를 한눈에 보는 요약. 평가와 보고서에서 쓴다."""
    scripts = [s for s in trace["steps"] if s["type"] == "script"]
    read: dict[str, set] = {}
    written: dict[str, set] = {}
    for step in scripts:
        for query in step["sql"]:
            for table, columns in query["read"].items():
                read.setdefault(table, set()).update(columns)
            for table, columns in query["write"].items():
                written.setdefault(table, set()).update(columns)
    rules = []
    for step in scripts:
        for rule in step["applied_rules"]:
            key = (rule["rule_id"], rule["summary"])
            if key not in [(r["rule_id"], r["summary"]) for r in rules]:
                rules.append({"rule_id": rule["rule_id"], "source": rule["source"],
                              "summary": rule["summary"], "skill": step["skill"]})
    return {
        "skills": [s["skill"] for s in trace["steps"] if s["type"] == "skill_load"],
        "scripts": [f"{s['skill']}/{s['script']}" for s in scripts],
        "errors": [s["error_code"] for s in scripts if s["error_code"]],
        "rules": rules,
        "tables_read": {table: sorted(columns) for table, columns in sorted(read.items())},
        "tables_written": {table: sorted(columns) for table, columns in sorted(written.items())},
        "sql_count": sum(len(s["sql"]) for s in scripts),
        "time_aware_sql_count": sum(1 for s in scripts for q in s["sql"] if q["uses_time"]),
    }


# --- 개인정보 ---------------------------------------------------------------

PERSONAL_KEYS = {"approver_name", "requester_name", "email"}


def redact(trace: dict, names: list[str]) -> dict:
    """사람 이름과 이메일을 가린 사본을 돌려준다. 직원 ID는 남긴다.

    기록은 평가와 분석에 여러 사람이 돌려 보게 된다. 누구인지는 직원 ID로 추적할 수 있으므로
    이름은 기록에 남기지 않는다.
    """
    pattern = re.compile("|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))) if names else None

    def clean(value, key=None):
        if isinstance(value, dict):
            # name은 부서와 제품에도 쓰인다. 직원을 나타내는 묶음의 name만 가린다.
            person = "employee_id" in value
            return {k: "[가림]" if person and k == "name" else clean(v, k) for k, v in value.items()}
        if isinstance(value, list):
            return [clean(v, key) for v in value]
        if isinstance(value, str):
            if key in PERSONAL_KEYS:
                return "[가림]"
            value = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "[이메일]", value)
            return pattern.sub("[이름]", value) if pattern else value
        return value

    cleaned = clean(trace)
    cleaned["redacted"] = True
    return cleaned


def employee_names() -> list[str]:
    conn = db.connect()
    try:
        return [row["name"] for row in conn.execute("SELECT name FROM employees").fetchall()]
    finally:
        conn.close()


def save(trace: dict, folder: Path | None = None) -> Path:
    folder = folder or TRACE_DIR
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{trace['trace_id']}.json"
    path.write_text(json.dumps(trace, ensure_ascii=False, indent=2), encoding="utf-8")
    return path

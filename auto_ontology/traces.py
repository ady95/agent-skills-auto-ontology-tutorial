"""분석에 쓰는 실행 기록을 읽는다.

기본값은 저장소에 들어 있는 v3.0 기준 평가의 실행 기록 105건이다 (datasets/traces/v3.0-baseline.json.gz).
직접 실행한 평가 결과를 쓰려면 이름을 준다: load("latest") → evaluation/results/latest.json
"""

import gzip
import json
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
ARCHIVE = PROJECT_DIR / "datasets" / "traces" / "v3.0-baseline.json.gz"
RESULTS_DIR = PROJECT_DIR / "evaluation" / "results"


def load(label: str | None = None) -> list[dict]:
    """실행 한 건마다 {case_id, category, run, trace, db, passed}를 돌려준다."""
    if label:
        results = json.loads((RESULTS_DIR / f"{label}.json").read_text(encoding="utf-8"))
        return [{"case_id": item["case"]["id"], "category": item["case"]["category"], "run": run["run"],
                 "trace": run["trace"], "db": run["db"], "passed": run["evaluation"]["passed"]}
                for item in results for run in item["runs"] if "error" not in run]
    with gzip.open(ARCHIVE, "rt", encoding="utf-8") as archive:
        return json.load(archive)


def scripts(record: dict) -> list[dict]:
    """실행 기록에서 스크립트 단계만 꺼낸다."""
    return [step for step in record["trace"]["steps"] if step["type"] == "script"]

"""DB의 구조와 값을 LLM에게 보여 주고 의미 모델의 초안을 만든다.

테이블 하나마다 컬럼, 키, 값의 분포를 주고 다음을 받는다.

    term         이 테이블의 행이 나타내는 업무 개념의 이름
    row_meaning  행 하나가 뜻하는 것
    columns      컬럼별 설명과 역할
    questions    데이터만으로 알 수 없어 확인이 필요한 점

두 가지 방식으로 실행해 비교한다.

    --mode catalog   연결만으로 얻을 수 있는 정보(컬럼, 키, 값)만 준다
    --mode comments  schema.sql에 적힌 주석까지 준다

이 책의 실습용 경량 구현이다. NVIDIA Auto Ontology의 Semantic Compilation과 같은 기능이 아니다.

사용:
    python -m auto_ontology.semantic_compiler --mode catalog --runs 3
    python -m auto_ontology.semantic_compiler --mode comments --runs 3 --write-draft
"""

import argparse
import collections
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml
from dotenv import load_dotenv
from openai import OpenAI

from auto_ontology import schema_analyzer
from business_system import db

PROJECT_DIR = Path(__file__).resolve().parent.parent
SCHEMA_PATH = PROJECT_DIR / "business_system" / "schema.sql"
OUTPUT_DIR = PROJECT_DIR / "knowledge"
DRAFT_PATH = PROJECT_DIR / "ontology" / "draft" / "semantic_model.yaml"
ROLES = ["식별자", "참조", "속성", "상태", "시점", "수량·금액"]

INSTRUCTION = f"""당신은 기업 데이터베이스의 의미를 정리하는 분석가입니다.
테이블 하나의 구조와 값의 분포를 보고, 이 테이블이 나타내는 업무 개념을 설명합니다.

- term은 업무 담당자가 쓸 만한 한글 이름입니다. 테이블 이름을 그대로 옮기지 않습니다.
- row_meaning에는 행 하나가 무엇을 뜻하는지 한 문장으로 씁니다.
- 컬럼마다 설명을 한 문장으로 쓰고 역할을 고릅니다. 역할은 {", ".join(ROLES)} 가운데 하나입니다.
- 주어진 정보에서 확인할 수 없는 내용은 설명에 쓰지 않고 questions에 질문으로 적습니다.
- 주어진 컬럼만 다룹니다. 없는 컬럼을 만들지 않습니다.

JSON으로만 답합니다. 형식:
{{"term": "한글 이름", "synonyms": ["다른 이름"], "row_meaning": "한 문장",
  "columns": [{{"name": "컬럼 이름", "description": "한 문장", "role": "역할"}}],
  "questions": ["확인이 필요한 점"]}}"""

# 데이터만으로 알 수 있는지 확인할 사실들. (테이블, 컬럼 또는 None, 설명에 있어야 할 단어들)
# 정답은 schema.sql의 주석에 있다. 단어 포함 여부만 보는 거친 검사다.
PROBES = [
    ("P1", "assets", "assigned_to", ["창고"], "배정자가 비어 있으면 창고 보관"),
    ("P2", "reservations", "end_at", ["제외", "미포함", "포함하지", "포함되지"], "예약 기간은 종료 시각을 제외"),
    ("P3", "employee_departments", "end_date", ["현재"], "종료일이 비어 있으면 현재 소속"),
    ("P4", "asset_assignments", "returned_at", ["사용 중", "미반납", "반납되지", "반납 전", "반납하지"], "반납 시각이 비어 있으면 사용 중"),
    ("P5", "departments", "manager_id", ["직원", "사원", "임직원"], "부서장은 직원을 가리킴 (외래 키 선언 없음)"),
    ("P6", "inventory", None, ["제품"], "재고는 제품 유형 단위의 수량"),
]

# 같은 사실을 LLM이 질문으로 되물었는지 볼 때 쓰는 단어
ASK_WORDS = {"P1": ["assigned_to"], "P2": ["종료"], "P3": ["end_date", "종료일"], "P4": ["returned_at"],
             "P5": ["manager_id"], "P6": ["단위"]}


def table_comments() -> dict[str, str]:
    """schema.sql에서 테이블별 CREATE 문과 그 앞의 주석을 그대로 꺼낸다."""
    text = SCHEMA_PATH.read_text(encoding="utf-8")
    found = {}
    for match in re.finditer(r"((?:--[^\n]*\n)*)CREATE TABLE (\w+) \((.*?)\n\);", text, re.DOTALL):
        found[match.group(2)] = (match.group(1) + f"CREATE TABLE {match.group(2)} ({match.group(3)}\n);").strip()
    return found


def describe_table(table: str, schema: dict, profiles: dict, mode: str) -> str:
    info = schema["tables"][table]
    lines = [f"테이블: {table} ({info['rows']}행)", f"기본 키: {', '.join(info['primary_key'])}"]
    for fk in info["foreign_keys"]:
        lines.append(f"외래 키: {fk['column']} → {fk['table']}.{fk['to']}")
    lines.append("컬럼:")
    for column in info["columns"]:
        entry = profiles[table][column["name"]]
        notes = [column["type"], "NOT NULL" if column["not_null"] else "NULL 허용",
                 f"서로 다른 값 {entry['distinct']}종", f"결측 {entry['nulls']}건"]
        if column["allowed"]:
            notes.append("허용 값 " + "/".join(column["allowed"]))
        if "values" in entry:
            notes.append("값 분포 " + ", ".join(f"{value}({count})" for value, count in list(entry["values"].items())[:6]))
        elif entry["min"] is not None and column["name"] not in ("name", "email"):
            notes.append(f"범위 {entry['min']} ~ {entry['max']}")
        lines.append(f"  - {column['name']}: " + "; ".join(notes))
    if mode == "comments":
        lines.append("\n원본 DDL과 주석:\n" + table_comments()[table])
    return "\n".join(lines)


def compile_table(client: OpenAI, model: str, table: str, message: str, columns: list[str]) -> dict:
    response = client.chat.completions.create(
        model=model,
        messages=[{"role": "system", "content": INSTRUCTION}, {"role": "user", "content": message}],
        response_format={"type": "json_object"},
    )
    try:
        data = json.loads(response.choices[0].message.content or "{}")
    except json.JSONDecodeError:
        data = {}
    described = [c.get("name") for c in data.get("columns", []) if isinstance(c, dict)]
    data["table"] = table
    data["missing_columns"] = [name for name in columns if name not in described]
    data["invented_columns"] = [name for name in described if name not in columns]
    data["tokens"] = response.usage.total_tokens if response.usage else 0
    return data


def probe(results: dict[str, dict]) -> dict[str, bool]:
    """PROBES의 사실이 설명에 들어 있는지 단어로 확인한다."""
    passed = {}
    for probe_id, table, column, words, _ in PROBES:
        result = results.get(table, {})
        if column:
            text = " ".join(c.get("description", "") for c in result.get("columns", []) if c.get("name") == column)
        else:
            text = result.get("row_meaning", "")
        passed[probe_id] = any(word in text for word in words)
    return passed


def build_draft(results: dict[str, dict], schema: dict, references: dict) -> dict:
    """LLM의 설명과 분석기의 관계 후보를 묶어 초안을 만든다. 모든 항목은 인증되지 않은 상태다."""
    terms = []
    for table, result in results.items():
        terms.append({
            "term": result.get("term", table), "synonyms": result.get("synonyms", []),
            "source_table": table, "row_meaning": result.get("row_meaning", ""),
            "key": schema["tables"][table]["primary_key"],
            "column_attributes": [{"column": c["name"], "description": c.get("description", ""), "role": c.get("role", "")}
                                  for c in result.get("columns", []) if c.get("name") in
                                  {col["name"] for col in schema["tables"][table]["columns"]}],
            "questions": result.get("questions", []), "certified": False,
        })
    relationships = [{"from": f"{item['table']}.{item['column']}", "to": f"{item['target']}.{item['target_key']}",
                      "basis": "declared_foreign_key" if item["declared"] else "value_inclusion",
                      "certified": False} for item in references["found"]]
    return {"generated_by": "auto_ontology.semantic_compiler (경량 구현)", "status": "draft",
            "terms": terms, "relationships": relationships, "sql_attributes": []}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="의미 모델 초안 생성")
    parser.add_argument("--mode", choices=["catalog", "comments"], default="catalog")
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--write-draft", action="store_true", help="첫 실행의 결과로 ontology/draft/semantic_model.yaml을 쓴다")
    parser.add_argument("--saved", action="store_true", help="LLM을 부르지 않고 저장된 결과의 사실 확인만 다시 한다")
    args = parser.parse_args()

    if args.saved:
        saved = json.loads((OUTPUT_DIR / f"semantic_drafts.{args.mode}.json").read_text(encoding="utf-8"))
        print(f"{'사실':<5}{'설명에 있음':<10}{'질문으로 나옴':<10}내용")
        for probe_id, table, column, _, fact in PROBES:
            described = sum(probe(run)[probe_id] for run in saved["runs"])
            asked = sum(any(word in question for word in ASK_WORDS[probe_id] for question in run[table].get("questions", []))
                        for run in saved["runs"])
            print(f"{probe_id:<7}{described}/{len(saved['runs']):<12}{asked}/{len(saved['runs']):<12}{fact}")
        return 0

    load_dotenv()
    client, model = OpenAI(timeout=180), os.environ["OPENAI_MODEL"]
    conn = db.connect()
    schema = schema_analyzer.collect(conn)
    profiles = schema_analyzer.profile(conn, schema)
    references = schema_analyzer.reference_candidates(conn, schema)
    conn.close()
    names = list(schema["tables"])

    runs, tokens = [], 0
    for number in range(1, args.runs + 1):
        def work(table):
            columns = [c["name"] for c in schema["tables"][table]["columns"]]
            return compile_table(client, model, table, describe_table(table, schema, profiles, args.mode), columns)

        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            results = {result["table"]: result for result in pool.map(work, names)}
        tokens += sum(result["tokens"] for result in results.values())
        passed = probe(results)
        print(f"실행 {number}: 용어 {len(results)}개, 설명한 컬럼 {sum(len(r.get('columns', [])) for r in results.values())}개, "
              f"빠진 컬럼 {sum(len(r['missing_columns']) for r in results.values())}, "
              f"없는 컬럼 {sum(len(r['invented_columns']) for r in results.values())}, "
              f"질문 {sum(len(r.get('questions', [])) for r in results.values())}개, "
              f"사실 확인 {sum(passed.values())}/{len(PROBES)} "
              + " ".join(f"{key}={'O' if value else 'X'}" for key, value in passed.items()))
        runs.append(results)

    print()
    print(f"{'테이블':<24}용어 (실행별)")
    for table in names:
        print(f"{table:<26}{' / '.join(run[table].get('term', '?') for run in runs)}")
    print(f"\n토큰 {tokens:,}")

    OUTPUT_DIR.mkdir(exist_ok=True)
    output = OUTPUT_DIR / f"semantic_drafts.{args.mode}.json"
    output.write_text(json.dumps({"model": model, "mode": args.mode, "runs": runs}, ensure_ascii=False, indent=2),
                      encoding="utf-8", newline="\n")
    print(f"저장: {output.relative_to(PROJECT_DIR).as_posix()}")
    if args.write_draft:
        DRAFT_PATH.parent.mkdir(parents=True, exist_ok=True)
        DRAFT_PATH.write_text(yaml.safe_dump(build_draft(runs[0], schema, references), allow_unicode=True, sort_keys=False),
                              encoding="utf-8", newline="\n")
        print(f"초안: {DRAFT_PATH.relative_to(PROJECT_DIR).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

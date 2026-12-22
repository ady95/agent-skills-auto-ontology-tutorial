"""업무 DB의 구조와 값에서 객체와 관계의 후보를 찾는다. LLM을 쓰지 않는다.

    --schema     테이블, 컬럼, 키, 제약 조건, 행 수
    --grain      테이블마다 행 하나를 가리키는 키와 그 키가 실제로 유일한지
    --profile    컬럼별 결측, 서로 다른 값의 수, 값의 분포
    --relations  값의 포함 관계로 찾은 참조 후보와 선언된 외래 키의 비교, 연결 테이블 후보
    --history    실행 기록의 SQL에서 찾은 조건과 계산식

사용:
    python -m auto_ontology.schema_analyzer --schema --grain
    python -m auto_ontology.schema_analyzer --profile --table assets
    python -m auto_ontology.schema_analyzer --relations --history
"""

import argparse
import collections
import json
import re
import sys
from pathlib import Path

from auto_ontology import traces
from business_system import db

PROJECT_DIR = Path(__file__).resolve().parent.parent
OUTPUT_PATH = PROJECT_DIR / "knowledge" / "data_profile.json"
SCHEMA_PATH = PROJECT_DIR / "business_system" / "schema.sql"
CHECK_IN = re.compile(r"(\w+)\s+TEXT[^,\n]*CHECK \(\1 IN \(([^)]*)\)\)")
LOW_CARDINALITY = 8


def tables(conn) -> list[str]:
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")
    return [row[0] for row in rows]


def allowed_values() -> dict[tuple, list]:
    """CHECK (col IN (...)) 제약에서 허용 값을 읽는다. (테이블, 컬럼) → 값 목록."""
    found = {}
    for block in re.split(r"CREATE TABLE ", SCHEMA_PATH.read_text(encoding="utf-8"))[1:]:
        table = block.split(" ", 1)[0]
        for column, values in CHECK_IN.findall(block):
            found[(table, column)] = [value.strip().strip("'") for value in values.split(",")]
    return found


def collect(conn) -> dict:
    """테이블별 컬럼, 기본 키, 유일 제약, 외래 키, 행 수를 모은다."""
    checks = allowed_values()
    schema = {}
    for table in tables(conn):
        columns = [{"name": row["name"], "type": row["type"], "not_null": bool(row["notnull"]), "pk": row["pk"],
                    "allowed": checks.get((table, row["name"]))}
                   for row in conn.execute(f"PRAGMA table_info({table})")]
        unique = []
        for index in conn.execute(f"PRAGMA index_list({table})"):
            if index["unique"] and index["origin"] == "u":
                unique.append([row["name"] for row in conn.execute(f"PRAGMA index_info({index['name']})")])
        schema[table] = {
            "rows": conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0],
            "columns": columns,
            "primary_key": [c["name"] for c in sorted(columns, key=lambda c: c["pk"]) if c["pk"]],
            "unique": unique,
            "foreign_keys": [{"column": row["from"], "table": row["table"], "to": row["to"]}
                             for row in conn.execute(f"PRAGMA foreign_key_list({table})")],
        }
    views = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'view'")]
    return {"tables": schema, "views": views}


def grain(conn, schema: dict) -> list[dict]:
    """행 하나를 가리키는 키를 확인한다. 기본 키보다 좁은 컬럼 조합이 유일하면 함께 알린다."""
    rows = []
    for table, info in schema["tables"].items():
        key = info["primary_key"]
        narrower = []
        if len(key) > 1:
            for size in range(1, len(key)):
                subset = key[:size]
                distinct = conn.execute(f"SELECT COUNT(*) FROM (SELECT DISTINCT {', '.join(subset)} FROM {table})").fetchone()[0]
                narrower.append({"columns": subset, "distinct": distinct, "unique": distinct == info["rows"]})
        rows.append({"table": table, "rows": info["rows"], "key": key, "unique_constraints": info["unique"],
                     "narrower": narrower})
    return rows


def profile(conn, schema: dict) -> dict:
    """컬럼별 결측 수, 서로 다른 값의 수, 값이 적으면 값별 건수를 모은다."""
    result = {}
    for table, info in schema["tables"].items():
        columns = {}
        for column in info["columns"]:
            name = column["name"]
            nulls, distinct, low, high = conn.execute(
                f"SELECT SUM({name} IS NULL), COUNT(DISTINCT {name}), MIN({name}), MAX({name}) FROM {table}").fetchone()
            if name in ("name", "email"):      # 사람을 가리키는 값은 프로파일에 남기지 않는다
                low = high = None
            entry = {"nulls": nulls or 0, "distinct": distinct, "min": low, "max": high,
                     "unique": info["rows"] > 0 and distinct == info["rows"]}
            if 0 < distinct <= LOW_CARDINALITY and (not entry["unique"] or column["allowed"]):
                entry["values"] = {str(row[0]): row[1] for row in conn.execute(
                    f"SELECT {name}, COUNT(*) FROM {table} WHERE {name} IS NOT NULL GROUP BY {name} ORDER BY COUNT(*) DESC")}
            if column["allowed"]:
                entry["allowed"] = column["allowed"]
                entry["unused"] = [value for value in column["allowed"] if value not in entry.get("values", {})]
            columns[name] = entry
        result[table] = columns
    return result


def reference_candidates(conn, schema: dict) -> list[dict]:
    """선언된 외래 키를 보지 않고, 값의 포함 관계만으로 참조 후보를 찾는다.

    어떤 컬럼의 값이 모두 다른 테이블의 단일 기본 키 값 안에 들어 있으면 후보로 본다.
    값이 하나도 없는 컬럼은 판단할 수 없으므로 뺀다.
    """
    keys = {table: info["primary_key"][0] for table, info in schema["tables"].items() if len(info["primary_key"]) == 1}
    key_values = {table: {row[0] for row in conn.execute(f"SELECT {column} FROM {table}")} for table, column in keys.items()}
    declared = {(table, fk["column"], fk["table"]) for table, info in schema["tables"].items() for fk in info["foreign_keys"]}
    found = []
    for table, info in schema["tables"].items():
        for column in info["columns"]:
            name = column["name"]
            values = {row[0] for row in conn.execute(f"SELECT DISTINCT {name} FROM {table} WHERE {name} IS NOT NULL")}
            if not values or column["type"] != "TEXT":
                continue
            for target, target_values in key_values.items():
                if target == table and name == keys[target]:
                    continue
                if values <= target_values:
                    found.append({"table": table, "column": name, "target": target, "target_key": keys[target],
                                  "values": len(values), "declared": (table, name, target) in declared})
    missing = [{"table": t, "column": c, "target": target} for (t, c, target) in sorted(declared)
               if not any(f["table"] == t and f["column"] == c and f["target"] == target for f in found)]
    return {"found": found, "declared": len(declared), "not_found": missing}


def junction_candidates(schema: dict) -> list[dict]:
    """외래 키를 둘 이상 가진 테이블에서, 키와 외래 키를 빼고 남는 자기 컬럼을 본다.

    기본 키가 외래 키들로 이루어져 있으면 두 객체를 잇기만 하는 연결 테이블로 본다.
    """
    rows = []
    for table, info in schema["tables"].items():
        fk_columns = {fk["column"] for fk in info["foreign_keys"]}
        if len(fk_columns) < 2:
            continue
        own = [c["name"] for c in info["columns"] if c["name"] not in fk_columns and not (c["pk"] and len(info["primary_key"]) == 1)]
        rows.append({"table": table, "links": sorted({fk["table"] for fk in info["foreign_keys"]}), "own_columns": own,
                     "key_from_foreign": len(set(info["primary_key"]) & fk_columns) >= 2})
    return rows


CONDITION = re.compile(r"(\w+\.)?(\w+) (=|<=|>=|<|>|<>|IS NULL|IS NOT NULL|IN|LIKE)( '[A-Z_]+')?")
ARITHMETIC = re.compile(r"(\w+) = (\w+ [-+*/] \w+)")
AGGREGATE = re.compile(r"\b(COUNT|SUM|AVG|MIN|MAX)\(([^)]*)\)", re.IGNORECASE)


def sql_history(records: list[dict]) -> dict:
    """실행 기록의 SQL에서 자주 쓰인 조건, 산술식, 집계를 모은다."""
    templates = collections.Counter()
    for record in records:
        for step in traces.scripts(record):
            for query in step["sql"]:
                templates[query["sql"]] += 1
    conditions, arithmetic, aggregates = (collections.Counter() for _ in range(3))
    for sql, count in templates.items():
        where = sql.split(" WHERE ", 1)[1] if " WHERE " in sql else ""
        for _, column, operator, literal in CONDITION.findall(where):
            conditions[f"{column} {operator}{literal}"] += count
        for target, expression in ARITHMETIC.findall(sql):
            arithmetic[f"{target} = {expression}"] += count
        for function, argument in AGGREGATE.findall(sql):
            aggregates[f"{function.upper()}({argument})"] += count
    return {"templates": len(templates), "queries": sum(templates.values()),
            "conditions": conditions, "arithmetic": arithmetic, "aggregates": aggregates}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="업무 DB 분석")
    for flag in ("schema", "grain", "profile", "relations", "history"):
        parser.add_argument(f"--{flag}", action="store_true")
    parser.add_argument("--table", help="--profile에서 테이블 하나만 본다")
    args = parser.parse_args()

    conn = db.connect()
    schema = collect(conn)

    if args.schema:
        print(f"{'테이블':<22}{'행':<5}{'컬럼':<5}{'기본 키':<40}{'외래 키':<5}허용 값이 정해진 컬럼")
        for table, info in schema["tables"].items():
            limited = [c["name"] for c in info["columns"] if c["allowed"]]
            print(f"{table:<25}{info['rows']:<6}{len(info['columns']):<7}{', '.join(info['primary_key']):<43}"
                  f"{len(info['foreign_keys']):<8}{', '.join(limited) or '-'}")
        print(f"\n테이블 {len(schema['tables'])}개, 뷰 {len(schema['views'])}개, "
              f"선언된 외래 키 {sum(len(i['foreign_keys']) for i in schema['tables'].values())}개\n")
    if args.grain:
        print(f"{'테이블':<22}{'행':<5}{'행 하나를 가리키는 키':<42}더 좁은 조합")
        for row in grain(conn, schema):
            narrower = "; ".join(f"{'+'.join(n['columns'])} {n['distinct']}종" + (" (유일)" if n["unique"] else "")
                                 for n in row["narrower"]) or "-"
            print(f"{row['table']:<25}{row['rows']:<6}{', '.join(row['key']):<47}{narrower}")
        print()
    if args.profile:
        profiles = profile(conn, schema)
        for table, columns in profiles.items():
            if args.table and table != args.table:
                continue
            print(f"[{table}] {schema['tables'][table]['rows']}행")
            for name, entry in columns.items():
                notes = []
                if entry["unique"]:
                    notes.append("유일")
                if entry["nulls"]:
                    notes.append(f"결측 {entry['nulls']}")
                if "values" in entry:
                    notes.append("값 " + ", ".join(f"{value}={count}" for value, count in entry["values"].items()))
                if entry.get("unused"):
                    notes.append("쓰이지 않은 허용 값 " + ", ".join(entry["unused"]))
                print(f"  {name:<18}{entry['distinct']:<5}{'; '.join(notes)}")
        OUTPUT_PATH.write_text(json.dumps({"schema": schema, "profile": profiles}, ensure_ascii=False, indent=2),
                               encoding="utf-8", newline="\n")
        print(f"\n저장: {OUTPUT_PATH.relative_to(PROJECT_DIR).as_posix()}\n")
    if args.relations:
        result = reference_candidates(conn, schema)
        print(f"{'참조 후보':<58}{'값':<5}선언")
        for item in sorted(result["found"], key=lambda f: (not f["declared"], f["table"], f["column"])):
            name = f"{item['table']}.{item['column']} → {item['target']}.{item['target_key']}"
            print(f"{name:<61}{item['values']:<6}{'외래 키' if item['declared'] else '없음'}")
        hit = sum(1 for item in result["found"] if item["declared"])
        print(f"\n선언된 외래 키 {result['declared']}개 가운데 값으로 찾은 것 {hit}개, 찾지 못한 것 {len(result['not_found'])}개")
        for item in result["not_found"]:
            print(f"  찾지 못함: {item['table']}.{item['column']} → {item['target']}")
        print(f"선언되지 않은 후보 {len(result['found']) - hit}개\n")
        print(f"{'외래 키가 둘 이상인 테이블':<18}{'잇는 테이블':<40}{'키가 외래 키':<8}자기 컬럼")
        for row in junction_candidates(schema):
            print(f"{row['table']:<26}{', '.join(row['links']):<44}{'예' if row['key_from_foreign'] else '-':<10}"
                  f"{', '.join(row['own_columns']) or '-'}")
        print()
    if args.history:
        history = sql_history(traces.load())
        print(f"SQL {history['queries']}건, 문장 틀 {history['templates']}종")
        print("[조건]")
        for condition, count in history["conditions"].most_common(14):
            print(f"  {count:<6}{condition}")
        print("[산술식]")
        for expression, count in history["arithmetic"].most_common():
            print(f"  {count:<6}{expression}")
        print("[집계]")
        for expression, count in history["aggregates"].most_common():
            print(f"  {count:<6}{expression}")
        if not history["aggregates"]:
            print("  없음")
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Skill에서 찾은 후보와 데이터에서 찾은 후보를 나란히 놓는다. LLM을 쓰지 않는다.

    --mapping       Skill의 식별자(인자, 출력 항목)와 DB 컬럼의 이름 대조
    --homonyms      여러 테이블에 같은 이름으로 있는 컬럼과 그 값의 범위
    --states        스키마가 허용하는 상태값과 Skill 코드가 비교에 쓰는 상태값
    --multiplicity  관계마다 한쪽에 몇 개까지 이어지는지 SQL로 센 결과

사용:
    python -m auto_ontology.integrate --mapping --homonyms
    python -m auto_ontology.integrate --states --multiplicity
"""

import argparse
import collections
import sys
from pathlib import Path

import yaml

from auto_ontology import schema_analyzer, skill_analyzer
from business_system import db

INTEGRATED_PATH = Path(__file__).resolve().parent.parent / "knowledge" / "candidates" / "integrated.yaml"
RELATION_TITLES = {"agree": "일치", "conflict": "충돌", "business_only": "업무에만", "data_only": "데이터에만"}
IGNORED = {"ok", "count", "code", "message", "name", "reason", "rule"}


def skill_identifiers(inventory: dict) -> dict[str, set]:
    """식별자 → 그것을 쓰는 Skill. 인자 이름은 --product-id를 product_id로 바꿔 넣는다."""
    found: dict[str, set] = {}
    for skill, info in inventory.items():
        for script in info["scripts"].values():
            names = set(script["output_keys"]) | {a.lstrip("-").replace("-", "_") for a in script["arguments"]}
            for name in names - IGNORED:
                found.setdefault(name, set()).add(skill)
    return found


def mapping(inventory: dict, schema: dict) -> dict:
    identifiers = skill_identifiers(inventory)
    columns: dict[str, list] = {}
    for table, info in schema["tables"].items():
        for column in info["columns"]:
            columns.setdefault(column["name"], []).append(table)
    both = {name: {"skills": sorted(identifiers[name]), "tables": columns[name]} for name in sorted(identifiers) if name in columns}
    return {"both": both,
            "skill_only": {name: sorted(skills) for name, skills in sorted(identifiers.items()) if name not in columns},
            "data_only": {name: tables for name, tables in sorted(columns.items()) if name not in identifiers}}


def homonyms(schema: dict, profiles: dict) -> list[dict]:
    """둘 이상의 테이블에 같은 이름으로 있는 컬럼. 외래 키로 같은 대상을 가리키면 같은 뜻으로 본다."""
    by_name: dict[str, list] = {}
    for table, info in schema["tables"].items():
        targets = {fk["column"]: fk["table"] for fk in info["foreign_keys"]}
        for column in info["columns"]:
            target = targets.get(column["name"]) or (table if column["pk"] and len(info["primary_key"]) == 1 else None)
            by_name.setdefault(column["name"], []).append(
                {"table": table, "refers_to": target, "allowed": column["allowed"],
                 "distinct": profiles[table][column["name"]]["distinct"]})
    rows = []
    for name, uses in sorted(by_name.items()):
        if len(uses) < 2:
            continue
        targets = {use["refers_to"] for use in uses}
        same = len(targets) == 1 and None not in targets
        rows.append({"column": name, "tables": [use["table"] for use in uses], "same_meaning": same,
                     "allowed": {use["table"]: use["allowed"] for use in uses if use["allowed"]}})
    return rows


def states(inventory: dict, schema: dict, profiles: dict) -> list[dict]:
    used = collections.defaultdict(set)
    for skill, info in inventory.items():
        for name, script in info["scripts"].items():
            for value in script["state_values"]:
                used[value].add(name)
    rows = []
    for table, info in schema["tables"].items():
        for column in info["columns"]:
            if not column["allowed"]:
                continue
            present = profiles[table][column["name"]].get("values", {})
            for value in column["allowed"]:
                rows.append({"table": table, "column": column["name"], "value": value,
                             "rows": present.get(value, 0), "scripts": sorted(used.get(value, []))})
    return rows


RELATIONS = [
    ("직원 → 현재 소속 부서", """SELECT employee_id AS k, COUNT(*) AS n FROM employee_departments
        WHERE start_date <= :today AND (end_date IS NULL OR end_date >= :today) GROUP BY employee_id""", "employees"),
    ("직원 → 소속 기록 전체", "SELECT employee_id AS k, COUNT(*) AS n FROM employee_departments GROUP BY employee_id", "employees"),
    ("부서 → 현재 소속 직원", """SELECT department_id AS k, COUNT(*) AS n FROM employee_departments
        WHERE start_date <= :today AND (end_date IS NULL OR end_date >= :today) GROUP BY department_id""", "departments"),
    ("직원 → 부서장을 맡은 부서", "SELECT manager_id AS k, COUNT(*) AS n FROM departments GROUP BY manager_id", "employees"),
    ("부서 → 회계연도별 예산", "SELECT department_id AS k, COUNT(*) AS n FROM budgets WHERE fiscal_year = 2027 GROUP BY department_id", "departments"),
    ("장비 → 진행 중인 예약", "SELECT asset_id AS k, COUNT(*) AS n FROM reservations WHERE status = 'ACTIVE' GROUP BY asset_id", "assets"),
    ("장비 → 사용 중인 배정", "SELECT asset_id AS k, COUNT(*) AS n FROM asset_assignments WHERE returned_at IS NULL GROUP BY asset_id", "assets"),
    ("장비 → 배정 이력 전체", "SELECT asset_id AS k, COUNT(*) AS n FROM asset_assignments GROUP BY asset_id", "assets"),
    ("직원 → 사용 중인 장비", "SELECT assigned_to AS k, COUNT(*) AS n FROM assets WHERE assigned_to IS NOT NULL GROUP BY assigned_to", "employees"),
    ("구매 요청 → 승인 기록", "SELECT request_id AS k, COUNT(*) AS n FROM approvals GROUP BY request_id", "purchase_requests"),
    ("제품 → 재고 행", "SELECT product_id AS k, COUNT(*) AS n FROM inventory GROUP BY product_id", "products"),
]


def multiplicity(conn) -> list[dict]:
    """관계마다 왼쪽 객체 하나에 오른쪽이 몇 개 이어지는지 센다. 0개인 왼쪽 객체도 센다."""
    rows = []
    for title, sql, parent in RELATIONS:
        counts = [row["n"] for row in conn.execute(sql, {"today": db.today()} if ":today" in sql else {})]
        total = conn.execute(f"SELECT COUNT(*) FROM {parent}").fetchone()[0]
        rows.append({"relation": title, "none": total - len(counts), "one": sum(1 for n in counts if n == 1),
                     "many": sum(1 for n in counts if n > 1), "max": max(counts, default=0)})
    return rows


def load_integrated(path: Path = INTEGRATED_PATH) -> list[dict]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))["items"]


def validate_integrated(items: list[dict], schema: dict, registry_ids: set) -> list[str]:
    """통합 후보가 가리키는 컬럼과 등록부 ID가 실제로 있는지 확인한다."""
    problems = []
    for item in items:
        if item["relation"] not in RELATION_TITLES:
            problems.append(f"{item['id']}: relation 값 '{item['relation']}'은 쓸 수 없다")
        for name in item["data"]["columns"]:
            table, _, column = name.partition(".")
            if column not in [c["name"] for c in schema["tables"].get(table, {"columns": []})["columns"]]:
                problems.append(f"{item['id']}: 없는 컬럼 {name}")
        for candidate in item["business"]["registry"]:
            if candidate not in registry_ids:
                problems.append(f"{item['id']}: 등록부에 없는 후보 {candidate}")
        if item["relation"] == "conflict" and not item.get("scope"):
            problems.append(f"{item['id']}: 충돌인데 적용 범위가 없다")
        if not item["questions"]:
            problems.append(f"{item['id']}: 질문이 없다")
    return problems


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="업무 후보와 데이터 후보의 대조")
    for flag in ("mapping", "homonyms", "states", "multiplicity", "integrated"):
        parser.add_argument(f"--{flag}", action="store_true")
    args = parser.parse_args()

    conn = db.connect()
    schema = schema_analyzer.collect(conn)
    profiles = schema_analyzer.profile(conn, schema)
    inventory = skill_analyzer.build_inventory()

    if args.mapping:
        result = mapping(inventory, schema)
        print(f"양쪽에 있는 이름 {len(result['both'])}개 / Skill에만 {len(result['skill_only'])}개 / 데이터에만 {len(result['data_only'])}개\n")
        print("[양쪽에 있는 이름]")
        for name, item in result["both"].items():
            print(f"  {name:<20}Skill {len(item['skills'])}개  테이블 {', '.join(item['tables'])}")
        print("[Skill에만 있는 이름]")
        print("  " + ", ".join(result["skill_only"]))
        print("[데이터에만 있는 이름]")
        print("  " + ", ".join(f"{name}({'/'.join(tables)})" for name, tables in result["data_only"].items()))
        print()
    if args.homonyms:
        print(f"{'컬럼':<16}{'테이블 수':<7}{'같은 대상':<8}테이블")
        for row in homonyms(schema, profiles):
            print(f"{row['column']:<18}{len(row['tables']):<10}{'예' if row['same_meaning'] else '아니오':<10}{', '.join(row['tables'])}")
            for table, allowed in row["allowed"].items():
                print(f"{'':<38}{table}: {', '.join(allowed)}")
        print()
    if args.states:
        rows = states(inventory, schema, profiles)
        print(f"{'테이블.컬럼':<28}{'값':<11}{'행':<5}비교에 쓰는 스크립트")
        for row in rows:
            name = f"{row['table']}.{row['column']}"
            print(f"{name:<31}{row['value']:<12}{row['rows']:<6}{', '.join(row['scripts']) or '-'}")
        used = sum(1 for row in rows if row["scripts"])
        print(f"\n허용 값 {len(rows)}개 가운데 Skill 코드가 비교에 쓰는 것 {used}개, 데이터에 한 번도 나오지 않는 것 "
              f"{sum(1 for row in rows if not row['rows'])}개\n")
    if args.multiplicity:
        print(f"{'관계':<24}{'0개':<6}{'1개':<6}{'2개 이상':<8}최대")
        for row in multiplicity(conn):
            print(f"{row['relation']:<26}{row['none']:<7}{row['one']:<7}{row['many']:<10}{row['max']}")
    if args.integrated:
        from auto_ontology import registry

        items = load_integrated()
        problems = validate_integrated(items, schema, {c["id"] for c in registry.load()})
        print(f"{'ID':<5}{'관계':<8}{'등록부':<12}{'컬럼':<5}{'질문':<5}대상")
        for item in items:
            print(f"{item['id']:<5}{RELATION_TITLES[item['relation']]:<9}{','.join(item['business']['registry']) or '-':<14}"
                  f"{len(item['data']['columns']):<7}{len(item['questions']):<7}{item['subject']}")
        counts = collections.Counter(RELATION_TITLES[item["relation"]] for item in items)
        print(f"\n통합 후보 {len(items)}개: " + ", ".join(f"{name} {count}" for name, count in counts.items())
              + f" / 질문 {sum(len(item['questions']) for item in items)}개 / 형식 문제 {len(problems)}건")
        for problem in problems:
            print(problem)
    conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""실행 기록에서 업무 객체와 관계의 후보를 찾는다. LLM을 쓰지 않는다.

    --flow      앞 단계의 출력에 나온 식별자가 뒤 단계의 인자로 들어간 횟수 (데이터 흐름)
    --joins     SQL의 JOIN 조건에서 나온 관계 후보와 스키마의 외래 키 비교
    --patterns  자주 이어지는 스크립트 호출 순서
    --hidden    테이블에 없는 출력 항목, 읽기만 하고 쓰지 않는 테이블 (숨겨진 객체 후보)

사용:
    python -m auto_ontology.trace_analyzer --flow
    python -m auto_ontology.trace_analyzer --joins --patterns --hidden
"""

import argparse
import collections
import re
import sqlite3
import sys
from pathlib import Path

from auto_ontology import traces

PROJECT_DIR = Path(__file__).resolve().parent.parent
SCHEMA_PATH = PROJECT_DIR / "business_system" / "schema.sql"

ID_KINDS = [("직원", re.compile(r"^E\d{3}$")), ("부서", re.compile(r"^D\d{3}$")),
            ("제품", re.compile(r"^P-[A-Z]{2}-[A-Z0-9]+$")), ("자산", re.compile(r"^A-[A-Z]{2}-\d{3}$")),
            ("구매 요청", re.compile(r"^PR-\d{4}-\d{4}$")), ("예약", re.compile(r"^RSV-\d{4}$")),
            ("배정", re.compile(r"^AS-\d{4}$"))]
JOIN = re.compile(r"JOIN (\w+) AS (\w+) ON (\w+)\.(\w+) = (\w+)\.(\w+)")
FROM = re.compile(r"FROM (\w+) AS (\w+)")


def id_kind(value) -> str | None:
    if isinstance(value, str):
        for kind, pattern in ID_KINDS:
            if pattern.match(value):
                return kind
    return None


def walk(value, key=""):
    """출력 JSON을 훑어 (항목 이름, 값)을 낸다."""
    if isinstance(value, dict):
        for name, item in value.items():
            yield from walk(item, name)
    elif isinstance(value, list):
        for item in value:
            yield from walk(item, key)
    else:
        yield key, value


def id_flow(records: list[dict]) -> collections.Counter:
    """(식별자 종류, 내보낸 스크립트.항목, 받은 스크립트 인자) → 횟수. 그 식별자를 처음 내보낸 단계를 출처로 센다."""
    flows = collections.Counter()
    for record in records:
        seen: dict[str, str] = {}
        for step in traces.scripts(record):
            arguments = step["arguments"]
            for position, value in enumerate(arguments):
                kind = id_kind(value)
                if not kind:
                    continue
                option = arguments[position - 1] if position and arguments[position - 1].startswith("--") else "(위치 인자)"
                flows[(kind, seen.get(value, "(요청 또는 모델)"), f"{step['script']} {option}")] += 1
            for key, value in walk(step.get("output") or {}):
                if id_kind(value):
                    seen.setdefault(value, f"{step['script']}.{key}")
    return flows


def schema_foreign_keys() -> set[tuple]:
    connection = sqlite3.connect(":memory:")
    connection.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    keys = set()
    tables = [row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    for table in tables:
        for row in connection.execute(f"PRAGMA foreign_key_list({table})"):
            keys.add((table, row[3], row[2], row[4]))
    return keys


def schema_columns() -> dict[str, set]:
    connection = sqlite3.connect(":memory:")
    connection.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    tables = [row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
    return {table: {row[1] for row in connection.execute(f"PRAGMA table_info({table})")} for table in tables}


def join_relations(records: list[dict]) -> dict[tuple, dict]:
    """JOIN 조건을 (테이블, 컬럼, 상대 테이블, 상대 컬럼)으로 모으고 스키마의 외래 키와 맞춰 본다."""
    foreign_keys = schema_foreign_keys()
    found: dict[tuple, dict] = {}
    for record in records:
        for step in traces.scripts(record):
            for query in step["sql"]:
                aliases = dict((alias, table) for table, alias in FROM.findall(query["sql"]))
                for table, alias, left, left_col, right, right_col in JOIN.findall(query["sql"]):
                    aliases[alias] = table
                    pair = ((aliases[left], left_col), (aliases[right], right_col))
                    candidates = [(*pair[0], *pair[1]), (*pair[1], *pair[0])]
                    key = next((c for c in candidates if c in foreign_keys), candidates[0])
                    entry = found.setdefault(key, {"count": 0, "scripts": set(), "declared": key in foreign_keys})
                    entry["count"] += 1
                    entry["scripts"].add(step["script"])
    for key in foreign_keys - set(found):
        found[key] = {"count": 0, "scripts": set(), "declared": True}
    return found


def call_patterns(records: list[dict], length: int = 2) -> collections.Counter:
    """실행 한 건 안에서 이어진 스크립트 호출 순서. 같은 스크립트가 연달아 불리면 한 번으로 친다."""
    patterns = collections.Counter()
    for record in records:
        names = []
        for step in traces.scripts(record):
            if not names or names[-1] != step["script"]:
                names.append(step["script"])
        for start in range(len(names) - length + 1):
            patterns[tuple(names[start:start + length])] += 1
    return patterns


def hidden_objects(records: list[dict]) -> dict:
    columns = schema_columns()
    all_columns = set().union(*columns.values())
    derived: dict[str, set] = {}
    read, written = collections.Counter(), collections.Counter()
    for record in records:
        for step in traces.scripts(record):
            for key, _ in walk(step.get("output") or {}):
                if key and key not in all_columns and key not in ("ok", "count"):
                    derived.setdefault(key, set()).add(step["script"])
            for query in step["sql"]:
                read.update(query["read"].keys())
                written.update(query["write"] if isinstance(query["write"], list) else query["write"].keys())
    return {"derived": {key: sorted(scripts) for key, scripts in sorted(derived.items())},
            "read_only": sorted(t for t in read if t not in written),
            "never_read": sorted(t for t in columns if t not in read),
            "read": dict(read), "written": dict(written)}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="실행 기록 분석")
    for flag in ("flow", "joins", "patterns", "hidden"):
        parser.add_argument(f"--{flag}", action="store_true")
    parser.add_argument("--label", help="evaluation/results의 결과 이름 (기본: 저장소의 v3.0 실행 기록)")
    args = parser.parse_args()
    records = traces.load(args.label)
    print(f"실행 기록 {len(records)}건, 스크립트 호출 {sum(len(traces.scripts(r)) for r in records)}회\n")

    if args.flow:
        print(f"{'종류':<8}{'횟수':<6}{'나온 곳':<42}들어간 곳")
        for (kind, source, target), count in sorted(id_flow(records).items(), key=lambda item: (item[0][0], -item[1])):
            print(f"{kind:<8}{count:<8}{source:<45}{target}")
        print()
    if args.joins:
        print(f"{'관계 후보':<62}{'JOIN 횟수':<10}{'외래 키':<8}스크립트")
        for key, entry in sorted(join_relations(records).items(), key=lambda item: -item[1]["count"]):
            name = f"{key[0]}.{key[1]} → {key[2]}.{key[3]}"
            print(f"{name:<65}{entry['count']:<13}{'선언' if entry['declared'] else '없음':<9}"
                  f"{', '.join(sorted(entry['scripts'])) or '-'}")
        print()
    if args.patterns:
        for length in (2, 3):
            print(f"[연속 {length}단계]")
            for names, count in call_patterns(records, length).most_common(8):
                print(f"  {count:<5}{' → '.join(names)}")
        print()
    if args.hidden:
        hidden = hidden_objects(records)
        print("[테이블 컬럼에 없는 출력 항목]")
        for key, scripts in hidden["derived"].items():
            print(f"  {key:<24}{', '.join(scripts)}")
        print(f"\n읽기만 하고 쓰지 않는 테이블: {', '.join(hidden['read_only'])}")
        print(f"한 번도 읽지 않은 테이블: {', '.join(hidden['never_read']) or '-'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

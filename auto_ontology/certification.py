"""계산식 정의를 검증하고 인증 기록을 만든다. LLM을 쓰지 않는다.

    lineage    SQL이 실제로 읽는 컬럼을 SQLite에서 받아, 정의에 적힌 출처와 비교한다
    scenarios  반례 상황을 임시 DB에 만들어 세 Skill의 계산 방식과 정의의 SQL을 기대 결과와 비교한다
    ids        수량이 아니라 장비 ID 목록을 비교한다
    replay     기록된 업무 요청을 정의의 SQL로 다시 풀어 정답 목록과 대조한다
    certify    위 검사를 모두 통과했을 때만 인증 기록을 만든다. 인증자는 사람이 넣는다

사용:
    python -m auto_ontology.certification lineage
    python -m auto_ontology.certification scenarios
    python -m auto_ontology.certification ids
    python -m auto_ontology.certification replay
    python -m auto_ontology.certification certify --by "E006 (가상 인물)" --scope "재고 조회와 부족 수량 계산" --dry-run
"""

import argparse
import hashlib
import os
import re
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import yaml

from business_system import db, stock
from business_system.init_db import init_db

PROJECT_DIR = Path(__file__).resolve().parent.parent
METRIC_PATH = PROJECT_DIR / "ontology" / "metrics" / "available_stock.yaml"
CASES_PATH = PROJECT_DIR / "datasets" / "evaluations" / "cases.yaml"
DECISIONS_PATH = PROJECT_DIR / "datasets" / "evaluations" / "human_decisions.yaml"
TODAY = "2027-03-02"


def load_metric(path: Path = METRIC_PATH) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def squash(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip()


def sql_hash(sql: str) -> str:
    return hashlib.sha256(squash(sql).encode("utf-8")).hexdigest()


def day(date: str) -> tuple[str, str]:
    start = datetime.fromisoformat(date)
    return start.isoformat(), (start + timedelta(days=1)).isoformat()


def run_metric(conn, sql: str, product_id: str, start: str, end: str) -> list[str]:
    rows = conn.execute(sql, {"product_id": product_id, "requested_start": start, "requested_end": end})
    return [row[0] for row in rows]


# --- 출처 (Lineage) ---------------------------------------------------------

def read_columns(conn, sql: str) -> dict[str, list]:
    """SQLite가 이 SQL을 준비하면서 읽겠다고 알려 온 테이블과 컬럼을 모은다."""
    seen: dict[str, set] = {}

    def authorizer(action, table, column, *_):
        if action == sqlite3.SQLITE_READ and table and column:
            seen.setdefault(table, set()).add(column)
        return sqlite3.SQLITE_OK

    conn.set_authorizer(authorizer)
    try:
        conn.execute(f"EXPLAIN {sql}", {"product_id": "", "requested_start": "", "requested_end": ""})
    finally:
        conn.set_authorizer(None)
    return {table: sorted(columns) for table, columns in sorted(seen.items())}


def check_lineage(conn, metric: dict) -> dict:
    actual = read_columns(conn, metric["sql"])
    declared = {table: sorted(columns) for table, columns in sorted(metric["lineage"]["columns"].items())}
    return {"actual": actual, "declared": declared, "match": actual == declared,
            "implementation_matches": squash(stock.AVAILABLE_SQL) == squash(metric["sql"])}


# --- 반례 상황 ---------------------------------------------------------------

PRODUCT = "P-LT-STD"
BASE = ["A-LT-001", "A-LT-002", "A-LT-003", "A-LT-007", "A-LT-008"]

SCENARIOS = [
    {"id": "S0", "title": "기준 데이터", "changes": [], "expect": BASE},
    {"id": "S1", "title": "같은 장비에 예약이 두 건",
     "changes": ["""INSERT INTO reservations VALUES ('RSV-9001', 'A-LT-004', 'E004', '중복 예약', 'ACTIVE',
                    '2027-03-01T00:00:00', '2027-03-10T00:00:00')"""], "expect": BASE},
    {"id": "S2", "title": "고장 난 장비에 예약이 남아 있음",
     "changes": ["""INSERT INTO reservations VALUES ('RSV-9002', 'A-LT-009', 'E004', '고장 전에 잡은 예약', 'ACTIVE',
                    '2027-03-01T00:00:00', '2027-03-10T00:00:00')"""], "expect": BASE},
    {"id": "S3", "title": "예약 한 건이 취소됨",
     "changes": ["UPDATE reservations SET status = 'CANCELLED' WHERE reservation_id = 'RSV-0001'"],
     "expect": BASE + ["A-LT-004"]},
    {"id": "S4", "title": "기간이 끝났는데 진행 중으로 남은 예약",
     "changes": ["UPDATE reservations SET end_at = '2027-03-01T00:00:00' WHERE reservation_id = 'RSV-0003'"],
     "expect": BASE + ["A-LT-006"]},
    {"id": "S5", "title": "예약이 오늘 0시에 끝남 (종료 시각 제외)",
     "changes": ["UPDATE reservations SET end_at = '2027-03-02T00:00:00' WHERE reservation_id = 'RSV-0003'"],
     "expect": BASE + ["A-LT-006"]},
    {"id": "S6", "title": "예약이 내일 0시에 시작함",
     "changes": ["""INSERT INTO reservations VALUES ('RSV-9003', 'A-LT-001', 'E004', '내일부터', 'ACTIVE',
                    '2027-03-03T00:00:00', '2027-03-05T00:00:00')"""], "expect": BASE},
    {"id": "S7", "title": "창고의 정상 장비 한 대가 폐기 처리됨",
     "changes": ["UPDATE assets SET status = 'DISPOSED' WHERE asset_id = 'A-LT-008'"], "expect": BASE[:-1]},
    {"id": "S8", "title": "재고 수량이 장비 수와 어긋남 (11대로 기록)",
     "changes": ["UPDATE inventory SET quantity_on_hand = 11 WHERE product_id = 'P-LT-STD'"], "expect": BASE},
]


def skill_formulas(conn, product_id: str) -> dict[str, int]:
    """v2.0의 세 Skill이 쓰는 계산 방식을 SQL로 옮긴 것. 스크립트를 실행한 결과와 같은지는 테스트로 확인한다."""
    on_hand = conn.execute("SELECT quantity_on_hand FROM inventory WHERE product_id = ?", (product_id,)).fetchone()[0]
    reserved = conn.execute("""SELECT COUNT(*) FROM reservations AS r JOIN assets AS a ON a.asset_id = r.asset_id
                               WHERE a.product_id = ? AND r.status = 'ACTIVE'""", (product_id,)).fetchone()[0]
    normal = conn.execute("""SELECT COUNT(*) FROM assets WHERE product_id = ? AND assigned_to IS NULL
                             AND status = 'NORMAL'""", (product_id,)).fetchone()[0]
    return {"재고 조회": on_hand - reserved, "자산 배정": normal, "구매 요청": on_hand}


def scenario_db(changes: list[str]):
    """초기 데이터로 임시 DB를 만들고 변경을 적용한 연결을 돌려준다."""
    folder = tempfile.mkdtemp(prefix="scenario_")
    previous = os.environ.get("BUSINESS_DB")
    os.environ["BUSINESS_DB"] = str(Path(folder) / "business.db")
    try:
        init_db()
        conn = db.connect()
    finally:
        if previous is None:
            del os.environ["BUSINESS_DB"]
        else:
            os.environ["BUSINESS_DB"] = previous
    for change in changes:
        conn.execute(change)
    conn.commit()
    return conn


def run_scenarios(metric: dict) -> list[dict]:
    rows = []
    start, end = day(TODAY)
    for scenario in SCENARIOS:
        conn = scenario_db(scenario["changes"])
        got = run_metric(conn, metric["sql"], PRODUCT, start, end)
        formulas = skill_formulas(conn, PRODUCT)
        conn.close()
        rows.append({**scenario, "metric": got, "formulas": formulas, "expected": sorted(scenario["expect"]),
                     "passed": got == sorted(scenario["expect"])})
    return rows


# --- 장비 ID 목록 비교 -------------------------------------------------------

def id_sets(conn, metric: dict, product_id: str) -> dict[str, list]:
    start, end = day(TODAY)
    query = lambda sql: [row[0] for row in conn.execute(sql, (product_id,))]
    return {
        "예약이 없는 창고 장비 (재고 조회의 뺄셈과 같은 수)": query(
            """SELECT asset_id FROM assets WHERE product_id = ? AND assigned_to IS NULL AND asset_id NOT IN
               (SELECT asset_id FROM reservations WHERE status = 'ACTIVE') ORDER BY asset_id"""),
        "정상 상태인 창고 장비 (자산 배정의 후보)": query(
            "SELECT asset_id FROM assets WHERE product_id = ? AND assigned_to IS NULL AND status = 'NORMAL' ORDER BY asset_id"),
        "정의의 SQL": run_metric(conn, metric["sql"], product_id, start, end),
    }


# --- 업무 재현 ---------------------------------------------------------------

def replays(conn, metric: dict) -> list[dict]:
    """기록된 요청의 답을 정의의 SQL로 다시 계산해 정답과 비교한다."""
    cases = yaml.safe_load(CASES_PATH.read_text(encoding="utf-8"))
    decisions = {d["id"]: d for d in yaml.safe_load(DECISIONS_PATH.read_text(encoding="utf-8"))["decisions"]}
    available = lambda product, date: run_metric(conn, metric["sql"], product, *day(date))
    rows = []

    def add(source, question, got, expected):
        rows.append({"source": source, "question": question, "got": got, "expected": expected, "passed": got == expected})

    add("평가 사례의 정답 목록", "3월 8일에 내줄 수 있는 노트북 표준형", available("P-LT-STD", "2027-03-08"),
        cases["definitions"]["laptops"])
    add("평가 사례의 정답 목록", "3월 8일에 내줄 수 있는 27인치 모니터", available("P-MN-27", "2027-03-08"),
        cases["definitions"]["monitors"])
    add("N01", "오늘 노트북 표준형 재고", len(available("P-LT-STD", TODAY)), 5)
    answer = next(a["value"] for a in decisions["H06"]["actions"] if a["type"] == "answer")
    add("H06 담당자 답변", "3월 16일부터 쓸 수 있는 노트북 표준형", f"{len(available('P-LT-STD', '2027-03-16'))}대", answer)
    purchase = next(a for a in decisions["H02"]["actions"] if a["type"] == "purchase")
    add("H02 담당자 처리", "27인치 모니터 10대가 필요할 때 구매할 수량", 10 - len(available("P-MN-27", TODAY)), purchase["quantity"])
    reserved = sorted(a["asset_id"] for a in decisions["H01"]["actions"] if a["type"] == "reserve")
    picked = sorted(available("P-LT-STD", "2027-03-08")[:2] + available("P-MN-27", "2027-03-08")[:4])
    add("H01 담당자 처리", "입사자 두 명에게 준비할 노트북 2대와 모니터 4대", picked, reserved)
    return rows


# --- 인증 -------------------------------------------------------------------

def checks(metric: dict) -> dict:
    conn = db.connect()
    try:
        lineage = check_lineage(conn, metric)
        replay = replays(conn, metric)
    finally:
        conn.close()
    scenarios = run_scenarios(metric)
    return {"lineage": lineage["match"] and lineage["implementation_matches"],
            "scenarios": f"{sum(s['passed'] for s in scenarios)}/{len(scenarios)}",
            "scenarios_passed": all(s["passed"] for s in scenarios),
            "replay": f"{sum(r['passed'] for r in replay)}/{len(replay)}",
            "replay_passed": all(r["passed"] for r in replay)}


def certification_status(metric: dict) -> str:
    """인증 기록이 지금의 SQL에 대한 것인지 확인한다."""
    record = metric["certification"]
    if record["status"] != "certified":
        return "인증 전"
    if not record.get("certified_by"):
        return "무효: 인증자가 없음"
    if record.get("sql_sha256") != sql_hash(metric["sql"]):
        return "무효: 인증 이후 SQL이 바뀜"
    return "유효"


def certify(metric: dict, by: str, scope: str) -> dict:
    result = checks(metric)
    if not (result["lineage"] and result["scenarios_passed"] and result["replay_passed"]):
        raise SystemExit(f"검사를 통과하지 못해 인증할 수 없습니다: {result}")
    return {"status": "certified", "certified_by": by, "certified_at": db.today(), "scope": scope,
            "sql_sha256": sql_hash(metric["sql"]),
            "evidence": {"scenarios": result["scenarios"], "replay": result["replay"], "lineage": "일치"}}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="계산식 검증과 인증")
    parser.add_argument("command", choices=["lineage", "scenarios", "ids", "replay", "certify", "status"])
    parser.add_argument("--product", default="P-MN-27", help="ids에서 비교할 제품")
    parser.add_argument("--by", help="certify: 인증하는 사람")
    parser.add_argument("--scope", help="certify: 이 정의를 써도 되는 범위")
    parser.add_argument("--dry-run", action="store_true", help="certify: 파일에 쓰지 않고 기록만 출력한다")
    args = parser.parse_args()
    metric = load_metric()

    if args.command == "lineage":
        conn = db.connect()
        result = check_lineage(conn, metric)
        conn.close()
        for table in sorted(set(result["actual"]) | set(result["declared"])):
            print(f"{table:<14}SQL이 읽는 컬럼: {', '.join(result['actual'].get(table, [])) or '-'}")
            print(f"{'':<14}정의에 적힌 컬럼: {', '.join(result['declared'].get(table, [])) or '-'}")
        print(f"\n출처 일치: {'예' if result['match'] else '아니오'}")
        print(f"구현(business_system/stock.py)의 SQL과 일치: {'예' if result['implementation_matches'] else '아니오'}")
        return 0 if result["match"] and result["implementation_matches"] else 1

    if args.command == "scenarios":
        print(f"{'상황':<5}{'재고 조회':<7}{'자산 배정':<7}{'구매 요청':<7}{'정의의 SQL':<9}{'기대':<5}{'판정':<5}내용")
        rows = run_scenarios(metric)
        for row in rows:
            f = row["formulas"]
            print(f"{row['id']:<7}{f['재고 조회']:<11}{f['자산 배정']:<11}{f['구매 요청']:<11}{len(row['metric']):<12}"
                  f"{len(row['expected']):<7}{'통과' if row['passed'] else '실패':<6}{row['title']}")
        print(f"\n정의의 SQL: {sum(r['passed'] for r in rows)}/{len(rows)} 통과 (장비 ID 목록까지 일치)")
        for name in ("재고 조회", "자산 배정", "구매 요청"):
            print(f"{name} 방식: 수량이 기대와 같은 상황 {sum(r['formulas'][name] == len(r['expected']) for r in rows)}/{len(rows)}")
        return 0 if all(r["passed"] for r in rows) else 1

    if args.command == "ids":
        conn = db.connect()
        sets = id_sets(conn, metric, args.product)
        conn.close()
        reference = set(sets["정의의 SQL"])
        for name, ids in sets.items():
            extra = sorted(set(ids) - reference)
            print(f"{name}: {len(ids)}대")
            print(f"  {', '.join(ids)}")
            if extra:
                print(f"  정의에 없는 장비: {', '.join(extra)}")
        return 0

    if args.command == "replay":
        conn = db.connect()
        rows = replays(conn, metric)
        conn.close()
        for row in rows:
            print(f"[{'일치' if row['passed'] else '불일치'}] {row['source']}: {row['question']}")
            print(f"    계산 {row['got']}")
            print(f"    정답 {row['expected']}")
        print(f"\n{sum(r['passed'] for r in rows)}/{len(rows)} 일치")
        return 0 if all(r["passed"] for r in rows) else 1

    if args.command == "status":
        print(f"{metric['metric']}: {certification_status(metric)}")
        return 0

    if not args.by or not args.scope:
        print("인증자(--by)와 적용 범위(--scope)가 필요합니다. 이 값은 자동으로 채우지 않습니다.")
        return 1
    record = certify(metric, args.by, args.scope)
    print(yaml.safe_dump({"certification": record}, allow_unicode=True, sort_keys=False))
    if args.dry_run:
        print("--dry-run: 파일은 바꾸지 않았습니다.")
        return 0
    text = METRIC_PATH.read_text(encoding="utf-8")
    head = text[:text.index("certification:")]
    METRIC_PATH.write_text(head + yaml.safe_dump({"certification": record}, allow_unicode=True, sort_keys=False),
                           encoding="utf-8", newline="\n")
    print(f"기록: {METRIC_PATH.relative_to(PROJECT_DIR).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

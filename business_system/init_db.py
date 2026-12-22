"""업무 DB 초기화: 스키마를 만들고 datasets/의 CSV를 적재한다.

사용:
    python -m business_system.init_db

이미 DB가 있으면 지우고 다시 만든다. 실습 중 데이터가 꼬였을 때도 이 명령으로 되돌린다.
"""

import csv
import sqlite3
import sys

from business_system.db import PACKAGE_DIR, PROJECT_DIR, db_path

# (테이블, CSV 경로) — 외래키 순서대로 적재한다.
SOURCES = [
    ("departments", "employees/departments.csv"),
    ("employees", "employees/employees.csv"),
    ("employee_departments", "employees/employee_departments.csv"),
    ("products", "assets/products.csv"),
    ("inventory", "assets/inventory.csv"),
    ("assets", "assets/assets.csv"),
    ("reservations", "assets/reservations.csv"),
    ("asset_assignments", "assets/asset_assignments.csv"),
    ("budgets", "purchases/budgets.csv"),
    ("purchase_requests", "purchases/purchase_requests.csv"),
    ("approvals", "purchases/approvals.csv"),
]


def load_csv(conn: sqlite3.Connection, table: str, relative_path: str) -> int:
    path = PROJECT_DIR / "datasets" / relative_path
    with open(path, encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    if not rows:
        return 0
    columns = list(rows[0].keys())
    placeholders = ", ".join("?" for _ in columns)
    sql = f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})"
    # CSV의 빈 칸은 NULL로 넣는다.
    values = [[row[column] or None for column in columns] for row in rows]
    conn.executemany(sql, values)
    return len(rows)


def init_db() -> dict[str, int]:
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()

    conn = sqlite3.connect(path)
    try:
        conn.executescript((PACKAGE_DIR / "schema.sql").read_text(encoding="utf-8"))
        conn.execute("PRAGMA foreign_keys = ON")
        counts = {table: load_csv(conn, table, source) for table, source in SOURCES}
        conn.commit()
        problems = conn.execute("PRAGMA foreign_key_check").fetchall()
        if problems:
            raise RuntimeError(f"외래키가 맞지 않는 행이 있습니다: {problems}")
    finally:
        conn.close()
    return counts


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    counts = init_db()
    print(f"업무 DB 생성: {db_path()}")
    for table, count in counts.items():
        print(f"  {table:<22}{count:>4}행")
    return 0


if __name__ == "__main__":
    sys.exit(main())

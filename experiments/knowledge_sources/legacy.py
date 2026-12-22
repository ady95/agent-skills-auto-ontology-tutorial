"""같은 데이터를 약어 이름과 숫자 코드로 옮긴 DB를 만든다 (v6.0).

실습 DB는 컬럼 이름이 친절하다. assets.status = 'BROKEN'은 이름만 보아도 뜻을 안다.
그래서 v4.0의 비교에서는 테이블 이름만 받은 에이전트도 조회 질문을 모두 맞혔다(32-2).
이름이 뜻을 알려 주지 않는 DB에서는 어떤지 보려고, 값은 그대로 두고 이름과 코드만 바꾼 사본을 만든다.

이름과 코드는 저자가 만든 것이다. 외래 키 선언과 주석, 허용 값 제약은 넣지 않는다.
"""

import re
import sqlite3

from business_system import db

TABLES = {
    "departments": "TB_ORG_M", "employees": "TB_EMP_M", "employee_departments": "TB_EMP_ORG_H",
    "products": "TB_PRD_M", "inventory": "TB_STK_M", "assets": "TB_AST_M", "reservations": "TB_RSV_D",
    "asset_assignments": "TB_AST_H", "budgets": "TB_BGT_M", "purchase_requests": "TB_PRQ_D",
    "approvals": "TB_APV_D",
}
COLUMNS = {
    "department_id": "ORG_CD", "name": "NM", "parent_id": "UP_CD", "manager_id": "MGR_NO",
    "employee_id": "EMP_NO", "email": "EML", "title": "TTL_NM", "status": "ST_CD",
    "hire_date": "DT1", "termination_date": "DT2", "start_date": "ST_DT", "end_date": "ED_DT",
    "product_id": "PRD_CD", "category": "CTG_CD", "unit_price": "UPR", "tracking": "MNG_TP",
    "location": "LOC", "quantity_on_hand": "QTY1", "asset_id": "AST_NO", "serial_no": "SER_NO",
    "assigned_to": "USR_NO", "acquired_date": "ACQ_DT", "reservation_id": "RSV_NO",
    "reserved_for": "TGT_NO", "purpose": "RMK", "start_at": "ST_DTM", "end_at": "ED_DTM",
    "assignment_id": "HST_NO", "assigned_at": "DTM1", "returned_at": "DTM2", "budget_id": "BGT_NO",
    "fiscal_year": "YY", "total_amount": "AMT1", "spent_amount": "AMT2", "request_id": "PRQ_NO",
    "requester_id": "REQ_NO", "quantity": "QTY2", "reason": "RSN", "approver_id": "APV_EMP",
    "created_at": "REG_DTM", "approval_id": "APV_NO", "decision": "RSLT_CD", "comment": "CMT",
    "decided_at": "APV_DTM",
}
CODES = {
    "NORMAL": "01", "BROKEN": "02", "REPAIR": "03", "DISPOSED": "09",
    "PREHIRE": "10", "ACTIVE": "20", "LEAVING": "30", "LEFT": "90",
    "CANCELLED": "80", "COMPLETED": "70",
    "DRAFT": "11", "PENDING": "12", "APPROVED": "13", "REJECTED": "14", "RECEIVED": "15",
    "ASSET": "1", "QUANTITY": "2",
}
CODED_COLUMNS = {"status", "tracking", "decision"}
_NAMES = {**TABLES, **COLUMNS}
_NAME = re.compile(r"(?<![:A-Za-z0-9_])(" + "|".join(sorted(_NAMES, key=len, reverse=True)) + r")(?![A-Za-z0-9_])")
_CODE = re.compile(r"'(" + "|".join(CODES) + r")'")


def translate(text: str) -> str:
    """SQL과 '테이블.컬럼' 표기를 옮긴다. :product_id 같은 매개변수 이름은 그대로 둔다."""
    return _CODE.sub(lambda m: f"'{CODES[m.group(1)]}'", _NAME.sub(lambda m: _NAMES[m.group(1)], text))


def connect() -> sqlite3.Connection:
    """지금의 업무 DB를 읽어 옮긴 사본을 메모리에 만든다. 업무 DB가 바뀌면 다음 조회에 그대로 나타난다."""
    source = db.connect()
    target = sqlite3.connect(":memory:")
    target.row_factory = sqlite3.Row
    try:
        for table, new_table in TABLES.items():
            info = source.execute(f"PRAGMA table_info({table})").fetchall()
            names = [row["name"] for row in info]
            keys = [COLUMNS[row["name"]] for row in sorted(info, key=lambda r: r["pk"]) if row["pk"]]
            columns = ", ".join(f"{COLUMNS[row['name']]} {row['type']}" for row in info)
            target.execute(f"CREATE TABLE {new_table} ({columns}, PRIMARY KEY ({', '.join(keys)}))")
            rows = [[CODES[row[n]] if n in CODED_COLUMNS else row[n] for n in names]
                    for row in source.execute(f"SELECT * FROM {table}")]
            target.executemany(f"INSERT INTO {new_table} VALUES ({', '.join('?' * len(names))})", rows)
        target.commit()
    finally:
        source.close()
    return target

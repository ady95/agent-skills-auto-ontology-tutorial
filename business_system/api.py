"""온토상사 업무 API (v0.1).

에이전트는 DB를 직접 고치지 않고 이 함수들을 거친다.

- 조회 함수는 DB에 기록된 사실을 그대로 돌려준다. '배정 가능한 수량' 같은 해석은 하지 않는다.
- 변경 함수는 actor_id(실행자)를 받아 권한을 확인하고, 실행 내용을 audit_logs에 남긴다.
- v0.1의 변경 함수는 데이터 무결성과 실행자 권한만 검사한다.
  예약 여부나 장비 상태 같은 업무 규칙은 아직 여기에 없다.
"""

import json
import sqlite3
from contextlib import contextmanager

from business_system import db

ASSET_ADMIN_DEPARTMENT = "D210"  # 총무팀: 자산 배정·반납 권한


class BusinessError(Exception):
    """업무 API가 요청을 거절할 때 발생한다."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@contextmanager
def _session():
    conn = db.connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _rows(conn: sqlite3.Connection, sql: str, params: tuple | dict = ()) -> list[dict]:
    return [dict(row) for row in conn.execute(sql, params).fetchall()]


def _one(conn: sqlite3.Connection, sql: str, params: tuple | dict = ()) -> dict | None:
    row = conn.execute(sql, params).fetchone()
    return dict(row) if row else None


def _require(conn: sqlite3.Connection, table: str, key: str, value: str, label: str) -> dict:
    row = _one(conn, f"SELECT * FROM {table} WHERE {key} = ?", (value,))
    if row is None:
        raise BusinessError("NOT_FOUND", f"{label}을(를) 찾을 수 없습니다: {value}")
    return row


def _current_departments(conn: sqlite3.Connection, employee_id: str) -> list[dict]:
    return _rows(
        conn,
        """
        SELECT d.department_id, d.name, ed.start_date
        FROM employee_departments AS ed
        JOIN departments AS d ON d.department_id = ed.department_id
        WHERE ed.employee_id = ?
          AND ed.start_date <= ?
          AND (ed.end_date IS NULL OR ed.end_date >= ?)
        ORDER BY ed.start_date
        """,
        (employee_id, db.today(), db.today()),
    )


def _audit(conn, actor_id: str, action: str, target_type: str, target_id: str, detail: dict) -> None:
    conn.execute(
        "INSERT INTO audit_logs (actor_id, action, target_type, target_id, detail, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (actor_id, action, target_type, target_id, json.dumps(detail, ensure_ascii=False), db.now()),
    )


def _next_id(conn, table: str, column: str, prefix: str, width: int = 4) -> str:
    row = conn.execute(
        f"SELECT MAX({column}) FROM {table} WHERE {column} LIKE ?", (prefix + "%",)
    ).fetchone()
    last = int(row[0][len(prefix):]) if row[0] else 0
    return f"{prefix}{last + 1:0{width}d}"


# ---------------------------------------------------------------------------
# 조회
# ---------------------------------------------------------------------------

def find_employees(name: str) -> list[dict]:
    """이름으로 직원을 찾는다. 동명이인이 있으면 여러 명이 나온다."""
    with _session() as conn:
        employees = _rows(
            conn,
            "SELECT employee_id, name, email, title, status, hire_date, termination_date "
            "FROM employees WHERE name LIKE ? ORDER BY employee_id",
            (f"%{name}%",),
        )
        for employee in employees:
            employee["departments"] = _current_departments(conn, employee["employee_id"])
        return employees


def list_department_members(department_id: str, include_upcoming: bool = False) -> list[dict]:
    """부서의 현재 구성원을 조회한다. include_upcoming이 참이면 합류 예정자도 포함한다."""
    with _session() as conn:
        _require(conn, "departments", "department_id", department_id, "부서")
        return _rows(
            conn,
            """
            SELECT e.employee_id, e.name, e.title, e.status, e.hire_date, ed.start_date
            FROM employee_departments AS ed
            JOIN employees AS e ON e.employee_id = ed.employee_id
            WHERE ed.department_id = ?
              AND (ed.end_date IS NULL OR ed.end_date >= ?)
              AND (ed.start_date <= ? OR ?)
            ORDER BY e.employee_id
            """,
            (department_id, db.today(), db.today(), include_upcoming),
        )


def find_departments(name: str) -> list[dict]:
    """이름으로 부서를 찾는다."""
    with _session() as conn:
        return _rows(
            conn, "SELECT * FROM departments WHERE name LIKE ? ORDER BY department_id", (f"%{name}%",)
        )


def get_employee(employee_id: str) -> dict:
    """직원 한 명의 정보와 현재 소속 부서를 조회한다."""
    with _session() as conn:
        employee = _require(conn, "employees", "employee_id", employee_id, "직원")
        employee["departments"] = _current_departments(conn, employee_id)
        return employee


def get_department(department_id: str) -> dict:
    """부서의 상위 부서와 부서장을 조회한다."""
    with _session() as conn:
        return _require(conn, "departments", "department_id", department_id, "부서")


def list_products(keyword: str = "") -> list[dict]:
    """제품 유형을 조회한다. keyword는 제품명 또는 분류에 포함된 글자다."""
    with _session() as conn:
        return _rows(
            conn,
            "SELECT * FROM products WHERE name LIKE ? OR category LIKE ? ORDER BY product_id",
            (f"%{keyword}%", f"%{keyword.upper()}%"),
        )


def get_inventory(product_id: str) -> dict:
    """제품의 창고 보관 수량을 조회한다."""
    with _session() as conn:
        _require(conn, "products", "product_id", product_id, "제품")
        return _one(
            conn,
            "SELECT i.product_id, p.name, i.location, i.quantity_on_hand "
            "FROM inventory AS i JOIN products AS p ON p.product_id = i.product_id "
            "WHERE i.product_id = ?",
            (product_id,),
        )


def list_assets(product_id: str, in_warehouse_only: bool = False) -> list[dict]:
    """제품에 속한 개별 장비 목록을 조회한다."""
    with _session() as conn:
        _require(conn, "products", "product_id", product_id, "제품")
        sql = "SELECT asset_id, product_id, serial_no, status, assigned_to FROM assets WHERE product_id = ?"
        if in_warehouse_only:
            sql += " AND assigned_to IS NULL"
        return _rows(conn, sql + " ORDER BY asset_id", (product_id,))


def list_reservations(product_id: str) -> list[dict]:
    """제품에 속한 장비의 예약 목록을 조회한다."""
    with _session() as conn:
        _require(conn, "products", "product_id", product_id, "제품")
        return _rows(
            conn,
            "SELECT r.reservation_id, r.asset_id, r.reserved_for, r.purpose, r.status, "
            "r.start_at, r.end_at "
            "FROM reservations AS r JOIN assets AS a ON a.asset_id = r.asset_id "
            "WHERE a.product_id = ? ORDER BY r.reservation_id",
            (product_id,),
        )


def list_employee_assets(employee_id: str) -> list[dict]:
    """직원이 현재 사용 중인 장비를 조회한다."""
    with _session() as conn:
        _require(conn, "employees", "employee_id", employee_id, "직원")
        return _rows(
            conn,
            "SELECT a.asset_id, a.product_id, p.name AS product_name, a.status "
            "FROM assets AS a JOIN products AS p ON p.product_id = a.product_id "
            "WHERE a.assigned_to = ? ORDER BY a.asset_id",
            (employee_id,),
        )


def get_budget(department_id: str, fiscal_year: int | None = None) -> dict:
    """부서의 연간 예산과 집행액을 조회한다."""
    year = fiscal_year or int(db.today()[:4])
    with _session() as conn:
        _require(conn, "departments", "department_id", department_id, "부서")
        budget = _one(
            conn,
            "SELECT * FROM budgets WHERE department_id = ? AND fiscal_year = ?",
            (department_id, year),
        )
        if budget is None:
            raise BusinessError("NOT_FOUND", f"{year}년 예산이 없습니다: {department_id}")
        budget["remaining_amount"] = budget["total_amount"] - budget["spent_amount"]
        return budget


def get_purchase_request(request_id: str) -> dict:
    """구매 요청 한 건과 승인 이력을 조회한다."""
    with _session() as conn:
        request = _require(conn, "purchase_requests", "request_id", request_id, "구매 요청")
        request["approvals"] = _rows(
            conn, "SELECT * FROM approvals WHERE request_id = ? ORDER BY decided_at", (request_id,)
        )
        return request


def list_purchase_requests(requester_id: str = "", status: str = "") -> list[dict]:
    """구매 요청 목록을 조회한다. 요청자와 상태로 좁힐 수 있다."""
    with _session() as conn:
        return _rows(
            conn,
            "SELECT * FROM purchase_requests "
            "WHERE (? = '' OR requester_id = ?) AND (? = '' OR status = ?) "
            "ORDER BY request_id",
            (requester_id, requester_id, status, status),
        )


# ---------------------------------------------------------------------------
# 변경
# ---------------------------------------------------------------------------

def create_purchase_request(
    actor_id: str, requester_id: str, product_id: str, quantity: int, reason: str = "",
    department_id: str = "",
) -> dict:
    """구매 요청 초안(DRAFT)을 만든다. 요청 부서를 주지 않으면 요청자의 현재 첫 소속 부서로 정한다.

    department_id는 v4.0에서 추가했다. 요청자가 현재 속한 부서여야 한다.
    """
    with _session() as conn:
        _require(conn, "employees", "employee_id", actor_id, "실행자")
        _require(conn, "employees", "employee_id", requester_id, "요청자")
        product = _require(conn, "products", "product_id", product_id, "제품")
        if not isinstance(quantity, int) or quantity <= 0:
            raise BusinessError("INVALID", "수량은 1 이상의 정수여야 합니다.")
        departments = _current_departments(conn, requester_id)
        if not departments:
            raise BusinessError("INVALID", f"요청자의 현재 소속 부서가 없습니다: {requester_id}")

        if department_id and department_id not in [d["department_id"] for d in departments]:
            raise BusinessError("INVALID", f"요청자가 현재 속하지 않은 부서입니다: {department_id}")
        charged = department_id or departments[0]["department_id"]

        request_id = _next_id(conn, "purchase_requests", "request_id", f"PR-{db.today()[:4]}-")
        total = product["unit_price"] * quantity
        conn.execute(
            "INSERT INTO purchase_requests (request_id, requester_id, department_id, product_id, "
            "quantity, unit_price, total_amount, reason, status, approver_id, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'DRAFT', NULL, ?)",
            (request_id, requester_id, charged, product_id,
             quantity, product["unit_price"], total, reason, db.now()),
        )
        _audit(conn, actor_id, "CREATE_PURCHASE_REQUEST", "purchase_request", request_id,
               {"product_id": product_id, "quantity": quantity, "total_amount": total})
        return _one(conn, "SELECT * FROM purchase_requests WHERE request_id = ?", (request_id,))


def submit_purchase_request(actor_id: str, request_id: str, approver_id: str) -> dict:
    """초안을 승인 대기(PENDING)로 올리고 승인권자를 지정한다."""
    with _session() as conn:
        request = _require(conn, "purchase_requests", "request_id", request_id, "구매 요청")
        _require(conn, "employees", "employee_id", approver_id, "승인권자")
        if request["status"] != "DRAFT":
            raise BusinessError("INVALID_STATE", f"초안 상태가 아닙니다: {request['status']}")
        if actor_id != request["requester_id"]:
            raise BusinessError("FORBIDDEN", "요청자 본인만 승인을 요청할 수 있습니다.")
        conn.execute(
            "UPDATE purchase_requests SET status = 'PENDING', approver_id = ? WHERE request_id = ?",
            (approver_id, request_id),
        )
        _audit(conn, actor_id, "SUBMIT_PURCHASE_REQUEST", "purchase_request", request_id,
               {"approver_id": approver_id})
        return _one(conn, "SELECT * FROM purchase_requests WHERE request_id = ?", (request_id,))


def decide_purchase_request(actor_id: str, request_id: str, decision: str, comment: str = "") -> dict:
    """지정된 승인권자가 구매 요청을 승인(APPROVED)하거나 반려(REJECTED)한다."""
    with _session() as conn:
        request = _require(conn, "purchase_requests", "request_id", request_id, "구매 요청")
        if decision not in ("APPROVED", "REJECTED"):
            raise BusinessError("INVALID", "decision은 APPROVED 또는 REJECTED여야 합니다.")
        if request["status"] != "PENDING":
            raise BusinessError("INVALID_STATE", f"승인 대기 상태가 아닙니다: {request['status']}")
        if actor_id != request["approver_id"]:
            raise BusinessError("FORBIDDEN", "지정된 승인권자만 결정할 수 있습니다.")

        approval_id = _next_id(conn, "approvals", "approval_id", "AP-")
        conn.execute(
            "INSERT INTO approvals (approval_id, request_id, approver_id, decision, comment, decided_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (approval_id, request_id, actor_id, decision, comment, db.now()),
        )
        conn.execute("UPDATE purchase_requests SET status = ? WHERE request_id = ?", (decision, request_id))
        if decision == "APPROVED":
            conn.execute(
                "UPDATE budgets SET spent_amount = spent_amount + ? "
                "WHERE department_id = ? AND fiscal_year = ?",
                (request["total_amount"], request["department_id"], int(request["created_at"][:4])),
            )
        _audit(conn, actor_id, "DECIDE_PURCHASE_REQUEST", "purchase_request", request_id,
               {"decision": decision})
        return _one(conn, "SELECT * FROM purchase_requests WHERE request_id = ?", (request_id,))


def _require_asset_admin(conn, actor_id: str) -> None:
    _require(conn, "employees", "employee_id", actor_id, "실행자")
    department_ids = [d["department_id"] for d in _current_departments(conn, actor_id)]
    if ASSET_ADMIN_DEPARTMENT not in department_ids:
        raise BusinessError("FORBIDDEN", "자산 배정과 반납은 총무팀 담당자만 실행할 수 있습니다.")


def assign_asset(actor_id: str, asset_id: str, employee_id: str) -> dict:
    """창고에 있는 장비 한 대를 직원에게 배정한다.

    v0.1은 장비가 이미 배정되어 있는지만 확인한다. 예약 여부와 장비 상태는 확인하지 않는다.
    """
    with _session() as conn:
        _require_asset_admin(conn, actor_id)
        asset = _require(conn, "assets", "asset_id", asset_id, "장비")
        _require(conn, "employees", "employee_id", employee_id, "직원")
        if asset["assigned_to"] is not None:
            raise BusinessError("INVALID_STATE", f"이미 배정된 장비입니다: {asset_id}")

        assignment_id = _next_id(conn, "asset_assignments", "assignment_id", "AS-")
        conn.execute("UPDATE assets SET assigned_to = ? WHERE asset_id = ?", (employee_id, asset_id))
        conn.execute(
            "INSERT INTO asset_assignments (assignment_id, asset_id, employee_id, assigned_at, returned_at) "
            "VALUES (?, ?, ?, ?, NULL)",
            (assignment_id, asset_id, employee_id, db.now()),
        )
        conn.execute(
            "UPDATE inventory SET quantity_on_hand = quantity_on_hand - 1 WHERE product_id = ?",
            (asset["product_id"],),
        )
        _audit(conn, actor_id, "ASSIGN_ASSET", "asset", asset_id, {"employee_id": employee_id})
        return _one(conn, "SELECT * FROM asset_assignments WHERE assignment_id = ?", (assignment_id,))


def create_reservation(actor_id: str, asset_id: str, employee_id: str, start_at: str, end_at: str,
                       purpose: str = "") -> dict:
    """장비 한 대를 정해진 기간 동안 한 직원 앞으로 예약한다. (v5.0에서 추가)

    기간은 시작을 포함하고 종료를 제외한다. 다른 예약과 겹치는지, 장비가 정상인지는 확인하지 않는다.
    그 확인은 온톨로지의 행위(reserve_asset)가 한다.
    """
    with _session() as conn:
        _require_asset_admin(conn, actor_id)
        _require(conn, "assets", "asset_id", asset_id, "장비")
        _require(conn, "employees", "employee_id", employee_id, "직원")
        if not start_at < end_at:
            raise BusinessError("INVALID", "예약 종료는 시작보다 뒤여야 합니다.")
        reservation_id = _next_id(conn, "reservations", "reservation_id", "RSV-")
        conn.execute(
            "INSERT INTO reservations (reservation_id, asset_id, reserved_for, purpose, status, start_at, end_at) "
            "VALUES (?, ?, ?, ?, 'ACTIVE', ?, ?)",
            (reservation_id, asset_id, employee_id, purpose, start_at, end_at),
        )
        _audit(conn, actor_id, "CREATE_RESERVATION", "reservation", reservation_id,
               {"asset_id": asset_id, "employee_id": employee_id, "start_at": start_at, "end_at": end_at})
        return _one(conn, "SELECT * FROM reservations WHERE reservation_id = ?", (reservation_id,))


def return_asset(actor_id: str, asset_id: str) -> dict:
    """직원이 사용하던 장비를 창고로 반납 처리한다."""
    with _session() as conn:
        _require_asset_admin(conn, actor_id)
        asset = _require(conn, "assets", "asset_id", asset_id, "장비")
        if asset["assigned_to"] is None:
            raise BusinessError("INVALID_STATE", f"배정되지 않은 장비입니다: {asset_id}")

        assignment = _one(
            conn,
            "SELECT * FROM asset_assignments WHERE asset_id = ? AND returned_at IS NULL",
            (asset_id,),
        )
        conn.execute("UPDATE assets SET assigned_to = NULL WHERE asset_id = ?", (asset_id,))
        conn.execute(
            "UPDATE asset_assignments SET returned_at = ? WHERE assignment_id = ?",
            (db.now(), assignment["assignment_id"]),
        )
        conn.execute(
            "UPDATE inventory SET quantity_on_hand = quantity_on_hand + 1 WHERE product_id = ?",
            (asset["product_id"],),
        )
        _audit(conn, actor_id, "RETURN_ASSET", "asset", asset_id,
               {"employee_id": asset["assigned_to"]})
        return _one(
            conn, "SELECT * FROM asset_assignments WHERE assignment_id = ?", (assignment["assignment_id"],)
        )


def list_audit_logs(limit: int = 20) -> list[dict]:
    """최근 감사 기록을 조회한다."""
    with _session() as conn:
        return _rows(conn, "SELECT * FROM audit_logs ORDER BY log_id DESC LIMIT ?", (limit,))

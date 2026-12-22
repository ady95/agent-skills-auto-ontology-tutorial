-- 온토상사(가상 기업) 구매·자산 관리 업무 DB
-- 날짜는 'YYYY-MM-DD', 시각은 'YYYY-MM-DDTHH:MM:SS' 문자열로 저장한다.

CREATE TABLE departments (
    department_id TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    parent_id     TEXT REFERENCES departments(department_id),
    manager_id    TEXT                      -- employees.employee_id
);

CREATE TABLE employees (
    employee_id      TEXT PRIMARY KEY,
    name             TEXT NOT NULL,
    email            TEXT NOT NULL UNIQUE,
    title            TEXT NOT NULL,
    status           TEXT NOT NULL CHECK (status IN ('PREHIRE', 'ACTIVE', 'LEAVING', 'LEFT')),
    hire_date        TEXT NOT NULL,
    termination_date TEXT
);

-- 직원의 부서 소속 이력. end_date가 비어 있으면 현재 소속이다.
CREATE TABLE employee_departments (
    employee_id   TEXT NOT NULL REFERENCES employees(employee_id),
    department_id TEXT NOT NULL REFERENCES departments(department_id),
    start_date    TEXT NOT NULL,
    end_date      TEXT,
    PRIMARY KEY (employee_id, department_id, start_date)
);

-- 제품 유형. tracking이 ASSET이면 개별 장비를 assets에서 관리하고,
-- QUANTITY이면 수량만 inventory에서 관리한다.
CREATE TABLE products (
    product_id TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    category   TEXT NOT NULL,
    unit_price INTEGER NOT NULL,
    tracking   TEXT NOT NULL CHECK (tracking IN ('ASSET', 'QUANTITY'))
);

-- 창고에 있는 수량 (제품 유형 단위)
CREATE TABLE inventory (
    product_id       TEXT PRIMARY KEY REFERENCES products(product_id),
    location         TEXT NOT NULL,
    quantity_on_hand INTEGER NOT NULL CHECK (quantity_on_hand >= 0)
);

-- 개별 장비. 한 행이 장비 한 대다.
CREATE TABLE assets (
    asset_id      TEXT PRIMARY KEY,
    product_id    TEXT NOT NULL REFERENCES products(product_id),
    serial_no     TEXT NOT NULL UNIQUE,
    status        TEXT NOT NULL CHECK (status IN ('NORMAL', 'BROKEN', 'REPAIR', 'DISPOSED')),
    assigned_to   TEXT REFERENCES employees(employee_id),   -- 비어 있으면 창고 보관
    acquired_date TEXT NOT NULL
);

-- 장비 예약. 기간은 시작을 포함하고 종료를 제외한다.
CREATE TABLE reservations (
    reservation_id TEXT PRIMARY KEY,
    asset_id       TEXT NOT NULL REFERENCES assets(asset_id),
    reserved_for   TEXT NOT NULL REFERENCES employees(employee_id),
    purpose        TEXT,
    status         TEXT NOT NULL CHECK (status IN ('ACTIVE', 'CANCELLED', 'COMPLETED')),
    start_at       TEXT NOT NULL,
    end_at         TEXT NOT NULL
);

-- 장비 배정 이력. returned_at이 비어 있으면 사용 중이다.
CREATE TABLE asset_assignments (
    assignment_id TEXT PRIMARY KEY,
    asset_id      TEXT NOT NULL REFERENCES assets(asset_id),
    employee_id   TEXT NOT NULL REFERENCES employees(employee_id),
    assigned_at   TEXT NOT NULL,
    returned_at   TEXT
);

CREATE TABLE budgets (
    budget_id     TEXT PRIMARY KEY,
    department_id TEXT NOT NULL REFERENCES departments(department_id),
    fiscal_year   INTEGER NOT NULL,
    total_amount  INTEGER NOT NULL,
    spent_amount  INTEGER NOT NULL,
    UNIQUE (department_id, fiscal_year)
);

CREATE TABLE purchase_requests (
    request_id    TEXT PRIMARY KEY,
    requester_id  TEXT NOT NULL REFERENCES employees(employee_id),
    department_id TEXT NOT NULL REFERENCES departments(department_id),
    product_id    TEXT NOT NULL REFERENCES products(product_id),
    quantity      INTEGER NOT NULL CHECK (quantity > 0),
    unit_price    INTEGER NOT NULL,
    total_amount  INTEGER NOT NULL,
    reason        TEXT,
    status        TEXT NOT NULL CHECK (status IN ('DRAFT', 'PENDING', 'APPROVED', 'REJECTED', 'RECEIVED')),
    approver_id   TEXT REFERENCES employees(employee_id),
    created_at    TEXT NOT NULL
);

CREATE TABLE approvals (
    approval_id TEXT PRIMARY KEY,
    request_id  TEXT NOT NULL REFERENCES purchase_requests(request_id),
    approver_id TEXT NOT NULL REFERENCES employees(employee_id),
    decision    TEXT NOT NULL CHECK (decision IN ('APPROVED', 'REJECTED')),
    comment     TEXT,
    decided_at  TEXT NOT NULL
);

-- 데이터를 바꾼 모든 업무 API 호출을 기록한다.
CREATE TABLE audit_logs (
    log_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_id    TEXT NOT NULL,
    action      TEXT NOT NULL,
    target_type TEXT NOT NULL,
    target_id   TEXT NOT NULL,
    detail      TEXT,
    created_at  TEXT NOT NULL
);

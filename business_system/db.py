"""업무 DB 연결과 업무 시각.

실습 결과를 누구나 똑같이 재현할 수 있도록 '현재 시각'을 고정해 둔다.
환경 변수로 바꿀 수 있다.

    BUSINESS_DB   DB 파일 경로 (기본: business_system/business.db)
    BUSINESS_NOW  업무 시각 (기본: 2027-03-02T09:00:00)
    BUSINESS_SQL_LOG  이 경로가 지정되면 실행한 SQL을 한 줄에 하나씩 JSON으로 덧붙인다 (v3.0)
"""

import json
import os
import re
import sqlite3
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = PACKAGE_DIR.parent
DEFAULT_DB_PATH = PACKAGE_DIR / "business.db"
DEFAULT_NOW = "2027-03-02T09:00:00"


def db_path() -> Path:
    return Path(os.getenv("BUSINESS_DB", str(DEFAULT_DB_PATH)))


def now() -> str:
    """업무 시각을 'YYYY-MM-DDTHH:MM:SS' 문자열로 돌려준다."""
    return os.getenv("BUSINESS_NOW", DEFAULT_NOW)


def today() -> str:
    return now()[:10]


def connect() -> sqlite3.Connection:
    path = db_path()
    if not path.exists():
        raise FileNotFoundError(
            f"업무 DB가 없습니다: {path}\n먼저 python -m business_system.init_db 를 실행하세요."
        )
    log_path = os.getenv("BUSINESS_SQL_LOG")
    if log_path:
        # 문장 캐시를 끄면 같은 SQL을 다시 실행해도 접근 컬럼이 매번 기록된다.
        conn = sqlite3.connect(path, factory=TracedConnection, cached_statements=0)
        conn.start_trace(log_path)
    else:
        conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


class TracedConnection(sqlite3.Connection):
    """실행한 SQL의 템플릿, 접근한 테이블과 컬럼, 기준 시점을 기록하는 연결.

    SQLite의 authorizer는 SQL을 준비할 때 어떤 테이블의 어떤 컬럼을 읽고 쓰는지 알려 준다.
    SQL 문자열을 직접 해석하지 않고 DB 엔진이 알려 주는 사실을 그대로 적는다.
    """

    _log_path = None
    _current = None

    def start_trace(self, log_path: str) -> None:
        self._log_path = log_path
        self.set_authorizer(self._authorize)

    def _authorize(self, action, arg1, arg2, _database, _trigger):
        entry = self._current
        if entry is not None and arg1 and not str(arg1).startswith("sqlite_"):
            if action == sqlite3.SQLITE_READ:
                columns = entry["read"].setdefault(arg1, [])
                if arg2 and arg2 not in columns:
                    columns.append(arg2)
            elif action == sqlite3.SQLITE_UPDATE:
                columns = entry["write"].setdefault(arg1, [])
                if arg2 and arg2 not in columns:
                    columns.append(arg2)
            elif action in (sqlite3.SQLITE_INSERT, sqlite3.SQLITE_DELETE):
                entry["write"].setdefault(arg1, [])
        return sqlite3.SQLITE_OK

    def execute(self, sql, parameters=()):
        if self._log_path is None or sql.lstrip().upper().startswith("PRAGMA"):
            return super().execute(sql, parameters)
        values = list(parameters.values()) if isinstance(parameters, dict) else list(parameters)
        self._current = entry = {
            "sql": re.sub(r"\s+", " ", sql).strip(),
            "params": values,
            "read": {},
            "write": {},
            "as_of": now(),
        }
        try:
            cursor = super().execute(sql, parameters)
        finally:
            self._current = None
        # 기준 시점을 조건으로 쓴 질의인지 표시한다. 날짜 모양의 인자가 있으면 시점을 따진 것이다.
        entry["uses_time"] = any(isinstance(v, str) and re.match(r"\d{4}-\d{2}-\d{2}", v) for v in values)
        with open(self._log_path, "a", encoding="utf-8") as log:
            log.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return cursor

"""업무 DB 연결과 업무 시각.

실습 결과를 누구나 똑같이 재현할 수 있도록 '현재 시각'을 고정해 둔다.
환경 변수로 바꿀 수 있다.

    BUSINESS_DB   DB 파일 경로 (기본: business_system/business.db)
    BUSINESS_NOW  업무 시각 (기본: 2027-03-02T09:00:00)
"""

import os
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
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

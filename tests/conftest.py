import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    """테스트마다 새 업무 DB를 임시 폴더에 만든다. 실습용 DB는 건드리지 않는다."""
    from business_system.init_db import init_db

    monkeypatch.setenv("BUSINESS_DB", str(tmp_path / "business.db"))
    monkeypatch.setenv("BUSINESS_NOW", "2027-03-02T09:00:00")
    init_db()

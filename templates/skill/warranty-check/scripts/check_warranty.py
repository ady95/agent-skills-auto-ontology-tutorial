"""장비의 보증 만료일을 계산한다. 결과는 항상 JSON 한 개다. (부록 A의 스크립트 템플릿)"""

import argparse
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents if (p / "business_system").is_dir())))

from business_system import api, db  # noqa: E402
from business_system.script_support import note_rule, run  # noqa: E402

WARRANTY_YEARS = 2


def main() -> dict:
    parser = argparse.ArgumentParser()
    parser.add_argument("--asset", required=True)
    parser.add_argument("--date", default=db.today())
    args = parser.parse_args()
    conn = db.connect()
    row = conn.execute("SELECT acquired_date FROM assets WHERE asset_id = ?", (args.asset,)).fetchone()
    conn.close()
    if row is None:
        raise api.BusinessError("NOT_FOUND", f"장비를 찾을 수 없습니다: {args.asset}")
    if row["acquired_date"] is None:
        raise api.BusinessError("NEEDS_REVIEW", "취득일이 없어 보증 기간을 계산할 수 없습니다.")
    acquired = date.fromisoformat(row["acquired_date"])
    day = 28 if (acquired.month, acquired.day) == (2, 29) else acquired.day
    expires = date(acquired.year + WARRANTY_YEARS, acquired.month, day)
    note_rule(None, f"보증 만료일은 취득일에서 {WARRANTY_YEARS}년이 지난 날이다.", expires.isoformat())
    return {"asset_id": args.asset, "warranty_until": expires.isoformat(), "as_of": args.date,
            "days_left": (expires - date.fromisoformat(args.date)).days}


if __name__ == "__main__":
    run(main)

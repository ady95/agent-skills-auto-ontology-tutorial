"""기준일(또는 기간)에 배정하거나 예약할 수 있는 장비를 고른다. 가용재고의 장비 목록에서 앞에서부터 고른다."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from business_system.script_support import run
from ontology import skill_support, store


def main() -> dict:
    parser = argparse.ArgumentParser()
    parser.add_argument("--product-id", required=True)
    parser.add_argument("--count", type=int, default=1)
    parser.add_argument("--date", help="쓰기 시작할 날짜 (YYYY-MM-DD). 생략하면 오늘")
    parser.add_argument("--end-date", help="예약할 때의 종료일 (YYYY-MM-DD). 주면 기간 전체에 비어 있는 장비만 고른다")
    args = parser.parse_args()

    extra = {key: value for key, value in (("date", args.date), ("end_date", args.end_date)) if value}
    result = store.metric("available_stock", product_id=args.product_id, **extra)
    skill_support.note_stock(result)
    return {
        "product_id": args.product_id,
        "as_of": result["as_of"],
        "available_stock": result["value"],
        "requested_quantity": args.count,
        "enough": result["value"] >= args.count,
        "shortage_quantity": max(args.count - result["value"], 0),
        "candidates": result["ids"][:args.count],
    }


if __name__ == "__main__":
    run(main)

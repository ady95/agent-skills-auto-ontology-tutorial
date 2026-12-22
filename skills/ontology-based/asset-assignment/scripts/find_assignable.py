"""기준일에 배정할 수 있는 장비를 고른다. 가용재고의 장비 목록에서 앞에서부터 고른다."""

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
    args = parser.parse_args()

    extra = {"date": args.date} if args.date else {}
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

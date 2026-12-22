"""제품의 창고 수량과 기준일의 가용재고를 조회한다. 계산은 온톨로지의 지표 정의를 따른다."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from business_system import api
from business_system.script_support import run
from ontology import skill_support, store


def main() -> dict:
    parser = argparse.ArgumentParser()
    parser.add_argument("--product", required=True, help="제품 이름 또는 제품 ID")
    parser.add_argument("--date", help="기준일 (YYYY-MM-DD). 생략하면 오늘")
    args = parser.parse_args()

    products = api.list_products(args.product) or store.instances("Product", product_id=args.product)
    stocks = []
    for product in products:
        on_hand = store.get("StockRecord", product["product_id"])["quantity_on_hand"]
        if product["tracking"] != "ASSET":
            stocks.append({"product_id": product["product_id"], "name": product["name"], "tracking": "QUANTITY",
                           "warehouse_quantity": on_hand, "available_stock": on_hand})
            continue
        extra = {"date": args.date} if args.date else {}
        result = store.metric("available_stock", product_id=product["product_id"], **extra)
        skill_support.note_stock(result)
        stocks.append({"product_id": product["product_id"], "name": product["name"], "tracking": "ASSET",
                       "as_of": result["as_of"], "warehouse_quantity": on_hand,
                       "available_stock": result["value"], "asset_ids": result["ids"]})
    return {"count": len(stocks), "stocks": stocks}


if __name__ == "__main__":
    run(main)

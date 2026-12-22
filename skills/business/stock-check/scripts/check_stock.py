"""제품의 창고 수량, 예약 수량, 가용재고를 조회한다."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from business_system import api
from business_system.script_support import note_rule, run


def main() -> dict:
    parser = argparse.ArgumentParser()
    parser.add_argument("--product", required=True, help="제품 이름 또는 제품 ID")
    args = parser.parse_args()

    products = api.list_products(args.product)
    if not products:
        products = [p for p in api.list_products("") if p["product_id"] == args.product]
    stocks = []
    for product in products:
        on_hand = api.get_inventory(product["product_id"])["quantity_on_hand"]
        reservations = api.list_reservations(product["product_id"])
        reserved = sum(1 for r in reservations if r["status"] == "ACTIVE")
        note_rule(None, "가용재고는 창고 수량에서 진행 중인 예약 수를 뺀 값이다.",
                  f"{product['product_id']}: {on_hand} - {reserved} = {on_hand - reserved}")
        stocks.append({
            "product_id": product["product_id"],
            "name": product["name"],
            "quantity_on_hand": on_hand,
            "reserved_quantity": reserved,
            "available_quantity": on_hand - reserved,
        })
    return {"count": len(stocks), "stocks": stocks}


if __name__ == "__main__":
    run(main)

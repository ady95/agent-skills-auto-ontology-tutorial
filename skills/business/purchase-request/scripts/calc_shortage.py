"""필요 수량에서 재고를 빼 구매할 수량과 금액을 계산한다."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from business_system import api
from business_system.script_support import note_rule, run


def main() -> dict:
    parser = argparse.ArgumentParser()
    parser.add_argument("--product-id", required=True)
    parser.add_argument("--needed", type=int, required=True)
    args = parser.parse_args()

    product = [p for p in api.list_products("") if p["product_id"] == args.product_id]
    if not product:
        raise api.BusinessError("NOT_FOUND", f"제품을 찾을 수 없습니다: {args.product_id}")
    stock = api.get_inventory(args.product_id)["quantity_on_hand"]
    shortage = max(args.needed - stock, 0)
    note_rule("R001", "배정 가능한 기존 자산을 우선 사용한다.",
              f"필요 {args.needed} - 창고 수량 {stock} = 부족 {shortage}")
    return {
        "product_id": args.product_id,
        "name": product[0]["name"],
        "needed_quantity": args.needed,
        "stock_quantity": stock,
        "shortage_quantity": shortage,
        "unit_price": product[0]["unit_price"],
        "shortage_amount": shortage * product[0]["unit_price"],
    }


if __name__ == "__main__":
    run(main)

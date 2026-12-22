"""구매할 수량을 정하고, 구매 요청을 올릴 수 있는지 미리 확인한다. 아무것도 바꾸지 않는다."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from business_system.script_support import actor_id, run
from ontology import actions, skill_support, store


def main() -> dict:
    parser = argparse.ArgumentParser()
    parser.add_argument("--requester-id", required=True)
    parser.add_argument("--product-id", required=True)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--needed", type=int, help="필요한 수량. 가용재고로 안 되는 수량만 구매한다")
    group.add_argument("--quantity", type=int, help="구매할 수량을 직접 정했을 때")
    parser.add_argument("--department-id", help="비용 부담 부서. 요청자의 소속이 둘 이상이면 반드시 준다")
    args = parser.parse_args()

    product = store.get("Product", args.product_id)
    result = {"product_id": args.product_id, "name": product["name"], "unit_price": product["unit_price"]}
    quantity = args.quantity
    if args.needed is not None:
        if product["tracking"] == "ASSET":
            stock = store.metric("available_stock", product_id=args.product_id)
            skill_support.note_stock(stock)
            available = stock["value"]
        else:
            available = store.get("StockRecord", args.product_id)["quantity_on_hand"]
        quantity = max(args.needed - available, 0)
        skill_support.note("R001", f"필요 {args.needed} - 가용재고 {available} = 부족 {quantity}")
        result.update(needed_quantity=args.needed, available_stock=available)
    result.update(purchase_quantity=quantity, purchase_amount=quantity * product["unit_price"])
    if quantity == 0:
        return {**result, "outcome": "not_needed", "message": "가용재고로 충당할 수 있어 구매가 필요하지 않습니다."}

    plan = actions.plan("request_purchase", actor_id(), {
        "requester_id": args.requester_id, "product_id": args.product_id, "quantity": quantity,
        "department_id": args.department_id})
    skill_support.note_checks(plan)
    return {**result, "outcome": plan["outcome"], "code": plan["code"], "message": plan["message"],
            "department_id": plan["context"].get("department_id"),
            "approver_id": plan["context"].get("approver_id"),
            "existing_request_id": plan["context"].get("existing_request_id"),
            "checks": [{"id": c["id"], "passed": c["passed"], "basis": c["basis"]} for c in plan["checks"]]}


if __name__ == "__main__":
    run(main)

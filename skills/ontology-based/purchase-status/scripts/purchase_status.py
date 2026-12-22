"""구매 요청의 상태와 승인 이력을 조회한다."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from business_system import api
from business_system.script_support import run


def main() -> dict:
    parser = argparse.ArgumentParser()
    parser.add_argument("--request-id", default="")
    parser.add_argument("--requester-id", default="")
    args = parser.parse_args()

    if args.request_id:
        requests = [api.get_purchase_request(args.request_id)]
    else:
        requests = [api.get_purchase_request(r["request_id"])
                    for r in api.list_purchase_requests(requester_id=args.requester_id)]
    # 보고에 쓸 수 있게 ID 옆에 이름을 붙인다.
    product_names = {p["product_id"]: p["name"] for p in api.list_products("")}
    for request in requests:
        request["product_name"] = product_names.get(request["product_id"])
        request["requester_name"] = api.get_employee(request["requester_id"])["name"]
        approver_id = request.get("approver_id")
        request["approver_name"] = api.get_employee(approver_id)["name"] if approver_id else None
    return {"count": len(requests), "requests": requests}


if __name__ == "__main__":
    run(main)

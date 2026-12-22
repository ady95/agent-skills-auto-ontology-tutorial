"""구매 요청을 만들고 승인 요청을 올린다. 같은 요청이 진행 중이면 새로 만들지 않는다."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from business_system import api
from business_system.script_support import actor_id, note_rule, run


def main() -> dict:
    parser = argparse.ArgumentParser()
    parser.add_argument("--requester-id", required=True)
    parser.add_argument("--product-id", required=True)
    parser.add_argument("--quantity", type=int, required=True)
    parser.add_argument("--approver-id", required=True)
    parser.add_argument("--reason", default="")
    args = parser.parse_args()

    # 다른 사람 이름으로는 요청하지 않는다. 초안을 만들기 전에 확인해 흔적을 남기지 않는다.
    if args.requester_id != actor_id():
        note_rule(None, "요청자 본인만 구매 요청을 올릴 수 있다.", "요청을 만들지 않음")
        raise api.BusinessError("FORBIDDEN", "요청자 본인만 구매 요청을 올릴 수 있습니다.")

    # 정책 R007: 같은 요청자, 같은 제품, 같은 수량의 요청이 진행 중이면 중복으로 본다.
    for existing in api.list_purchase_requests(requester_id=args.requester_id):
        if (existing["status"] in ("DRAFT", "PENDING")
                and existing["product_id"] == args.product_id
                and existing["quantity"] == args.quantity):
            note_rule("R007", "같은 구매 요청을 중복 생성하지 않는다.",
                      f"진행 중인 {existing['request_id']}와 요청자·제품·수량이 같아 새로 만들지 않음")
            return {"duplicate": True, "request": existing}

    draft = api.create_purchase_request(actor_id(), args.requester_id, args.product_id,
                                        args.quantity, args.reason)
    request = api.submit_purchase_request(actor_id(), draft["request_id"], args.approver_id)
    return {"duplicate": False, "request": request}


if __name__ == "__main__":
    run(main)

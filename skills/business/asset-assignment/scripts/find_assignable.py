"""창고에 있는 정상 장비 가운데 배정할 장비를 고른다."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from business_system import api
from business_system.script_support import note_rule, run


def main() -> dict:
    parser = argparse.ArgumentParser()
    parser.add_argument("--product-id", required=True)
    parser.add_argument("--count", type=int, default=1)
    args = parser.parse_args()

    in_warehouse = api.list_assets(args.product_id, in_warehouse_only=True)
    # 정책 R008: 고장 또는 수리 중인 장비는 제외한다.
    assignable = [asset for asset in in_warehouse if asset["status"] == "NORMAL"]
    note_rule("R008", "고장 또는 수리 중인 자산은 배정하지 않는다.",
              f"창고 {len(in_warehouse)}대 중 {len(in_warehouse) - len(assignable)}대 제외")
    return {
        "product_id": args.product_id,
        "warehouse_quantity": len(in_warehouse),
        "assignable_quantity": len(assignable),
        "requested_quantity": args.count,
        "enough": len(assignable) >= args.count,
        "candidates": [asset["asset_id"] for asset in assignable[:args.count]],
    }


if __name__ == "__main__":
    run(main)

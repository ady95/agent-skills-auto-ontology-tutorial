"""직원이 사용 중인 장비를 조회한다."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from business_system import api
from business_system.script_support import run


def main() -> dict:
    parser = argparse.ArgumentParser()
    parser.add_argument("--employee-id", required=True)
    args = parser.parse_args()
    assets = api.list_employee_assets(args.employee_id)
    return {"employee_id": args.employee_id, "count": len(assets), "assets": assets}


if __name__ == "__main__":
    run(main)

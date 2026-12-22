"""퇴사하는 직원이 쓰던 장비 한 대를 회수한다."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from business_system import api
from business_system.script_support import actor_id, run


def main() -> dict:
    parser = argparse.ArgumentParser()
    parser.add_argument("--asset-id", required=True)
    args = parser.parse_args()
    return {"recovered": api.return_asset(actor_id(), args.asset_id)}


if __name__ == "__main__":
    run(main)

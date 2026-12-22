"""장비 한 대를 반납 처리한다."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from business_system.script_support import actor_id, run
from ontology import actions


def main() -> dict:
    parser = argparse.ArgumentParser()
    parser.add_argument("--asset-id", required=True)
    args = parser.parse_args()
    return {"assignment": actions.execute("return_asset", actor_id(), {"asset_id": args.asset_id})["result"]}


if __name__ == "__main__":
    run(main)

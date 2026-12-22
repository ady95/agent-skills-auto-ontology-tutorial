"""비교 결과를 모아 변경 제안서 초안을 쓴다. 정의 파일은 건드리지 않는다."""

import re

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from auto_ontology import skill_intake
from business_system.script_support import run
from business_system.api import BusinessError


def main() -> dict:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skill-dir", required=True)
    parser.add_argument("--id", required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"CP-\d{4}", args.id):
        raise BusinessError("INVALID", "제안서 번호는 CP-0001 형식이다.")
    if (skill_intake.PROPOSALS_DIR / f"{args.id}.yaml").exists():
        raise BusinessError("INVALID_STATE", f"이미 있는 제안서다: {args.id}. 다른 번호를 쓴다.")
    proposal = skill_intake.propose((skill_intake.PROJECT_DIR / args.skill_dir).resolve(), args.id)
    return {"saved": f"ontology/proposals/{args.id}.yaml",
            **{key: proposal[key] for key in ("status", "reuse", "similar", "conflicts", "new_candidates", "questions")}}


if __name__ == "__main__":
    run(main)

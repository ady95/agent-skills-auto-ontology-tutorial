"""지금 있는 변경 제안서의 번호, 제목, 상태를 보여 준다."""

import yaml

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from auto_ontology import skill_intake
from business_system.script_support import run


def main() -> dict:
    argparse.ArgumentParser().parse_args()
    rows = []
    for path in sorted(skill_intake.PROPOSALS_DIR.glob("CP-*.yaml")):
        proposal = yaml.safe_load(path.read_text(encoding="utf-8"))
        rows.append({key: proposal.get(key) for key in ("id", "title", "status", "from_version", "to_version")})
    return {"proposals": rows}


if __name__ == "__main__":
    run(main)

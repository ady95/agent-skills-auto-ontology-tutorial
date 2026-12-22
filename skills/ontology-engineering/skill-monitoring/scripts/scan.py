"""Skill 폴더를 지난번 기록과 비교한다."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from auto_ontology import skill_intake
from business_system.script_support import run


def main() -> dict:
    argparse.ArgumentParser().parse_args()
    return skill_intake.scan()


if __name__ == "__main__":
    run(main)

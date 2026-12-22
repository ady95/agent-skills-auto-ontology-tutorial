"""Skill의 스크립트를 읽어 온톨로지와 겹치는 곳을 찾는다. LLM을 쓰지 않는다."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from auto_ontology import skill_intake
from business_system.script_support import run


def main() -> dict:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skill-dir", required=True)
    args = parser.parse_args()
    return skill_intake.compare((skill_intake.PROJECT_DIR / args.skill_dir).resolve())


if __name__ == "__main__":
    run(main)

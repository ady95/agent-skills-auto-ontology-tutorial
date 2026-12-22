"""Skill의 업무 지식을 LLM으로 뽑아 기존 정의와 견준다. 세 번 실행해 되풀이되는 것만 추린다."""

import json
import os

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from auto_ontology import skill_intake
from business_system.script_support import run


def main() -> dict:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skill-dir", required=True)
    parser.add_argument("--runs", type=int, default=3)
    args = parser.parse_args()

    from dotenv import load_dotenv
    from openai import OpenAI

    load_dotenv()
    client, model = OpenAI(timeout=180), os.environ["OPENAI_MODEL"]
    skill_dir = (skill_intake.PROJECT_DIR / args.skill_dir).resolve()
    runs = [skill_intake.extract_once(client, model, skill_dir) for _ in range(args.runs)]
    rows = skill_intake.stability(runs)
    skill_intake.EXTRACT_DIR.mkdir(parents=True, exist_ok=True)
    (skill_intake.EXTRACT_DIR / f"{skill_dir.name}.json").write_text(
        json.dumps({"model": model, "runs": runs, "stability": rows}, ensure_ascii=False, indent=2),
        encoding="utf-8", newline="\n")
    brief = lambda row: {key: row[key] for key in ("summary", "quote", "verdict", "related", "questions")} \
        | {"seen_in_runs": f"{len(row['runs'])}/{args.runs}"}
    settled = lambda row: len(row["runs"]) * 2 > args.runs and len(row["verdicts"]) == 1
    return {"runs": args.runs, "tokens": sum(run["tokens"] for run in runs),
            "stable": [brief(row) for row in rows if settled(row)],
            "unstable": [brief(row) | {"verdicts": row["verdicts"]} for row in rows if not settled(row)]}


if __name__ == "__main__":
    run(main)

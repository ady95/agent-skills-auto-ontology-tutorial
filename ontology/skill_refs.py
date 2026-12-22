"""Skill이 적어 둔 온톨로지 참조가 실제 정의를 가리키는지 확인한다 (v4.0).

SKILL.md의 metadata에 두 줄을 적는다.

    ontology: purchase-asset@1.0                       이 Skill이 기준으로 삼은 온톨로지와 버전
    ontology-refs: Product StockRecord available_stock  이 Skill이 쓰는 정의의 ID (공백으로 구분)

참조할 수 있는 ID는 객체, 상태 종류, 관계, 지표, 제약 조건, 행위의 이름과 규칙 표의 이름이다.

사용:
    python -m ontology.skill_refs                        # skills/ontology-based
    python -m ontology.skill_refs --skills-dir skills/business
    python -m ontology.skill_refs --used-by available_stock
"""

import argparse
import sys
from pathlib import Path

import yaml

from ontology import store
from policies import engine

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SKILLS_DIR = ROOT / "skills" / "ontology-based"


def known_ids() -> dict[str, str]:
    """참조할 수 있는 ID와 그 종류."""
    data = store.ontology()
    kinds = {"object": data.object_types, "state": data.state_types, "link": data.link_types,
             "metric": data.metrics, "constraint": data.constraints, "action": data.action_types,
             "rule_table": engine.load()["tables"]}
    return {name: kind for kind, items in kinds.items() for name in items}


def read_metadata(skill_file: Path) -> dict:
    text = skill_file.read_text(encoding="utf-8")
    front = text.split("---")[1] if text.startswith("---") else ""
    return (yaml.safe_load(front) or {}).get("metadata", {}) or {}


def check(skills_dir: Path = DEFAULT_SKILLS_DIR) -> list[dict]:
    """Skill마다 참조와 문제를 돌려준다."""
    data, known = store.ontology(), known_ids()
    expected = f"{data.ontology}@{data.version}"
    rows = []
    for skill_file in sorted(skills_dir.glob("*/SKILL.md")):
        metadata = read_metadata(skill_file)
        refs = str(metadata.get("ontology-refs", "")).split()
        problems = []
        if "ontology" not in metadata:
            problems.append("온톨로지 버전을 적지 않았다")
        elif metadata["ontology"] != expected:
            problems.append(f"기준 버전이 다르다: {metadata['ontology']} (지금은 {expected})")
        problems += [f"없는 정의: {ref}" for ref in refs if ref not in known]
        rows.append({"skill": skill_file.parent.name, "ontology": metadata.get("ontology"),
                     "refs": refs, "kinds": {ref: known.get(ref) for ref in refs}, "problems": problems})
    return rows


def used_by(ref: str, skills_dir: Path = DEFAULT_SKILLS_DIR) -> list[str]:
    """이 정의를 참조하는 Skill."""
    return [row["skill"] for row in check(skills_dir) if ref in row["refs"]]


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Skill의 온톨로지 참조 확인")
    parser.add_argument("--skills-dir", default=str(DEFAULT_SKILLS_DIR))
    parser.add_argument("--used-by", metavar="ID", help="이 정의를 참조하는 Skill을 찾는다")
    args = parser.parse_args()
    skills_dir = Path(args.skills_dir).resolve()

    if args.used_by:
        skills = used_by(args.used_by, skills_dir)
        print(f"{args.used_by}: {', '.join(skills) or '참조하는 Skill 없음'}")
        return 0

    rows = check(skills_dir)
    print(f"{'Skill':<26}{'참조':<6}{'문제':<6}참조하는 정의")
    for row in rows:
        print(f"{row['skill']:<26}{len(row['refs']):<8}{len(row['problems']):<8}{' '.join(row['refs']) or '-'}")
        for problem in row["problems"]:
            print(f"{'':<26}{problem}")
    referenced = {ref for row in rows for ref in row["refs"]}
    unused = [name for name, kind in known_ids().items() if kind in ("metric", "action") and name not in referenced]
    broken = sum(len(row["problems"]) for row in rows)
    print(f"\nSkill {len(rows)}개, 참조 {sum(len(row['refs']) for row in rows)}건, 문제 {broken}건")
    print(f"어느 Skill도 참조하지 않는 지표와 행위: {', '.join(unused) or '없음'}")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
